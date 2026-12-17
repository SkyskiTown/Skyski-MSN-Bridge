import tempfile
import unittest
from pathlib import Path
from bridge_core import Bridge, Endpoint

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"bridge.db"
        self.b = Bridge(self.path)
        self.e = Endpoint("escargot","e@example.invalid")
        self.c = Endpoint("crosstalk","c@example.invalid")
        self.t = Endpoint("telegram","-100123")
        self.other = Endpoint("telegram","-100456")
        for endpoint in (self.e,self.c,self.t):
            self.b.register(endpoint,"shared",True)
        self.b.register(self.other,"private",True)

    def test_routes_without_echo_or_cross_room(self):
        jobs = self.b.receive(self.e,"1","Kevin","你好")
        self.assertEqual(len(jobs),2)
        self.assertEqual({x[1] for x in self.b.pending()},{"crosstalk","telegram"})
        self.assertEqual(self.b.receive(self.e,"1","Kevin","你好"),[])
        self.assertEqual(self.b.receive(self.c,"2","Bot","echo",own_message=True),[])

    def test_permissions_default_deny_and_revoke(self):
        with self.assertRaises(PermissionError):
            self.b.send_as("email:2",self.e,"hello")
        self.b.grant("email:2",self.e,True)
        self.b.send_as("email:2",self.e,"hello")
        with self.assertRaises(PermissionError):
            self.b.send_as("email:2",self.c,"hello")
        self.b.grant("email:2",self.e,False)
        self.assertEqual(self.b.pending(),[])
        with self.assertRaises(PermissionError):
            self.b.send_as("email:2",self.e,"hello")

    def test_contact_opt_out_and_restart(self):
        self.b.receive(self.c,"1","C","停止Skyski互联")
        self.b = Bridge(self.path)
        self.assertEqual(len(self.b.receive(self.e,"2","E","test")),1)
        self.assertEqual(self.b.receive(self.c,"3","C","test"),[])
        self.b.receive(self.c,"4","C","开始Skyski互联")
        self.assertEqual(len(self.b.receive(self.c,"5","C","test")),2)

    def test_unknown_and_invalid(self):
        self.assertEqual(self.b.receive(Endpoint("escargot","unknown"),"1","U","hi"),[])
        with self.assertRaises(ValueError):
            Endpoint("unknown","id")
        with self.assertRaises(ValueError):
            self.b.receive(self.e,"3","E","")

if __name__ == "__main__":
    unittest.main()
