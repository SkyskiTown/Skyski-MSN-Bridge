"""Telegram Bot API adapter. No secrets in logs or exception messages."""
import json
import re
import urllib.request
import urllib.error
from bridge_core import Endpoint

class BotError(Exception):
    def __init__(self, code=0, retry_after=0):
        self.code = code
        self.retry_after = retry_after
        super().__init__("Telegram API failure: " + str(code))

class Telegram:
    def __init__(self, bridge, delivery, token, request=None):
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("Invalid Telegram token format")
        self.bridge, self.delivery = bridge, delivery
        self._token = token
        self._request = request or self._http
        self.bot_id = None

    def _http(self, method, params, timeout):
        url = "https://api.telegram.org/bot" + self._token + "/" + method
        req = urllib.request.Request(url, json.dumps(params).encode(), {"Content-Type":"application/json"})
        # Do not forward tokens to redirect targets.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(NoRedirect())
        try:
            with opener.open(req, timeout=timeout) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
        except urllib.error.HTTPError as e:
            try:
                raw = e.read(65536)
                data = json.loads(raw)
                delay = int(data.get("parameters", {}).get("retry_after", 0))
            except Exception:
                delay = 0
            raise BotError(e.code, delay) from None
        except (OSError, ValueError):
            raise BotError() from None
        try:
            data = json.loads(raw)
            if len(raw)>4*1024*1024 or not isinstance(data,dict) or data.get("ok") is not True:
                raise BotError()
            return data["result"]
        except (ValueError, KeyError, TypeError):
            raise BotError() from None

    def identify(self):
        result=self._request("getMe", {}, 15)
        if not isinstance(result,dict) or type(result.get("id")) is not int or result["id"]<=0:
            raise BotError()
        self.bot_id=result["id"]

    def poll(self):
        if self.bot_id is None:
            self.identify()
        updates = self._request("getUpdates", {"offset":self.delivery.offset("telegram"), "timeout":25, "allowed_updates":["message"]}, 35)
        for update in sorted(updates, key=lambda x:x["update_id"]):
            uid = update["update_id"]
            message = update.get("message") or {}
            sender = message.get("from") or {}
            chat = message.get("chat") or {}
            body = message.get("text")
            # Default deny bot-originated updates and anonymous senders.
            # TGBridge bot-to-bot forwarding requires a separate verified integration.
            if sender.get("id") and not sender.get("is_bot") and sender["id"] != self.bot_id and not message.get("sender_chat") and chat.get("type") in ("group","supergroup","private") and isinstance(body,str) and body.strip() and len(body)<=4000 and chat.get("id") is not None:
                name = sender.get("username") or sender.get("first_name") or str(sender["id"])
                address = str(chat["id"])
                if message.get("message_thread_id") is not None:
                    address += ":" + str(message["message_thread_id"])
                self.bridge.receive(Endpoint("telegram", address),str(uid),name,body)
            # Advance only after successful processing; core dedupe handles restart.
            self.delivery.advance("telegram",uid+1)
        return len(updates)

    def deliver_one(self):
        job = self.delivery.claim("telegram")
        if not job:
            return False
        ident,address,body = job
        try:
            if not re.fullmatch(r"-?[0-9]+(?::[0-9]+)?",address) or len(body.encode("utf-16-le"))//2 > 4096:
                self.delivery.finish(ident,"failed","invalid destination or text length")
                return True
            chat,_,topic = address.partition(":")
            params = {"chat_id":int(chat),"text":body}
            if topic:
                params["message_thread_id"] = int(topic)
            if not self.delivery.before_dispatch(ident):
                return True
            result=self._request("sendMessage",params,20)
            # An invalid success body does not prove rejection or acceptance.
            # Do not report a confirmed send, and do not automatically retry.
            if not isinstance(result,dict) or type(result.get("message_id")) is not int or result["message_id"]<=0:
                raise BotError()
        except BotError as e:
            if e.code == 429:
                self.delivery.finish(ident,"pending","rate limited")
                raise
            # Transport interruption or server error may occur after acceptance.
            self.delivery.finish(ident,"failed" if e.code in (400,401,403,404) else "unknown","Telegram error " + str(e.code))
        else:
            self.delivery.finish(ident,"sent")
        return True
