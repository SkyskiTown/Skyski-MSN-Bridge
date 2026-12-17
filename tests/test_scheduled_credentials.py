import tempfile
from pathlib import Path
import unittest
from native_background import credentials_environment

class CredentialsTests(unittest.TestCase):
    def test_file_strict_and_replaces_inherited_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"credentials.local.json"
            p.write_text('{"BRIDGE_ADMIN_KEY":"new"}',encoding="utf-8")
            env=credentials_environment({"BRIDGE_ADMIN_KEY":"old","TELEGRAM_BOT_TOKEN":"stale","PATH":"keep"},p)
            self.assertEqual(env,{"BRIDGE_ADMIN_KEY":"new","PATH":"keep"})
            for raw in ('{"PATH":"bad"}','{"BRIDGE_ADMIN_KEY":"a","BRIDGE_ADMIN_KEY":"b"}',
                        '{"BRIDGE_ADMIN_KEY":123}','{"BRIDGE_ADMIN_KEY":"\\u0000"}'):
                p.write_text(raw,encoding="utf-8")
                with self.assertRaises(ValueError):
                    credentials_environment({},p)
    def test_environment_only(self):
        self.assertEqual(credentials_environment({"BRIDGE_ADMIN_KEY":"value"},None),{"BRIDGE_ADMIN_KEY":"value"})
