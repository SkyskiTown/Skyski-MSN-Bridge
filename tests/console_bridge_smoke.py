"""Extend the pinned Email real SSO harness with actual Bridge calls.

Only a temporary test script is generated. The original Email and Console
sources and every assertion in their existing test remain unchanged.
"""
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
EP={"platform":"escargot","address":"sso-peer@example.invalid"}

def add_after(source,anchor,extra,unique=True):
    count=source.count(anchor)
    if not count or (unique and count!=1):
        raise RuntimeError("Pinned SSO harness anchor changed")
    return source.replace(anchor,anchor+"\n"+extra,1)

def extended_harness(source):
    source=add_after(source,"PW='console-integration-password-12345'",
        "IM_EP={'platform':'escargot','address':'sso-peer@example.invalid'}")
    source=add_after(source,"                check_workspace(page,2,'agent')",'''                assert mail_status(page,'/api/im/status')=={'status':200,'data':{'enabled':True}}
                assert mail_status(page,'/api/im/contacts')['data']=={'contacts':[]}
                assert mail_status(page,'/api/im/send',dict(IM_EP,body='denied'))['status']==403
                assert mail_status(page,'/api/im/admin/users')['status']==403
                assert mail_status(page,'/api/im/admin/contacts')['status']==403
                assert mail_status(page,'/api/im/admin/grant',dict(IM_EP,user_id=2,allowed=True,expected_revision=0))['status']==403
                assert mail_status(page,'/api/im/send',dict(IM_EP,body='forged',actor='email:1'))['status']==422''',unique=False)
    source=add_after(source,"                op.wait_for_url(E+'/');check_workspace(op,1,'admin')",'''                assert mail_status(op,'/api/im/contacts')['data']=={'contacts':[]}
                assert mail_status(op,'/api/im/send',dict(IM_EP,body='owner denied'))['status']==403
                assert mail_status(op,'/api/im/admin/grant',dict(IM_EP,user_id=2,allowed=True))['status']==422
                # Open the actual Email authorization form before a different
                # owner operation grants and revokes the member in the meantime.
                op.locator('#nav').get_by_role('button',name='即时通信',exact=True).click()
                op.get_by_role('button',name='管理即时通信权限',exact=True).click()
                op.locator('#im-grant-user').select_option('2')
                op.locator('#im-grant-contact').select_option('0')
                stale=mail_status(op,'/api/im/admin/contacts')['data']['revision']
                assert mail_status(op,'/api/im/admin/grant',dict(IM_EP,user_id=2,allowed=True,expected_revision=stale))['status']==200
                fresh=mail_status(op,'/api/im/admin/contacts')['data']['revision']
                assert fresh!=stale
                assert mail_status(op,'/api/im/admin/grant',dict(IM_EP,user_id=2,allowed=False,expected_revision=fresh))['status']==200
                save=op.get_by_role('button',name='保存即时通信权限',exact=True)
                with op.expect_response(lambda r:r.url.endswith('/api/im/admin/grant') and r.request.method=='POST') as rejected:
                    save.click()
                assert rejected.value.status==409
                expect(op.locator('.im-admin [role=status]')).to_contain_text('授权状态已变化')
                expect(save).to_be_disabled()
                assert mail_status(page,'/api/im/contacts')['data']=={'contacts':[]}
                op.get_by_role('button',name='刷新授权页面',exact=True).click()
                op.locator('#im-grant-user').select_option('2')
                op.locator('#im-grant-contact').select_option('0')
                with op.expect_response(lambda r:r.url.endswith('/api/im/admin/grant') and r.request.method=='POST') as accepted:
                    save.click()
                assert accepted.value.status==200
                expect(op.locator('.im-admin [role=status]')).to_contain_text('即时通信授权已保存')
                expect(save).to_be_disabled()
                assert mail_status(page,'/api/im/contacts')['data']=={'contacts':[IM_EP]}
                result=mail_status(page,'/api/im/send',dict(IM_EP,body='member synthetic message'),
                    headers={'X-Skyski-Subject':users['owner01']['subject'],'X-Skyski-Email-Gateway':'forged'})
                assert result['status']==202 and result['data']['status']=='pending'
                assert mail_status(op,'/api/im/history',IM_EP)['status']==403
                revision=mail_status(op,'/api/im/admin/contacts')['data']['revision']
                assert mail_status(op,'/api/im/admin/grant',dict(IM_EP,user_id=1,allowed=True,expected_revision=revision))['status']==200
                assert mail_status(op,'/api/im/send',dict(IM_EP,body='owner synthetic message'))['status']==202
                assert [x['body'] for x in mail_status(page,'/api/im/history',IM_EP)['data']['outgoing']]==['member synthetic message']
                assert [x['body'] for x in mail_status(op,'/api/im/history',IM_EP)['data']['outgoing']]==['owner synthetic message']
                op.locator('#nav').get_by_role('button',name='收件箱',exact=True).click()
                expect(op.locator('#compose')).to_be_visible()''')
    source=add_after(source,"                console_action(op,users['user01']['id'],'disable')",'''                # Try a send from the still-open Email page after Console disables the user.
                # Nginx must block it before the backend sees the request.
                denied=page.evaluate("""async ep=>{const r=await fetch('/api/im/send',{
                    method:'POST',redirect:'manual',headers:{'Content-Type':'application/json','X-Inbox-Request':'1'},
                    body:JSON.stringify({...ep,body:'disabled user must not queue'})});
                    return r.type==='opaqueredirect'||[401,403].includes(r.status)}""",IM_EP)
                assert denied''')
    source=add_after(source,"                login(page,'owner01',owner_codes[1]);page.wait_for_url(E+'/');check_workspace(page,1,'admin')",'''                assert [x['body'] for x in mail_status(page,'/api/im/history',IM_EP)['data']['outgoing']]==['owner synthetic message']
                revision=mail_status(page,'/api/im/admin/contacts')['data']['revision']
                assert mail_status(page,'/api/im/admin/grant',dict(IM_EP,user_id=2,allowed=False,expected_revision=revision))['status']==200''')
    # Keep baseline direct-gateway denial and add an IM route check.
    source=add_after(source,"                assert client.get(direct+'/').status_code==403",'''                assert client.post(direct+'/api/im/send',json=dict(IM_EP,body='direct forged request'),
                    headers={'X-Skyski-Subject':users['owner01']['subject'],'X-Inbox-Request':'1'}).status_code==403''')
    return source

