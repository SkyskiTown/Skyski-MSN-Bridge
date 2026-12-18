import tempfile
import unittest
from pathlib import Path
from bridge_core import Bridge,Endpoint
from bridge_api import API

class VersionTests(unittest.TestCase):
    def test_stale_grant_after_revoke_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"db"
            b=Bridge(path)
            ep=Endpoint("telegram","123")
            b.register(ep,"room",True)
            api=API(b,"a"*48,"b"*48)
            who={"actor":"email:1"}
            payload=dict(who,platform="telegram",address="123",allowed=True,expected_version=0)
            self.assertEqual(api.call("/v1/admin/grant-version","gateway",who)[0],403)
            legacy=dict(payload)
            del legacy["expected_version"]
            self.assertEqual(api.call("/v1/admin/grant","admin",legacy)[0],400)
            self.assertEqual(api.call("/v1/im/contacts","gateway",who),(200,{"contacts":[]}))
            self.assertEqual(api.call("/v1/admin/grant-version","admin",who),(200,{"version":0}))
            self.assertEqual(api.call("/v1/admin/revoke-actor","admin",who)[0],200)
            api=API(Bridge(path),"a"*48,"b"*48)
            self.assertEqual(api.call("/v1/admin/grant","admin",payload)[0],409)
            self.assertEqual(api.call("/v1/im/contacts","gateway",who),(200,{"contacts":[]}))
            payload["expected_version"]=1
            self.assertEqual(api.call("/v1/admin/grant","admin",payload)[0],200)
            self.assertEqual(api.call("/v1/admin/grant","admin",payload)[0],409)
            self.assertEqual(api.call("/v1/admin/grant-version","admin",who),(200,{"version":2}))
            for invalid in (None,True,-1,"2"):
                self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,expected_version=invalid))[0],400)
            self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,allowed=False,expected_version=2))[0],200)
            self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,expected_version=2))[0],409)

    def test_revision_persists_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"db"
            b=Bridge(path)
            ep=Endpoint("telegram","123")
            b.register(ep,"room",True)
            api=API(b,"a"*48,"b"*48)
            payload=dict(actor="email:1",platform=ep.platform,address=ep.address,allowed=True,
                         expected_version=0,expected_revision=0)
            # Unknown contact must roll back both counters.
            self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,address="456"))[0],409)
            self.assertEqual(api.call("/v1/admin/grant","admin",payload)[0],200)
            b.revoke_actor("email:2")
            b=Bridge(path)
            api=API(b,"a"*48,"b"*48)
            payload["expected_version"]=1
            for invalid in (None,True,-1,"2"):
                self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,expected_revision=invalid))[0],400)
            self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,expected_revision=1))[0],409)
            self.assertEqual(api.call("/v1/admin/grant","admin",dict(payload,expected_revision=2))[0],200)
