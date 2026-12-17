import tempfile
import unittest
from pathlib import Path
from bridge_core import Bridge,Endpoint
from delivery import Delivery

class RevokedClaimTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/"db"
        self.b=Bridge(self.path)
        self.e=Endpoint("escargot","peer@example.invalid")
        self.b.register(self.e,"room",True)
        self.b.grant("email:1",self.e,True)
        self.d=Delivery(self.b)
    def claim(self):
        job=self.b.send_as("email:1",self.e,"old")
        self.assertEqual(self.d.claim("escargot")[0],job)
        return job
    def state(self,job):
        with self.b.transaction() as c:
            return c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0]
    def test_contact_grant_revoke_then_regrant_before_dispatch(self):
        job=self.claim()
        self.b.grant("email:1",self.e,False)
        self.b.grant("email:1",self.e,True)
        self.assertEqual(self.state(job),"sending")
        # Restarting the database wrapper must not lose the durable marker.
        d=Delivery(Bridge(self.path))
        self.assertFalse(d.before_dispatch(job))
        self.assertEqual(self.state(job),"cancelled")
        fresh=self.claim()
        self.assertTrue(d.before_dispatch(fresh))
        d.finish(fresh,"sent")
    def test_optout_then_optin_prevents_retry(self):
        job=self.claim()
        self.b.receive(self.e,"1","Peer","停止Skyski互联")
        self.b.receive(self.e,"2","Peer","开始Skyski互联")
        self.d.finish(job,"pending")
        self.assertEqual(self.state(job),"cancelled")
        self.assertIsNone(self.d.claim("escargot"))
    def test_ack_and_unknown_are_not_rewritten_as_cancelled(self):
        for outcome in ("sent","unknown","failed"):
            job=self.claim()
            self.b.revoke_actor("email:1")
            self.b.grant("email:1",self.e,True)
            self.d.finish(job,outcome)
            self.assertEqual(self.state(job),outcome)
    def test_recovery_is_conservative(self):
        job=self.claim()
        self.b.revoke_actor("email:1")
        self.d.recover("escargot")
        self.assertEqual(self.state(job),"unknown")
        with self.b.transaction() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM revoked_claims").fetchone()[0],0)