def api_call(port,key,path,body):
    request=urllib.request.Request(f"http://127.0.0.1:{port}"+path,
        data=json.dumps(body).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request,timeout=3) as res:
        return res.status,json.load(res)

def main():
    email=Path(sys.argv[1]).resolve()
    out=Path(sys.argv[2]).resolve()
    original=email/"tests/console_email_live.py"
    generated=original.with_name("_msn_joint_generated.py")
    if generated.exists():
        raise RuntimeError("Generated harness already exists")
    source=original.read_text(encoding="utf-8")
    extended=extended_harness(source)
    compile(extended,str(generated),"exec")
    port=8765
    with tempfile.TemporaryDirectory(prefix="msn-sso-") as tmp:
        root=Path(tmp)
        cfg=root/"config.json"
        cfg.write_text("{}",encoding="utf-8")
        admin,gateway,owner=(secrets.token_urlsafe(48) for _ in range(3))
        env=dict(os.environ,BRIDGE_ADMIN_KEY=admin,BRIDGE_GATEWAY_KEY=gateway,
            BRIDGE_OWNER_PASSWORD=owner,BRIDGE_IM_ENABLED="true",BRIDGE_IM_PORT=str(port),
            BRIDGE_IM_ADMIN_KEY=admin,BRIDGE_IM_GATEWAY_KEY=gateway)
        proc=subprocess.Popen([sys.executable,str(ROOT/"bridge_service.py"),"--config",str(cfg),
            "--management-only"],env=env)
        try:
            for _ in range(40):
                if proc.poll() is not None:
                    raise RuntimeError("Bridge exited")
                try:
                    assert api_call(port,gateway,"/v1/im/contacts",{"actor":"email:2"})==(200,{"contacts":[]})
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Bridge not ready")
            assert api_call(port,admin,"/v1/admin/contact",dict(EP,room="sso",enabled=True))[0]==201
            generated.write_text(extended,encoding="utf-8")
            subprocess.run([sys.executable,str(generated),str(out)],cwd=email,env=env,check=True,timeout=240)
            with sqlite3.connect(root/"data/bridge.db") as conn:
                rows=conn.execute("SELECT actor,body,status FROM outbox ORDER BY id").fetchall()
                assert rows==[("email:2","member synthetic message","cancelled"),
                              ("email:1","owner synthetic message","pending")],rows
                assert conn.execute("SELECT actor FROM grants ORDER BY actor").fetchall()==[("email:1",)]
            print("PASS: real Console SSO through HTTPS, real Email session, Bridge grant, identity isolation and central account denial.")
        finally:
            generated.unlink(missing_ok=True)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("Bridge did not stop gracefully")
            assert proc.returncode==0,proc.returncode
if __name__=="__main__":
    main()
