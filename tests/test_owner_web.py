import http.client
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode
from bridge_core import Bridge,Endpoint
from owner_web import Sessions,server

PASSWORD="owner_test_"+"x"*40

class WebTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.bridge=Bridge(Path(t.name)/"db")
        self.server=server(self.bridge,PASSWORD,0)
        self.addCleanup(self.server.server_close)
        thread=threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.cookie=""
    def request(self,path="/",data=None,origin=True,host=None):
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        headers={"Cookie":self.cookie}
        if host:
            headers["Host"]=host
        if data is not None:
            headers["Content-Type"]="application/x-www-form-urlencoded"
            if origin:
                headers["Origin"]="http://127.0.0.1:"+str(self.server.server_port)
        try:
            c.request("GET" if data is None else "POST",path,None if data is None else urlencode(data),headers)
            r=c.getresponse()
            cookie=r.getheader("Set-Cookie")
            if cookie:
                self.cookie=cookie.split(";",1)[0]
            self.assertEqual(r.getheader("Cache-Control"),"no-store")
            return r.status,r.read().decode("utf-8")
        finally:
            c.close()
    def login(self):
        self.assertEqual(self.request("/login",{"password":PASSWORD})[0],303)
        status,body=self.request()
        self.assertEqual(status,200)
        self.assertNotIn(PASSWORD,body)
        return re.search(r'name="csrf" value="([^"]+)"',body).group(1)
    def revision(self,body=None):
        if body is None:
            status,body=self.request()
            self.assertEqual(status,200)
        return re.search(r'name="expected_revision" value="([0-9]+)"',body).group(1)
    def test_auth_and_origin(self):
        guest=self.request()[1]
        self.assertIn("所有者登录",guest)
        self.assertNotIn("平台运行状态",guest)
        self.assertEqual(self.request("/login",{"password":PASSWORD},origin=False)[0],403)
        self.assertEqual(self.request("/login",{"password":"wrong"})[0],401)
        self.assertEqual(self.request("/grant",{"allowed":"1"})[0],403)
        self.assertEqual(self.request(host="evil.invalid")[0],403)
        # Preserve denial even for large bodies on the early rejection path.
        for _ in range(3):
            self.assertEqual(self.request("/login",{"password":"x"*16000},origin=False)[0],403)
            self.assertEqual(self.request("/login",{"password":"x"*16000},host="evil.invalid")[0],403)
        self.assertIn("所有者登录",self.request()[1])
    def test_register_grant_revoke(self):
        csrf=self.login()
        ep={"platform":"escargot","address":"peer@example.invalid"}
        self.assertEqual(self.request("/contact",dict(ep,csrf=csrf,room="test",enabled="1"))[0],303)
        grant=dict(ep,csrf=csrf,actor="email:1",allowed="1",expected_revision=self.revision())
        self.assertEqual(self.request("/grant",dict(grant,csrf="wrong"))[0],403)
        self.assertEqual(self.request("/grant",grant)[0],303)
        self.assertIn("email:1",self.request()[1])
        self.bridge.send_as("email:1",Endpoint(**ep),"hello")
        self.assertEqual(self.request("/grant",dict(grant,allowed="0",expected_revision=self.revision()))[0],303)
        self.assertEqual(self.bridge.pending(),[])
        self.assertNotIn("email:1</td>",self.request()[1])
    def test_revoke_between_version_read_and_grant_returns_conflict(self):
        from unittest.mock import patch
        from bridge_api import API
        csrf=self.login()
        ep={"platform":"escargot","address":"peer@example.invalid"}
        self.bridge.register(Endpoint(**ep),"test",True)
        original=API.call
        def concurrent_revoke(api,path,role,body):
            result=original(api,path,role,body)
            if path=="/v1/admin/grant-version" and result[0]==200:
                self.bridge.revoke_actor(body["actor"])
            return result
        grant=dict(ep,csrf=csrf,actor="email:1",allowed="1",expected_revision=self.revision())
        with patch.object(API,"call",concurrent_revoke):
            status,body=self.request("/grant",grant)
            self.assertEqual(status,409)
            self.assertIn("授权状态已变化",body)
        with self.assertRaises(PermissionError):
            self.bridge.send_as("email:1",Endpoint(**ep),"denied")
        self.assertEqual(self.request("/grant",dict(grant,expected_revision=self.revision()))[0],303)

    def test_old_page_cannot_restore_revoked_grants(self):
        csrf=self.login()
        ep=Endpoint("escargot","peer@example.invalid")
        self.bridge.register(ep,"test",True)
        grant=dict(platform=ep.platform,address=ep.address,csrf=csrf,actor="email:1",allowed="1",
                   expected_revision=self.revision())
        # An empty revoke must also invalidate an earlier page.
        self.bridge.revoke_actor("email:1")
        status,body=self.request("/grant",grant)
        self.assertEqual(status,409)
        self.assertIn("授权状态已变化",body)
        with self.assertRaises(PermissionError):
            self.bridge.send_as("email:1",ep,"denied")
        # Only explicitly re-submitting using the new page is permitted.
        fresh=dict(grant,expected_revision=self.revision(body))
        self.assertEqual(self.request("/grant",fresh)[0],303)
        old_revoke=dict(fresh,allowed="0",expected_revision=self.revision())
        self.bridge.revoke_actor("email:1")
        self.bridge.grant("email:1",ep,True)
        self.assertEqual(self.request("/grant",old_revoke)[0],409)
        self.bridge.send_as("email:1",ep,"still allowed")

    def test_missing_invalid_and_unrelated_revision(self):
        csrf=self.login()
        ep=Endpoint("telegram","123")
        self.bridge.register(ep,"test",True)
        grant=dict(platform=ep.platform,address=ep.address,csrf=csrf,actor="email:1",allowed="1")
        self.assertEqual(self.request("/grant",grant)[0],400)
        for bad in ("", "-1", "x", "9"*20):
            self.assertEqual(self.request("/grant",dict(grant,expected_revision=bad))[0],400)
        revision=self.revision()
        # Global revision is deliberately conservative for the arbitrary actor form.
        self.bridge.revoke_actor("email:2")
        self.assertEqual(self.request("/grant",dict(grant,expected_revision=revision))[0],409)
        with self.assertRaises(PermissionError):
            self.bridge.send_as("email:1",ep,"denied")
        self.assertEqual(self.request("/grant",dict(grant,expected_revision=self.revision()))[0],303)

    def test_logout_and_escape(self):
        self.bridge.register(Endpoint("telegram","123"),"<script>alert(1)</script>",True)
        csrf=self.login()
        body=self.request()[1]
        self.assertNotIn("<script>",body)
        self.assertIn("&lt;script&gt;",body)
        old=self.cookie
        self.assertEqual(self.request("/logout",{"csrf":csrf})[0],303)
        self.cookie=old
        self.assertIn("所有者登录",self.request()[1])
    def test_login_throttle(self):
        s=Sessions(PASSWORD)
        for _ in range(5):
            self.assertIsNone(s.login("wrong"))
        self.assertIsNone(s.login(PASSWORD))
