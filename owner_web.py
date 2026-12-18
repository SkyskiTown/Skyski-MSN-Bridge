"""Local owner-only management UI. Not intended for Internet exposure."""
import argparse
import hmac
import os
import secrets
import threading
import time
from html import escape
from http.cookies import SimpleCookie,CookieError
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from bridge_api import API,key
from bridge_core import Bridge
from runtime_status import RuntimeStatus
from http_rejection import discard_rejected_body

COOKIE="skyski_owner"
TTL=1800
STYLE="""*{box-sizing:border-box}html{color-scheme:light dark}body{font:16px system-ui,sans-serif;margin:0;background:#f4f6fa;color:#182334}main{max-width:1050px;margin:auto;padding:24px}header{display:flex;justify-content:space-between;align-items:center;gap:12px}h1{font-size:26px}h2{font-size:19px}section{background:white;border:1px solid #d8dee8;border-radius:12px;padding:18px;margin:16px 0}label{display:block;margin:12px 0}input,select,button{font:inherit;padding:9px;border:1px solid #abb7c8;border-radius:6px;max-width:100%}input:not([type=checkbox]),select{width:100%}button{background:#2458a6;color:white;border:0;cursor:pointer}button.danger{background:#aa3939}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:9px;border-bottom:1px solid #d8dee8;overflow-wrap:anywhere}.table{overflow:auto}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}.grid section{margin:0}.muted{color:#536177;font-size:14px}@media(prefers-color-scheme:dark){body{background:#131923;color:#e4eaf3}section{background:#202a38;border-color:#425168}.muted{color:#b5c0d0}td,th{border-color:#425168}}"""

def esc(value):
    return escape(str(value),quote=True)

def page(title,body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>'+esc(title)+'</title><style>'+STYLE+'</style>'
            '<main>'+body+'</main></html>')

def hidden(name,value):
    return '<input type="hidden" name="'+esc(name)+'" value="'+esc(value)+'">'

def login_page(error=""):
    return page("所有者登录",'<h1>Skyski MSN Bridge</h1><section><h2>所有者登录</h2>'
        '<p class="muted">仅限本机访问 · Local owner access</p><p>'+esc(error)+'</p>'
        '<form method="post" action="/login"><label>管理口令<input type="password" name="password" '
        'required maxlength="256" autocomplete="current-password"></label><button>登录</button></form></section>')

class Sessions:
    def __init__(self,password):
        self.password=key(password)
        self.items={}
        self.attempts=[]
        self.lock=threading.Lock()

    def login(self,password):
        now=time.monotonic()
        with self.lock:
            self.attempts=[t for t in self.attempts if now-t<60]
            if len(self.attempts)>=5:
                return None
            self.attempts.append(now)
            if not hmac.compare_digest(password.encode("utf-8"),self.password):
                return None
            self.attempts.clear()
            self.items={k:v for k,v in self.items.items() if v[1]>now}
            if len(self.items)>=32:
                self.items.pop(next(iter(self.items)))
            sid=secrets.token_urlsafe(32)
            self.items[sid]=(secrets.token_urlsafe(32),now+TTL)
            return sid

    def get(self,sid):
        with self.lock:
            v=self.items.get(sid)
            if v is not None and v[1]>time.monotonic():
                return v[0]
            self.items.pop(sid,None)
            return None

    def logout(self,sid):
        with self.lock:
            self.items.pop(sid,None)

