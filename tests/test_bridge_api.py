import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from bridge_core import Bridge,Endpoint
from bridge_api import API,server

ADMIN="a"*48
GATEWAY="b"*48
EP={"platform":"escargot","address":"peer@example.invalid"}

class APITests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.bridge=Bridge(Path(t.name)/"db")
        self.api=API(self.bridge,ADMIN,GATEWAY)
        self.bridge.register(Endpoint(**EP),"room",True)
    def call(self,path,role,body):
        return self.api.call("/v1/"+path,role,body)
    def grant(self,who="email:1",allowed=True):
        status,version=self.call("admin/grant-version","admin",{"actor":who})
        self.assertEqual(status,200)
        self.assertEqual(self.call("admin/grant","admin",dict(EP,actor=who,allowed=allowed,expected_version=version["version"]))[0],200)
    def test_role_separation(self):
        self.assertEqual(self.call("admin/grant","gateway",dict(EP,actor="email:1",allowed=True))[0],403)
        self.assertEqual(self.call("im/contacts","admin",{"actor":"email:1"})[0],403)
        self.assertEqual(self.call("im/contacts",None,{"actor":"email:1"})[0],401)
        with self.assertRaises(ValueError):
            API(self.bridge,ADMIN,ADMIN)
    def test_admin_snapshot_fences_browser_intent(self):
        self.assertEqual(self.call("admin/grant-snapshot","gateway",{})[0],403)
        self.assertEqual(self.call("admin/grant-snapshot","admin",{"actor":"email:1"})[0],400)
        status,snapshot=self.call("admin/grant-snapshot","admin",{})
        self.assertEqual(status,200)
        self.assertEqual(snapshot,{"revision":0,"contacts":[dict(EP,room="room",enabled=True)]})
        self.assertEqual(self.call("admin/contacts","admin",{}),(200,{"contacts":snapshot["contacts"]}))
        self.bridge.revoke_actor("email:1")
        # A freshly read actor version cannot rescue a stale page revision.
        version=self.bridge.grant_version("email:1")
        stale=dict(EP,actor="email:1",allowed=True,expected_version=version,expected_revision=snapshot["revision"])
        self.assertEqual(self.call("admin/grant","admin",stale)[0],409)
        self.assertEqual(self.call("im/contacts","gateway",{"actor":"email:1"}),(200,{"contacts":[]}))
        fresh=self.call("admin/grant-snapshot","admin",{})[1]["revision"]
        self.assertEqual(self.call("admin/grant","admin",dict(stale,expected_revision=fresh))[0],200)

    def test_default_deny_and_revoke(self):
        req=dict(EP,actor="email:1",body="hello")
        self.assertEqual(self.call("im/send","gateway",req)[0],403)
        self.grant()
        self.assertEqual(self.call("im/send","gateway",req)[0],202)
        self.assertEqual(self.call("im/contacts","gateway",{"actor":"email:1"})[1]["contacts"],[EP])
        self.grant(allowed=False)
        self.assertEqual(self.call("im/send","gateway",req)[0],403)
        self.assertEqual(self.call("im/history","gateway",dict(EP,actor="email:1"))[0],403)
        self.assertEqual(self.bridge.pending(),[])
    def test_revoke_actor_is_atomic_and_idempotent(self):
        from delivery import Delivery
        peer=Endpoint("telegram","123")
        self.bridge.register(peer,"room",True)
        self.grant()
        self.bridge.grant("email:1",peer,True)
        self.grant("email:2")
        job=self.bridge.send_as("email:1",Endpoint(**EP),"already claimed")
        self.assertEqual(Delivery(self.bridge).claim("escargot")[0],job)
        self.bridge.send_as("email:1",Endpoint(**EP),"pending one")
        self.bridge.send_as("email:1",peer,"pending two")
        other=self.bridge.send_as("email:2",Endpoint(**EP),"other user")
        self.bridge.receive(Endpoint(**EP),"relay-1","Peer","relay message")
        payload={"actor":"email:1"}
        self.assertEqual(self.call("admin/revoke-actor","gateway",payload)[0],403)
        self.assertEqual(self.call("admin/revoke-actor",None,payload)[0],401)
        self.assertEqual(self.call("admin/revoke-actor","admin",payload),(200,{"revoked":2,"cancelled":2}))
        self.assertEqual(self.call("admin/revoke-actor","admin",payload),(200,{"revoked":0,"cancelled":0}))
        self.assertEqual(self.call("im/contacts","gateway",payload),(200,{"contacts":[]}))
        for ep in (EP,dict(platform="telegram",address="123")):
            self.assertEqual(self.call("im/send","gateway",dict(ep,actor="email:1",body="denied"))[0],403)
            self.assertEqual(self.call("im/history","gateway",dict(ep,actor="email:1"))[0],403)
        self.assertEqual(self.call("im/contacts","gateway",{"actor":"email:2"})[1]["contacts"],[EP])
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"sending")
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(other,)).fetchone()[0],"pending")
            self.assertEqual(c.execute("SELECT count(*) FROM outbox WHERE actor IS NULL AND status='pending'").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE actor='email:1' AND action='revoke'").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT count(*) FROM outbox WHERE actor='email:1' AND status='cancelled'").fetchone()[0],2)
        Delivery(self.bridge).finish(job,"sent")
        self.grant()
        self.assertEqual(self.call("im/contacts","gateway",payload)[1]["contacts"],[EP])
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM outbox WHERE actor='email:1' AND status='cancelled'").fetchone()[0],2)

    def test_revoke_actor_rejects_invalid_payload(self):
        for payload in ({}, {"actor":""}, {"actor":123}, {"actor":"x"*129}, {"actor":"email:1","allowed":True}):
            self.assertEqual(self.call("admin/revoke-actor","admin",payload)[0],400)
        self.assertEqual(self.call("admin/revoke-actor","admin",{"actor":"email:999"}),(200,{"revoked":0,"cancelled":0}))

    def test_history_dedup_and_sender_isolation(self):
        self.grant()
        self.grant("email:2")
        self.bridge.receive(Endpoint(**EP),"1","Peer","你好")
        self.bridge.receive(Endpoint(**EP),"1","Peer","你好")
        self.call("im/send","gateway",dict(EP,actor="email:1",body="one"))
        self.call("im/send","gateway",dict(EP,actor="email:2",body="two"))
        status,res=self.call("im/history","gateway",dict(EP,actor="email:1"))
        self.assertEqual(status,200)
        self.assertEqual([x["body"] for x in res["incoming"]],["你好"])
        self.assertEqual([x["body"] for x in res["outgoing"]],["one"])
        self.assertEqual(self.call("im/history","gateway",dict(EP,actor="email:3"))[0],403)
    def test_opt_out_blocks_read_and_does_not_store(self):
        self.grant()
        self.bridge.receive(Endpoint(**EP),"1","Peer","停止Skyski互联")
        self.bridge.receive(Endpoint(**EP),"2","Peer","private")
        self.assertEqual(self.call("im/history","gateway",dict(EP,actor="email:1"))[0],403)
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM inbox").fetchone()[0],0)
    def test_invalid_request_and_unknown_contact(self):
        self.assertEqual(self.call("admin/grant","admin",dict(EP,actor="email:1",allowed="true",expected_version=0))[0],400)
        self.assertEqual(self.call("admin/grant","admin",dict(EP,address="missing@example.invalid",actor="email:1",allowed=True,expected_version=0))[0],409)
        self.assertEqual(self.call("im/history","gateway",dict(EP,actor="email:1",limit=True))[0],400)
    def test_http_loopback_auth_and_browser_rejection(self):
        s=server(self.api,0)
        self.addCleanup(s.server_close)
        thread=threading.Thread(target=s.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(s.shutdown)
        def request(token=None,origin=None,raw=None):
            c=http.client.HTTPConnection("127.0.0.1",s.server_port,timeout=5)
            try:
                headers={"Content-Type":"application/json"}
                if token is not None:
                    headers["Authorization"]="Bearer "+token
                if origin is not None:
                    headers["Origin"]=origin
                c.request("POST","/v1/im/contacts",raw or json.dumps({"actor":"email:1"}),headers)
                r=c.getresponse()
                self.assertEqual(r.getheader("Cache-Control"),"no-store")
                return r.status,json.loads(r.read())
            finally:
                c.close()
        self.assertEqual(request()[0],401)
        self.assertEqual(request(GATEWAY,"https://example.invalid")[0],403)
        self.assertEqual(request(GATEWAY,raw='{"actor":"email:1","actor":"email:2"}')[0],400)
        self.assertEqual(request(GATEWAY),(200,{"contacts":[]}))
        # A rejected body must not cause TCP reset, be parsed, or reach API.call.
        from unittest.mock import patch
        with patch.object(self.api,"call",side_effect=AssertionError("Rejected request dispatched")):
            for _ in range(3):
                self.assertEqual(request(raw="x"*32768),(401,{"error":"unauthorized"}))
                self.assertEqual(request(GATEWAY,"https://example.invalid",raw="x"*32768),(403,{"error":"forbidden"}))
        self.assertEqual(request(GATEWAY),(200,{"contacts":[]}))

if __name__=="__main__":
    unittest.main()
