import http.client
import sys
import threading
import unittest
from owner_tunnel import docker_command,server

class TunnelTests(unittest.TestCase):
    def test_destination_is_fixed_and_id_is_strict(self):
        cid="a"*64
        self.assertEqual(docker_command(cid),["docker","exec","-i",cid,"python","/app/owner_tunnel.py","--stdio"])
        for value in ("--privileged","abc","a"*64+" ","a"*63):
            with self.assertRaises(ValueError):
                docker_command(value)

    def test_local_byte_forwarding_preserves_http_headers(self):
        code=("import sys; r=sys.stdin.buffer; raw=b''\n"
              "while not raw.endswith(b'\\r\\n\\r\\n'): raw+=r.read(1)\n"
              "sys.stdout.buffer.write(b'HTTP/1.1 200 OK\\r\\nContent-Length: '+str(len(raw)).encode()+b'\\r\\nConnection: close\\r\\n\\r\\n'+raw);sys.stdout.buffer.flush()")
        with server([sys.executable,"-u","-c",code],0) as tunnel:
            thread=threading.Thread(target=tunnel.serve_forever)
            thread.start()
            try:
                self.assertEqual(tunnel.server_address[0],"127.0.0.1")
                c=http.client.HTTPConnection("127.0.0.1",tunnel.server_address[1],timeout=5)
                try:
                    c.request("GET","/",headers={"Host":"127.0.0.1:8766","Cookie":"test=local"})
                    response=c.getresponse()
                    self.assertEqual(response.status,200)
                    data=response.read()
                    self.assertIn(b"Host: 127.0.0.1:8766",data)
                    self.assertIn(b"Cookie: test=local",data)
                finally:
                    c.close()
            finally:
                tunnel.shutdown()
                thread.join()
