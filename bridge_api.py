"""Loopback-only JSON API for trusted owner and authenticated Email backend.

No browser-facing authentication or public HTTP exposure. The gateway must
derive actor from its authenticated, active user session, not request input.
"""
import argparse
import hmac
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from bridge_core import Bridge,Endpoint
from http_rejection import discard_rejected_body

MAX_BODY=32768

def fields(body,required,optional=()):
    if not isinstance(body,dict) or not set(required)<=set(body) or set(body)-set(required)-set(optional):
        raise ValueError("Invalid fields")

def actor(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,128}",value):
        raise ValueError("Invalid actor")
    return value

def endpoint(body):
    p,a=body["platform"],body["address"]
    if not isinstance(p,str) or not isinstance(a,str):
        raise ValueError("Invalid endpoint")
    if p in ("escargot","crosstalk"):
        if not re.fullmatch(r"[!-~]{3,254}",a) or a.count("@")!=1 or not all(a.split("@")):
            raise ValueError("Invalid MSN address")
        a=a.lower()
    elif p=="telegram":
        if not re.fullmatch(r"-?[0-9]{1,20}(?::[0-9]{1,20})?",a):
            raise ValueError("Invalid Telegram address")
    return Endpoint(p,a)

def key(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}",value):
        raise ValueError("Use a random API token of at least 32 characters")
    return value.encode("ascii")

class API:
    def __init__(self,bridge,admin_key,gateway_key):
        self.bridge=bridge
        self.admin=key(admin_key)
        self.gateway=key(gateway_key)
        if hmac.compare_digest(self.admin,self.gateway):
            raise ValueError("Admin and gateway keys must differ")

    def role(self,authorization):
        if not isinstance(authorization,str) or not authorization.startswith("Bearer "):
            return None
        try:
            token=authorization[7:].encode("ascii")
        except UnicodeError:
            return None
        if hmac.compare_digest(token,self.admin):
            return "admin"
        if hmac.compare_digest(token,self.gateway):
            return "gateway"
        return None

    def call(self,path,role,body):
        try:
            if role is None:
                return 401,{"error":"unauthorized"}
            if path.startswith("/v1/admin/"):
                if role!="admin":
                    return 403,{"error":"forbidden"}
                return self.admin_call(path,body)
            if path.startswith("/v1/im/"):
                if role!="gateway":
                    return 403,{"error":"forbidden"}
                return self.gateway_call(path,body)
            return 404,{"error":"not found"}
        except PermissionError:
            return 403,{"error":"forbidden"}
        except (ValueError,KeyError,TypeError):
            return 400,{"error":"invalid request"}
        except sqlite3.IntegrityError:
            return 409,{"error":"conflict"}
        except sqlite3.Error:
            return 503,{"error":"database unavailable"}

    def admin_call(self,path,b):
        if path=="/v1/admin/contact":
            fields(b,("platform","address","room"),("enabled",))
            if not isinstance(b["room"],str) or type(b.get("enabled",False)) is not bool:
                raise ValueError("Invalid contact")
            self.bridge.register(endpoint(b),b["room"],b.get("enabled",False))
            return 201,{"created":True}
        if path=="/v1/admin/grant-version":
            fields(b,("actor",))
            return 200,{"version":self.bridge.grant_version(actor(b["actor"]))}
        if path=="/v1/admin/grant":
            fields(b,("actor","platform","address","allowed","expected_version"),("expected_revision",))
            if type(b["expected_version"]) is not int or b["expected_version"]<0:
                raise ValueError("Invalid version")
            if "expected_revision" in b and (type(b["expected_revision"]) is not int or b["expected_revision"]<0):
                raise ValueError("Invalid revision")
            self.bridge.grant(actor(b["actor"]),endpoint(b),b["allowed"],b["expected_version"],
                              expected_revision=b.get("expected_revision"))
            return 200,{"updated":True}
        if path=="/v1/admin/revoke-actor":
            fields(b,("actor",))
            return 200,self.bridge.revoke_actor(actor(b["actor"]))
        if path in ("/v1/admin/contacts","/v1/admin/grant-snapshot"):
            fields(b,())
            with self.bridge.transaction() as c:
                rows=c.execute("SELECT platform,address,room,enabled FROM contacts ORDER BY platform,address LIMIT 1000").fetchall()
                result={"contacts":[dict(platform=p,address=a,room=r,enabled=bool(e)) for p,a,r,e in rows]}
                if path=="/v1/admin/grant-snapshot":
                    result["revision"]=self.bridge.revision(c)
            return 200,result
        return 404,{"error":"not found"}

    def gateway_call(self,path,b):
        if path=="/v1/im/contacts":
            fields(b,("actor",))
            who=actor(b["actor"])
            with self.bridge.transaction() as c:
                rows=c.execute("""SELECT t.platform,t.address FROM grants g JOIN contacts t
                ON t.platform=g.platform AND t.address=g.address
                WHERE g.actor=? AND t.enabled=1 ORDER BY t.platform,t.address LIMIT 1000""",(who,)).fetchall()
            return 200,{"contacts":[dict(platform=p,address=a) for p,a in rows]}
        if path=="/v1/im/send":
            fields(b,("actor","platform","address","body"))
            job=self.bridge.send_as(actor(b["actor"]),endpoint(b),b["body"])
            return 202,{"job":job,"status":"pending"}
        if path=="/v1/im/history":
            fields(b,("actor","platform","address"),("limit",))
            who=actor(b["actor"])
            ep=endpoint(b)
            limit=b.get("limit",50)
            if type(limit) is not int or not 1<=limit<=100:
                raise ValueError("Invalid limit")
            with self.bridge.transaction() as c:
                allowed=c.execute("""SELECT 1 FROM grants g JOIN contacts t
                  ON g.platform=t.platform AND g.address=t.address
                  WHERE g.actor=? AND g.platform=? AND g.address=? AND t.enabled=1""",(who,ep.platform,ep.address)).fetchone()
                if not allowed:
                    raise PermissionError()
                incoming=c.execute("SELECT id,nickname,body,created_at FROM inbox WHERE platform=? AND address=? ORDER BY id DESC LIMIT ?",(ep.platform,ep.address,limit)).fetchall()
                outgoing=c.execute("SELECT id,body,status,created_at FROM outbox WHERE actor=? AND platform=? AND address=? ORDER BY id DESC LIMIT ?",(who,ep.platform,ep.address,limit)).fetchall()
            return 200,{"incoming":[dict(id=i,nickname=n,body=m,created_at=t) for i,n,m,t in incoming],
                        "outgoing":[dict(job=i,body=m,status=s,created_at=t) for i,m,s,t in outgoing]}
        return 404,{"error":"not found"}

