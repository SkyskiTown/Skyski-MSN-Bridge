"""Connect notification login and a configured ticket provider.

Experimental: successful return means notification login only, not presence,
contact sync, or a running bridge. Caller owns returned connection.
"""
import time
from msnp_login import NotificationLogin
from msnp_transport import WireConnection
from msnp_wire import ProtocolError

def authenticate(profile, address, account, password, ticket_provider, *,
                 allow_legacy_tcp=False, version="MSNP8", timeout=15,
                 overall_timeout=90, connect=None):
    if not 0<overall_timeout<=180 or not 0<timeout<=30:
        raise ValueError("Invalid timeout")
    login=NotificationLogin(profile,account,version)
    connect=connect or WireConnection.connect
    deadline=time.monotonic()+overall_timeout
    conn=None
    try:
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise ProtocolError("Login deadline exceeded")
            conn=connect(profile,address,allow_legacy_tcp=allow_legacy_tcp,timeout=min(timeout,remaining))
            conn.send(login.start())
            while True:
                if time.monotonic()>=deadline:
                    raise ProtocolError("Login deadline exceeded")
                event=login.handle(conn.receive())
                if time.monotonic()>=deadline:
                    raise ProtocolError("Login deadline exceeded")
                if event[0]=="send":
                    conn.send(event[1])
                elif event[0]=="ticket_required":
                    ticket=ticket_provider.get_ticket(account,password,event[1])
                    if time.monotonic()>=deadline:
                        raise ProtocolError("Login deadline exceeded")
                    conn.send(login.submit_ticket(ticket))
                elif event[0]=="redirect":
                    host,port=event[1]
                    conn.close()
                    conn=None
                    address=f"{host}:{port}"
                    break
                elif event[0]=="authenticated":
                    return conn
                else:
                    raise ProtocolError("Notification login rejected")
    except Exception:
        if conn is not None:
            conn.close()
        raise