def dashboard(bridge,csrf,message=""):
    with bridge.transaction() as c:
        contacts=c.execute("SELECT platform,address,room,enabled FROM contacts ORDER BY platform,address LIMIT 1000").fetchall()
        grants=c.execute("SELECT actor,platform,address FROM grants ORDER BY actor,platform,address LIMIT 1000").fetchall()
        revision=bridge.revision(c)
        states=c.execute("SELECT status,count(*) FROM outbox GROUP BY status ORDER BY status").fetchall()
    observations=RuntimeStatus(bridge).snapshot()
    labels={"connecting":"正在连接", "authenticated":"已认证（未验证投递）", "retrying":"正在重连", "cleanup_failed":"连接清理异常", "stopped":"已停止", "stale":"状态过期", "unknown":"尚无记录"}
    token=hidden("csrf",csrf)
    grant_token=token+hidden("expected_revision",revision)
    platforms='<label>平台<select name="platform"><option>escargot</option><option>crosstalk</option><option>telegram</option></select></label>'
    addr='<label>联系人地址<input name="address" required maxlength="256"></label>'
    body='<header><h1>Skyski MSN Bridge</h1><form method="post" action="/logout">'+token+'<button>退出登录</button></form></header>'
    body+='<p class="muted">所有者管理 · 本机开发版 · 消息队列并非实时连接状态</p><p role="status">'+esc(message)+'</p>'
    body+='<section><h2>平台运行状态</h2><p class="muted">仅显示后台最近报告与监督进程心跳，不代表服务器在线或消息已送达。刷新页面更新状态。</p><table><thead><tr><th>平台</th><th>状态</th></tr></thead><tbody>'
    for platform,state in observations.items():
        body+='<tr><td>'+esc(platform)+'</td><td>'+esc(labels[state])+'</td></tr>'
    body+='</tbody></table></section>'
    body+='<section><h2>消息队列</h2><p>'+(' · '.join(esc(s)+': '+esc(n) for s,n in states) or '暂无消息')+'</p></section>'
    body+='<div class="grid"><section><h2>注册联系人</h2><form method="post" action="/contact">'+token+platforms+addr
    body+='<label>互联房间<input name="room" maxlength="128" required></label><label><input type="checkbox" name="enabled" value="1"> 启用（已取得联系人同意）</label><button>注册</button></form></section>'
    body+='<section><h2>用户即时通信权限</h2><form method="post" action="/grant">'+grant_token
    body+='<label>用户标识（例如 email:1）<input name="actor" maxlength="128" required></label>'+platforms+addr
    body+='<label>操作<select name="allowed"><option value="1">授权</option><option value="0">撤权</option></select></label><button>保存权限</button></form></section></div>'
    body+='<section><h2>联系人</h2><div class="table"><table><thead><tr><th>平台</th><th>地址</th><th>房间</th><th>状态</th></tr></thead><tbody>'
    for p,a,r,e in contacts:
        body+='<tr><td>'+esc(p)+'</td><td>'+esc(a)+'</td><td>'+esc(r)+'</td><td>'+('启用' if e else '未启用')+'</td></tr>'
    body+='</tbody></table></div></section><section><h2>已授权用户</h2><div class="table"><table><thead><tr><th>用户</th><th>平台</th><th>联系人</th><th>操作</th></tr></thead><tbody>'
    for u,p,a in grants:
        body+='<tr><td>'+esc(u)+'</td><td>'+esc(p)+'</td><td>'+esc(a)+'</td><td><form method="post" action="/grant">'+grant_token+hidden("actor",u)+hidden("platform",p)+hidden("address",a)+hidden("allowed","0")+'<button class="danger">撤权</button></form></td></tr>'
    body+='</tbody></table></div></section><p class="muted">每张表最多显示 1000 条。普通用户不能访问此管理界面。</p>'
    return page("MSN 管理",body)