def unique(items):
    result={}
    for k,v in items:
        if k in result:
            raise ValueError("Duplicate key")
        result[k]=v
    return result

def server(api,port=8765):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def log_message(self,*args):
            # Never log headers, body, actor or endpoint addresses.
            pass
        def reply(self,status,data):
            raw=json.dumps(data,ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Connection","close")
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection=True
        def reject(self,status,data):
            discard_rejected_body(self,MAX_BODY)
            return self.reply(status,data)
        def do_POST(self):
            if self.headers.get("Origin") is not None or self.headers.get("Transfer-Encoding") is not None:
                return self.reject(403,{"error":"forbidden"})
            headers=self.headers.get_all("Authorization") or []
            role=api.role(headers[0]) if len(headers)==1 else None
            if role is None:
                return self.reject(401,{"error":"unauthorized"})
            lengths=self.headers.get_all("Content-Length") or []
            if self.headers.get_content_type()!="application/json" or len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,6}",lengths[0]):
                return self.reject(400,{"error":"invalid request"})
            size=int(lengths[0])
            if not 1<=size<=MAX_BODY:
                return self.reply(413,{"error":"invalid size"})
            try:
                raw=self.rfile.read(size)
                if len(raw)!=size:
                    raise ValueError("Incomplete body")
                data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
            except (OSError,ValueError,UnicodeError):
                return self.reply(400,{"error":"invalid request"})
            status,result=api.call(self.path,role,data)
            return self.reply(status,result)
        def do_GET(self):
            return self.reply(405,{"error":"method not allowed"})
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data-dir",default="data")
    p.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
    try:
        path=Path(a.data_dir).resolve()
        path.mkdir(mode=0o700,parents=True,exist_ok=True)
        api=API(Bridge(path/"bridge.db"),os.environ.get("BRIDGE_ADMIN_KEY",""),os.environ.get("BRIDGE_GATEWAY_KEY",""))
        with server(api,a.port) as httpd:
            print("Local bridge API listening.",flush=True)
            httpd.serve_forever()
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("API startup failed; check local configuration.")
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
