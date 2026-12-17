import io
import unittest
from email.message import Message
from unittest.mock import Mock
from http_rejection import discard_rejected_body

class DiscardTests(unittest.TestCase):
    def handler(self,headers,body):
        message=Message()
        for key,value in headers:
            message[key]=value
        return Mock(headers=message,rfile=io.BufferedReader(io.BytesIO(body)),
                    connection=Mock(gettimeout=Mock(return_value=10)))

    def test_discard_only_declared_bytes(self):
        h=self.handler([("Content-Length","3")],b"abcnext")
        discard_rejected_body(h,10)
        self.assertEqual(h.rfile.read(),b"next")
        h.connection.settimeout.assert_called_with(10)

    def test_ambiguous_or_oversized_never_drained(self):
        for headers in ([],[("Content-Length","999")],[("Content-Length","3"),("Content-Length","3")],
                        [("Content-Length","3"),("Transfer-Encoding","chunked")],
                        [("Content-Length","3"),("Expect","100-continue")],
                        [("Content-Length","-1")]):
            h=self.handler(headers,b"abc")
            discard_rejected_body(h,10)
            self.assertEqual(h.rfile.read(),b"abc")
            h.connection.settimeout.assert_not_called()
