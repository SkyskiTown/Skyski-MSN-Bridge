"""Experimental isolated MSN worker, driven by an authenticated notification socket.

Only one worker for each platform/database is permitted. A caller must own
that lock and call Delivery.recover before starting. No service defaults.
"""
import select
import threading
import time
import uuid
from bridge_core import Endpoint
from msnp_wire import ProtocolError
from msnp_session import Switchboard
from msnp_dispatch import Dispatch
from msnp_transport import WireConnection

class Worker:
    def __init__(self,bridge,delivery,platform,account,roster,ns,switchboards,*,connect=None):
        self.bridge,self.delivery,self.platform=bridge,delivery,platform
        self.account,self.roster,self.ns=account,roster,ns
        self.connect=connect or WireConnection.connect
        self.dispatch=Dispatch(platform,roster,switchboards,self.registered)
        self.sessions={}
        self.job=None
        self.job_deadline=0
        self.next_ping=time.monotonic()+30
        self.ping_deadline=None
        self.run_id=uuid.uuid4().hex
        self.event_seq=0

    def registered(self,peer):
        with self.bridge.transaction() as c:
            # Registered but opted-out contacts may still send the join command.
            return c.execute("SELECT 1 FROM contacts WHERE platform=? AND address=?",(self.platform,peer)).fetchone() is not None

    def start(self):
        self.ns.send(self.roster.start())

    def finish(self,status):
        if self.job is not None:
            self.delivery.finish(self.job[0],status)
            self.job=None
            self.job_deadline=0

    def close_peer(self,peer):
        item=self.sessions.pop(peer,None)
        if item:
            conn,sb=item
            sb.disconnected()
            conn.close()
        if self.job is not None and self.job[1]==peer:
            # Any session loss may be ambiguous; never retry automatically.
            self.finish("unknown")

    def open_session(self,invitation):
        if len(self.sessions)>=32 or invitation.peer in self.sessions:
            if invitation.session_id is None:
                self.finish("failed")
            return
        conn=None
        try:
            conn=self.connect(self.dispatch.switchboards,invitation.destination,allow_legacy_tcp=True,timeout=10)
            sb=Switchboard(self.account,invitation.peer)
            conn.send(sb.start(invitation.ticket,invitation.session_id))
            self.sessions[invitation.peer]=(conn,sb)
        except (OSError,ProtocolError):
            if conn is not None:
                conn.close()
            if invitation.session_id is None:
                self.finish("failed")

    def on_notification(self,frame):
        for event in self.dispatch.handle(frame):
            kind=event[0]
            if kind=="send":
                self.ns.send(event[1])
            elif kind=="synced":
                self.ns.send(self.roster.set_online())
            elif kind in ("incoming","outgoing"):
                self.open_session(event[1])
            elif kind in ("cancelled","rejected"):
                self.finish("failed")
            elif kind=="resync_required":
                raise ProtocolError("Roster invalidated")
            elif kind=="pong":
                self.ping_deadline=None
                self.next_ping=time.monotonic()+max(5,min(event[1],60))

    def on_session(self,peer,frame):
        if not self.dispatch.eligible(peer):
            self.close_peer(peer)
            return
        conn,sb=self.sessions[peer]
        events=sb.handle(frame)
        if sb.state=="authenticated":
            conn.send(sb.invite())
        for event in events:
            kind=event[0]
            if kind=="message":
                self.event_seq+=1
                # Legacy MSG has no durable message ID. Session-local IDs do not
                # deduplicate server replays across reconnects.
                self.bridge.receive(Endpoint(self.platform,peer),f"{self.run_id}:{self.event_seq}",event[2],event[3])
            elif kind in ("sent","unknown"):
                if self.job is not None and self.job[1]==peer and len(self.job)==4 and event[1]==self.job[3]:
                    self.finish(kind)
            elif kind=="closed":
                self.close_peer(peer)

    def pump_outbound(self):
        if self.roster.state!="online":
            return
        if self.job is None:
            eligible={p for p,c in self.roster.contacts.items() if c.eligible and c.presence!="FLN" and self.registered(p)}
            if not eligible:
                return
            self.job=self.delivery.claim(self.platform,addresses=eligible)
            if self.job is None:
                return
            self.job_deadline=time.monotonic()+60
        job,peer,body,*inflight=self.job
        if not self.dispatch.eligible(peer):
            self.close_peer(peer)
            return
        if inflight:
            return
        item=self.sessions.get(peer)
        if item:
            conn,sb=item
            if sb.ready:
                # A grant may have been revoked while opening the switchboard.
                if not self.delivery.before_dispatch(job):
                    self.job=None
                    self.job_deadline=0
                    return
                # Validate local length before sending; no partial message.
                try:
                    ident,packet=sb.send(body)
                except ProtocolError:
                    self.finish("failed")
                    return
                self.job=(job,peer,body,ident)
                try:
                    conn.send(packet)
                except ProtocolError:
                    self.close_peer(peer)
        elif self.dispatch.pending is None:
            self.ns.send(self.dispatch.request(peer))

    def tick(self):
        now=time.monotonic()
        if self.job is not None and now>=self.job_deadline:
            if self.dispatch.pending is not None:
                raise ProtocolError("Switchboard request timed out")
            self.close_peer(self.job[1])
        if self.ping_deadline is not None and now>=self.ping_deadline:
            raise ProtocolError("Notification heartbeat timed out")
        if self.roster.state=="online" and self.ping_deadline is None and now>=self.next_ping:
            self.ns.send(self.roster.ping())
            self.ping_deadline=now+15
        self.pump_outbound()

    def run(self,stop):
        """One authenticated connection lifecycle. Reconnect belongs to supervisor."""
        self.start()
        sync_deadline=time.monotonic()+60
        try:
            while not stop.is_set():
                if self.roster.state!="online" and time.monotonic()>sync_deadline:
                    raise ProtocolError("Contact sync timeout")
                mapping={self.ns.sock:(None,self.ns)}
                mapping.update({conn.sock:(peer,conn) for peer,(conn,_) in self.sessions.items()})
                ready=[sock for sock,(_,conn) in mapping.items() if conn.frames]
                if not ready:
                    ready,_,_=select.select(list(mapping),[],[],0.5)
                for sock in ready:
                    peer,conn=mapping[sock]
                    if peer is None:
                        self.on_notification(conn.receive())
                    elif peer in self.sessions:
                        try:
                            self.on_session(peer,conn.receive())
                        except (OSError,ProtocolError):
                            self.close_peer(peer)
                self.tick()
        finally:
            self.close()

    def close(self):
        for peer in list(self.sessions):
            self.close_peer(peer)
        self.finish("unknown")
        self.ns.close()
        self.roster.invalidate()

def run_provider(factory,stop,report=lambda platform,status:None,platform=None):
    """Independent reconnect loop. Report only fixed status, never raw errors."""
    delay=1
    while not stop.is_set():
        worker=None
        try:
            report(platform,"connecting")
            worker=factory()
            report(platform,"connected")
            worker.run(stop)
        except Exception:
            report(platform,"disconnected")
        finally:
            if worker is not None:
                worker.close()
        if stop.wait(delay):
            break
        delay=min(60,delay*2)

def start_dual(factories,stop,report=lambda platform,status:None):
    """Caller must hold per-provider process locks before invoking factories."""
    if set(factories)!={"escargot","crosstalk"}:
        raise ValueError("Exactly two independent MSN factories required")
    threads=[threading.Thread(target=run_provider,args=(factory,stop,report,p),name="msn-"+p) for p,factory in factories.items()]
    for thread in threads:
        thread.start()
    return threads
