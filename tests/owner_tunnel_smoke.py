"""Host-side HTTP verification against the real Docker owner tunnel."""
import http.client
import re
import time
from urllib.parse import urlencode

def request(path="/",body=None,cookie="",origin="http://127.0.0.1:8766",host="127.0.0.1:8766"):
    conn=http.client.HTTPConnection("127.0.0.1",8766,timeout=8)
    try:
        headers={"Host":host}
        if cookie:
            headers["Cookie"]=cookie
        if body is not None:
            headers.update({"Origin":origin,"Content-Type":"application/x-www-form-urlencoded"})
        conn.request("POST" if body is not None else "GET",path,None if body is None else urlencode(body),headers)
        r=conn.getresponse()
        return r.status,r.read().decode(),r.getheader("Set-Cookie","")
    finally:
        conn.close()

for _ in range(20):
    try:
        status,html,_=request()
        if status==200:
            break
    except OSError:
        pass
    time.sleep(.5)
else:
    raise RuntimeError("Owner tunnel not ready")
assert "所有者登录" in html and "平台运行状态" not in html
assert request(host="evil.invalid")[0]==403
assert request("/login",{"password":"w"*48},origin="http://evil.invalid")[0]==403
status,_,cookie=request("/login",{"password":"w"*48})
assert status==303 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
cookie=cookie.split(";",1)[0]
status,html,_=request(cookie=cookie)
assert status==200 and "平台运行状态" in html
csrf=re.search(r'name="csrf" value="([^"]+)"',html).group(1)
assert request("/contact",{"platform":"telegram","address":"456","room":"tunnel","csrf":"wrong"},cookie)[0]==403
assert request("/contact",{"platform":"telegram","address":"456","room":"tunnel","csrf":csrf},cookie)[0]==303
assert "456" in request(cookie=cookie)[1]
assert request("/v1/im/contacts",{"actor":"email:1","csrf":csrf},cookie)[0]==404
assert request("/logout",{"csrf":csrf},cookie)[0]==303
assert "所有者登录" in request(cookie=cookie)[1]
print("Owner tunnel authentication, origin, CSRF, logout and fixed destination passed.")
