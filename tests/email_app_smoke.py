"""Full deployed Email app + actual Bridge API, no live external providers."""
import http.cookiejar
import json
import subprocess
import time
import urllib.error
import urllib.request

BASE="http://localhost:8080"
PW="integration-only-password-12345"
EP={"platform":"escargot","address":"peer@example.invalid"}
BRIDGE="msn-full-app-smoke"

def client():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def call(opener,path,body=None,status=200):
    req=urllib.request.Request(BASE+path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type":"application/json","X-Inbox-Request":"1","Origin":BASE})
    try:
        with opener.open(req,timeout=30) as res:
            assert res.status==status,(path,res.status,status)
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        assert exc.code==status,(path,exc.code,status)
        return None

def grant_snapshot(opener):
    return call(opener,"/api/im/admin/contacts")["revision"]

def grant(opener,uid,allowed=True,revision=None,status=200):
    if revision is None:
        revision=grant_snapshot(opener)
    return call(opener,"/api/im/admin/grant",dict(EP,user_id=uid,allowed=allowed,expected_revision=revision),status)

def docker(*args):
    return subprocess.check_output(["docker",*args],text=True).strip()

def bridge_state():
    # Inspect only synthetic CI state through an explicit container command.
    return json.loads(docker("exec",BRIDGE,"python","-c",
        "import sqlite3,json; c=sqlite3.connect('/state/data/bridge.db'); "
        "print(json.dumps({'jobs':c.execute('SELECT id,actor,status FROM outbox ORDER BY id').fetchall(),"
        "'grants':c.execute('SELECT actor FROM grants ORDER BY actor').fetchall()}))"))

def seed_contact():
    docker("exec",BRIDGE,"python","-c",
        "import os,json,urllib.request; req=urllib.request.Request('http://127.0.0.1:8765/v1/admin/contact',"
        "data=json.dumps({'platform':'escargot','address':'peer@example.invalid','room':'ci','enabled':True}).encode(),"
        "headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['BRIDGE_ADMIN_KEY']}); "
        "assert urllib.request.urlopen(req,timeout=5).status==201")

def wait_bridge(opener):
    for _ in range(45):
        try:
            with opener.open(BASE+"/api/im/admin/contacts",timeout=5) as res:
                if res.status==200:
                    return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Email could not reach Bridge")

def main():
    admin,alice,bob,guest=(client() for _ in range(4))
    for _ in range(90):
        try:
            with guest.open(BASE,timeout=2) as r:
                if r.status==200:
                    break
        except OSError:
            time.sleep(1)
    else:
        raise RuntimeError("Email did not start")
    call(guest,"/api/im/contacts",status=401)
    call(admin,"/api/login",{"name":"admin","password":PW})
    for name in ("alice","bob"):
        call(admin,"/api/users",{"name":name,"password":PW,"role":"agent"})
    for user,name in ((alice,"alice"),(bob,"bob")):
        call(user,"/api/login",{"name":name,"password":PW})
    aid=call(alice,"/api/me")["id"]
    bid=call(bob,"/api/me")["id"]
    actor="email:"+str(aid)
    wait_bridge(admin)
    seed_contact()
    assert call(alice,"/api/im/status")=={"enabled":True}
    assert call(alice,"/api/im/contacts")=={"contacts":[]}
    call(alice,"/api/im/send",dict(EP,body="denied"),403)
    call(alice,"/api/im/admin/users",status=403)
    call(alice,"/api/im/admin/contacts",status=403)
    grant(alice,aid,revision=0,status=403)
    call(admin,"/api/im/admin/grant",dict(EP,user_id=aid,allowed=True),422)
    grant(admin,aid)
    grant(admin,bid)
    stale=grant_snapshot(admin)
    assert call(alice,"/api/im/contacts")["contacts"]==[EP]
    call(alice,"/api/im/send",dict(EP,body="forged",actor="email:"+str(bid)),422)
    first=call(alice,"/api/im/send",dict(EP,body="alice queued"),202)
    other=call(bob,"/api/im/send",dict(EP,body="bob queued"),202)
    assert call(alice,"/api/im/history",EP)["outgoing"][0]["body"]=="alice queued"
    assert [x["body"] for x in call(bob,"/api/im/history",EP)["outgoing"]]==["bob queued"]
    state=bridge_state()
    assert [first["job"],actor,"pending"] in state["jobs"]
    assert [other["job"],"email:"+str(bid),"pending"] in state["jobs"]
    # Stop the real Bridge to exercise durable revocation across a real outage.
    docker("stop","-t","30",BRIDGE)
    path="/api/admin/users/"+str(aid)+"/state"
    call(admin,path,{"active":False,"current_password":PW})
    call(alice,"/api/im/contacts",status=401)
    call(admin,path,{"active":True,"current_password":PW})
    call(alice,"/api/login",{"name":"alice","password":PW})
    call(alice,"/api/im/contacts",status=409)
    grant(admin,aid,revision=stale,status=409)
    assert next(u for u in call(admin,"/api/im/admin/users")["users"] if u["id"]==aid)["im_revocation_pending"]==1
    docker("start",BRIDGE)
    wait_bridge(admin)
    for _ in range(55):
        user=next(u for u in call(admin,"/api/im/admin/users")["users"] if u["id"]==aid)
        if not user["im_revocation_pending"]:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Durable revocation was not reconciled")
    assert call(alice,"/api/im/contacts")=={"contacts":[]}
    call(alice,"/api/im/history",EP,403)
    call(alice,"/api/im/send",dict(EP,body="denied again"),403)
    assert call(bob,"/api/im/contacts")["contacts"]==[EP]
    state=bridge_state()
    assert [first["job"],actor,"cancelled"] in state["jobs"]
    assert [other["job"],"email:"+str(bid),"pending"] in state["jobs"]
    assert [actor] not in state["grants"]
    grant(admin,aid,revision=stale,status=409)
    assert call(alice,"/api/im/contacts")=={"contacts":[]}
    grant(admin,aid)
    assert call(alice,"/api/im/history",EP)["outgoing"][0]["status"]=="cancelled"
    assert call(alice,"/api/me")["role"]=="agent"
    assert call(admin,"/api/me")["role"]=="admin"
    print("PASS: real Email login, role isolation, real send queue/history, outage revocation, reauthorization and sender attribution.")

if __name__=="__main__":
    main()
