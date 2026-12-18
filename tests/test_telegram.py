import tempfile
import unittest
from pathlib import Path
from bridge_core import Bridge, Endpoint
from delivery import Delivery
from telegram_adapter import Telegram, BotError

class TelegramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bridge = Bridge(Path(tmp.name)/"db")
        self.delivery = Delivery(self.bridge)
        self.t = Endpoint("telegram","-1001:5")
        self.m = Endpoint("escargot","test@example.invalid")
        for p in (self.t,self.m):
            self.bridge.register(p,"room",True)
        self.calls = []
        self.updates = []
        self.error = None
        def request(method,params,timeout):
            self.calls.append((method,params))
            if method == "getMe": return {"id":1}
            if method == "getUpdates": return self.updates
            if self.error: raise self.error
            return {"message_id":7}
        self.bot = Telegram(self.bridge,self.delivery,"123:fake",request)

    def test_poll_dedup_and_topic_isolation(self):
        self.updates = [{"update_id":7,"message":{"from":{"id":2,"first_name":"User"},"chat":{"id":-1001,"type":"supergroup"},"message_thread_id":5,"text":"hello"}}]
        self.bot.poll()
        self.bot.poll()
        self.assertEqual(self.delivery.offset("telegram"),8)
        self.assertEqual(len(self.bridge.pending()),1)
        self.assertEqual(self.bridge.pending()[0][1],"escargot")

    def test_send_and_recover(self):
        self.bridge.receive(self.m,"1","M","hi")
        self.assertTrue(self.bot.deliver_one())
        self.assertEqual(self.calls[-1][1]["message_thread_id"],5)
        self.assertEqual(self.bridge.pending(),[])
        job = self.bridge.receive(self.m,"2","M","hi")[0]
        self.delivery.claim("telegram")
        self.delivery.recover("telegram")
        self.assertIsNone(self.delivery.claim("telegram"))
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"unknown")

    def test_revocation_during_rate_limit_prevents_retry(self):
        actor="email:1"
        self.bridge.grant(actor,self.t,True)
        job=self.bridge.send_as(actor,self.t,"old message")
        def request(method,params,timeout):
            self.assertEqual(method,"sendMessage")
            self.bridge.revoke_actor(actor)
            self.bridge.grant(actor,self.t,True)
            raise BotError(429,5)
        self.bot._request=request
        with self.assertRaises(BotError):
            self.bot.deliver_one()
        self.assertFalse(self.bot.deliver_one())
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"cancelled")
        self.bridge.send_as(actor,self.t,"new message")
        self.assertEqual(len(self.bridge.pending()),1)

    def test_invalid_success_never_marked_sent_or_retried(self):
        for result in (None,{},{"message_id":True},{"message_id":0},{"message_id":"7"}):
            self.bridge.grant("email:1",self.t,True)
            job=self.bridge.send_as("email:1",self.t,"test")
            self.bot._request=lambda *args:result
            self.assertTrue(self.bot.deliver_one())
            self.assertFalse(self.bot.deliver_one())
            with self.bridge.transaction() as c:
                self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"unknown")

    def test_invalid_identity_is_not_authenticated(self):
        for result in (None,{},{"id":True},{"id":0},{"id":"1"}):
            self.bot._request=lambda *args:result
            with self.assertRaises(BotError):
                self.bot.identify()
            self.assertIsNone(self.bot.bot_id)

    def test_rate_limit_and_ambiguous_failure(self):
        job = self.bridge.receive(self.m,"1","M","hi")[0]
        self.error = BotError(429,5)
        with self.assertRaises(BotError):
            self.bot.deliver_one()
        self.assertEqual(len(self.bridge.pending()),1)
        self.error = BotError()
        self.bot.deliver_one()
        with self.bridge.transaction() as c:
            self.assertEqual(c.execute("SELECT status FROM outbox WHERE id=?",(job,)).fetchone()[0],"unknown")

if __name__ == "__main__":
    unittest.main()
