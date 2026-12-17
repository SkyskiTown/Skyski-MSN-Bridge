import unittest
import tempfile
from pathlib import Path
from msnp_roster import Roster,Contact
from msnp_login import ServerProfile
from msnp_dispatch import Dispatch
from msnp_wire import Frame,ProtocolError
from bridge_core import Bridge,Endpoint
from delivery import Delivery
from msnp_worker import Worker

class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.peer="peer@example.invalid"
        self.roster=Roster("test","test")
        self.roster.state="online"
        self.roster.contacts[self.peer]=Contact(self.peer,"Peer",3,(),"NLN")
        self.profile=ServerProfile("escargot",frozenset({"sb.example.invalid"}))
        self.d=Dispatch("escargot",self.roster,self.profile,lambda p:p==self.peer)
    def f(self,c,*a):
        return self.d.handle(Frame(c,a))
    def test_outgoing(self):
        self.assertEqual(self.d.request(self.peer),b"XFR 5 SB\r\n")
        kind,i=self.f("XFR","5","SB","sb.example.invalid:1863","CKI","ticket")[0]
        self.assertEqual((kind,i.peer,i.session_id),("outgoing",self.peer,None))
        self.assertNotIn("ticket",repr(i))
    def test_incoming(self):
        kind,i=self.f("RNG","123","sb.example.invalid:1863","CKI","secret",self.peer,"Peer")[0]
        self.assertEqual((kind,i.session_id),("incoming","123"))
        self.assertEqual(self.f("RNG","124","sb.example.invalid:1863","CKI","secret","unknown@example.invalid","Other"),[("ignored",)])
    def test_redirect_isolation(self):
        self.d.request(self.peer)
        with self.assertRaises(ProtocolError):
            self.f("XFR","5","SB","evil.example.invalid:1863","CKI","ticket")
        with self.assertRaises(ValueError):
            Dispatch("crosstalk",self.roster,self.profile,lambda p:True)
    def test_blocked_and_stale(self):
        self.roster.contacts[self.peer]=Contact(self.peer,"Peer",5,(),"NLN")
        with self.assertRaises(PermissionError):
            self.d.request(self.peer)
        self.assertEqual(self.f("RNG","123","sb.example.invalid:1863","CKI","secret",self.peer,"Peer"),[("ignored",)])

class FakeConnection:
    def __init__(self):
        self.sent=[]
        self.closed=False
    def send(self,data):
        self.sent.append(data)
    def close(self):
        self.closed=True

class WorkerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge=Bridge(Path(temp.name)/"db")
        self.delivery=Delivery(self.bridge)
        self.peer="peer@example.invalid"
        self.endpoint=Endpoint("escargot",self.peer)
        self.t=Endpoint("telegram","123")
        self.bridge.register(self.endpoint,"room",True)
        self.bridge.register(self.t,"room",True)
        self.roster=Roster("product","key")
        self.roster.state="online"
        self.roster.contacts[self.peer]=Contact(self.peer,"Peer",3,(),"NLN")
        self.ns=FakeConnection()
        self.sb=FakeConnection()
        self.w=Worker(self.bridge,self.delivery,"escargot","bot@example.invalid",self.roster,self.ns,ServerProfile("escargot",frozenset({"sb.example.invalid"})),connect=lambda *a,**k:self.sb)
        self.addCleanup(self.w.close)
    def test_outbound_end_to_end_mock(self):
        j=self.bridge.receive(self.t,"1","T","hello")[0]
        self.w.pump_outbound()
        self.assertEqual(self.ns.sent[-1],b"XFR 5 SB\r\n")
        self.w.on_notification(Frame("XFR",("5","SB","sb.example.invalid:1863","CKI","ticket")))
        self.w.on_session(self.peer,Frame("USR",("1","OK","bot@example.invalid","Bot")))
        self.w.on_session(self.peer,Frame("CAL",("2","RINGING","123")))
        self.w.on_session(self.peer,Frame("JOI",(self.peer,"Peer")))
        self.w.pump_outbound()
        self.assertTrue(self.sb.sent[-1].startswith(b"MSG 3 A "))
        self.w.on_session(self.peer,Frame("ACK",("3",)))
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(j,)).fetchone()[0],"sent")
    def test_revocation_during_switchboard_setup_prevents_message(self):
        self.bridge.grant("email:1",self.endpoint,True)
        job=self.bridge.send_as("email:1",self.endpoint,"must not send")
        self.w.pump_outbound()
        self.assertEqual(self.w.job[0],job)
        self.bridge.revoke_actor("email:1")
        self.bridge.grant("email:1",self.endpoint,True)
        self.w.on_notification(Frame("XFR",("5","SB","sb.example.invalid:1863","CKI","ticket")))
        self.w.on_session(self.peer,Frame("USR",("1","OK","bot@example.invalid","Bot")))
        self.w.on_session(self.peer,Frame("CAL",("2","RINGING","123")))
        self.w.on_session(self.peer,Frame("JOI",(self.peer,"Peer")))
        self.w.pump_outbound()
        self.assertFalse(any(p.startswith(b"MSG ") for p in self.sb.sent))
        self.assertIsNone(self.w.job)
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"cancelled")

    def test_offline_peer_does_not_claim(self):
        self.roster.contacts[self.peer]=Contact(self.peer,"Peer",3,(),"FLN")
        self.bridge.receive(self.t,"1","T","hello")
        self.w.pump_outbound()
        self.assertEqual(len(self.bridge.pending()),1)
        self.assertEqual(self.ns.sent,[])
