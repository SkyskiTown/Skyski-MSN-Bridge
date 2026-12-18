"""Run in a separate Email test container sharing loopback with the Bridge."""
import http.client
import socket
import time
from fastapi import HTTPException
import instant_messaging as im

def expect(status, path, body, *, owner=False):
    try:
        im.call(path,body,owner=owner)
    except HTTPException as exc:
        assert exc.status_code==status, exc.status_code
    else:
        raise AssertionError("Request unexpectedly accepted")

def main():
    actor={"actor":"email:1"}
    ep={"platform":"escargot","address":"peer@example.invalid"}
    for _ in range(30):
        try:
            assert im.call("/v1/im/contacts",actor)=={"contacts":[]}
            break
        except HTTPException as exc:
            if exc.status_code!=503:
                raise
            time.sleep(1)
    else:
        raise RuntimeError("Bridge not ready")
    expect(403,"/v1/admin/contact",dict(ep,room="test",enabled=True))
    expect(403,"/v1/im/contacts",actor,owner=True)
    expect(403,"/v1/im/send",dict(ep,**actor,body="denied"))
    assert im.call("/v1/admin/contact",dict(ep,room="test",enabled=True),owner=True)=={"created":True}
    expect(403,"/v1/admin/grant-snapshot",{})
    snapshot=im.call("/v1/admin/grant-snapshot",{},owner=True)
    assert snapshot=={"contacts":[dict(ep,room="test",enabled=True)],"revision":0}
    version=im.call("/v1/admin/grant-version",actor,owner=True)["version"]
    expect(400,"/v1/admin/grant",dict(ep,**actor,allowed=True),owner=True)
    assert im.call("/v1/admin/grant",dict(ep,**actor,allowed=True,expected_version=version),owner=True)=={"updated":True}
    assert im.call("/v1/im/contacts",actor)=={"contacts":[ep]}
    queued=im.call("/v1/im/send",dict(ep,**actor,body="queued test"))
    assert queued["status"]=="pending"
    history=im.call("/v1/im/history",dict(ep,**actor))
    assert history["outgoing"][0]["job"]==queued["job"]
    assert im.call("/v1/admin/revoke-actor",actor,owner=True)=={"revoked":1,"cancelled":1}
    expect(409,"/v1/admin/grant",dict(ep,**actor,allowed=True,expected_version=version),owner=True)
    current=im.call("/v1/admin/grant-version",actor,owner=True)["version"]
    expect(409,"/v1/admin/grant",dict(ep,**actor,allowed=True,expected_version=current,expected_revision=snapshot["revision"]),owner=True)
    expect(403,"/v1/im/send",dict(ep,**actor,body="denied again"))
    expect(403,"/v1/im/history",dict(ep,**actor))
    assert im.call("/v1/admin/revoke-actor",actor,owner=True)=={"revoked":0,"cancelled":0}
    c=http.client.HTTPConnection("127.0.0.1",8766,timeout=5)
    try:
        c.request("GET","/")
        response=c.getresponse()
        assert response.status==200
        assert "所有者登录" in response.read().decode()
    finally:
        c.close()
    # Both services must still reject access through the container's non-loopback IP.
    address=socket.gethostbyname(socket.gethostname())
    assert not address.startswith("127.")
    for port in (8765,8766):
        try:
            connection=socket.create_connection((address,port),timeout=2)
        except OSError:
            continue
        connection.close()
        raise AssertionError("Non-loopback listener exposed")
    print("Real Email transport: authorization, queue, history, revocation and loopback boundary passed.")

if __name__=="__main__":
    main()