def server(bridge,password,port=8766):
    sessions=Sessions(password)
    # Internal role calls only. These random values are not exposed or shared.
    api=API(bridge,secrets.token_urlsafe(32),secrets.token_urlsafe(32))
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def log_message(self,*args):
            pass
        def valid_host(self):
            return self.headers.get_all("Host")==["127.0.0.1:"+str(self.server.server_port)]
        def valid_origin(self):
            return self.headers.get_all("Origin")==["http://127.0.0.1:"+str(self.server.server_port)]
        def sid(self):
            try:
                cookie=SimpleCookie()
                cookie.load(self.headers.get("Cookie",""))
                return cookie[COOKIE].value if COOKIE in cookie else ""
            except CookieError:
                return ""
        def reply(self,status,body="",cookie=None,location=None):
            raw=body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            if cookie is not None:
                self.send_header("Set-Cookie",COOKIE+"="+cookie+"; Path=/; HttpOnly; SameSite=Strict; Max-Age="+str(TTL if cookie else 0))
            if location:
                self.send_header("Location",location)
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Connection","close")
            self.end_headers()
            self.wfile.write(raw)
            self.close_connection=True
        def do_GET(self):
            if not self.valid_host():
                return self.reply(403)
            if self.path!="/":
                return self.reply(404)
            csrf=sessions.get(self.sid())
            return self.reply(200,dashboard(bridge,csrf) if csrf else login_page())
        def do_POST(self):
            if not self.valid_host() or not self.valid_origin() or self.headers.get("Transfer-Encoding") is not None:
                discard_rejected_body(self,16384)
                return self.reply(403)
            lengths=self.headers.get_all("Content-Length") or []
            if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>5 or self.headers.get_content_type()!="application/x-www-form-urlencoded":
                discard_rejected_body(self,16384)
                return self.reply(400)
            try:
                n=int(lengths[0])
                if not 1<=n<=16384:
                    raise ValueError()
                raw=self.rfile.read(n)
                if len(raw)!=n:
                    raise ValueError()
                form=parse_qs(raw.decode("utf-8"),keep_blank_values=True,strict_parsing=True,max_num_fields=8,errors="strict")
                if any(len(v)!=1 for v in form.values()):
                    raise ValueError()
                b={k:v[0] for k,v in form.items()}
            except (ValueError,OSError):
                return self.reply(400)
            if self.path=="/login":
                if set(b)!={"password"} or len(b["password"])>256:
                    return self.reply(400)
                sid=sessions.login(b["password"])
                if not sid:
                    return self.reply(401,login_page("登录失败或尝试过多，请稍后再试。"))
                sessions.logout(self.sid())
                return self.reply(303,cookie=sid,location="/")
            sid=self.sid()
            csrf=sessions.get(sid)
            if not csrf or not hmac.compare_digest(b.pop("csrf","").encode("utf-8"),csrf.encode("ascii")):
                return self.reply(403)
            if self.path=="/logout":
                sessions.logout(sid)
                return self.reply(303,cookie="",location="/")
            if self.path=="/contact":
                if b.get("enabled","0") not in ("0","1"):
                    return self.reply(400)
                b["enabled"]=b.get("enabled","0")=="1"
                status,_=api.call("/v1/admin/contact","admin",b)
            elif self.path=="/grant":
                revision=b.get("expected_revision","")
                if (b.get("allowed") not in ("0","1") or not revision.isascii()
                        or not revision.isdigit() or len(revision)>19):
                    return self.reply(400,dashboard(bridge,csrf,"授权页面已失效，请核对当前状态后重新操作。"))
                b["allowed"]=b["allowed"]=="1"
                b["expected_revision"]=int(revision)
                status,result=api.call("/v1/admin/grant-version","admin",{"actor":b.get("actor")})
                if status==200:
                    b["expected_version"]=result["version"]
                    status,_=api.call("/v1/admin/grant","admin",b)
            else:
                return self.reply(404)
            if status in (200,201):
                return self.reply(303,location="/")
            message="授权状态已变化或存在冲突，请核对当前状态后重新操作。" if status==409 else "操作失败，请检查输入和联系人是否已注册。"
            return self.reply(status,dashboard(bridge,csrf,message))
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data-dir",default="data")
    p.add_argument("--port",type=int,default=8766)
    a=p.parse_args()
    try:
        password=os.environ.get("BRIDGE_OWNER_PASSWORD","")
        key(password)
        if password in (os.environ.get("BRIDGE_ADMIN_KEY"),os.environ.get("BRIDGE_GATEWAY_KEY")):
            raise ValueError("Separate owner password required")
        path=Path(a.data_dir).resolve()
        path.mkdir(mode=0o700,parents=True,exist_ok=True)
        with server(Bridge(path/"bridge.db"),password,a.port) as httpd:
            print("Owner UI: http://127.0.0.1:"+str(httpd.server_port),flush=True)
            httpd.serve_forever()
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("Owner UI startup failed; check private configuration.")
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
