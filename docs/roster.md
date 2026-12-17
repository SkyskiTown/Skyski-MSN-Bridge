# MSNP roster and presence / 联系人与在线状态

Offline MSNP8/9 full SYN snapshot, LSG/LST group and contact parsing, list masks, CHG, ILN/NLN/FLN presence, PNG/QNG, and configurable legacy CHL/QRY response. Fixed decoder handling of payload-free server QRY acknowledgement. The roster is deliberately separate from local bridge authorization; remote contacts never automatically obtain sending or subscription privileges. Changes invalidate the snapshot and require a fresh login/sync; dynamic editing and actual resync worker are pending. Unknown presence entries are ignored; profile and phone information is not retained. Product identity is explicit configuration, not a password, and MD5 is used only for legacy protocol challenge compatibility. MSNP9 presence extension parsing remains conservative; live service variations are unverified.

References:
- https://www.hypothetic.org/docs/msn/notification/get_details.php
- https://www.hypothetic.org/docs/msn/notification/presence.php
- https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/Challenges
- https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/Example_Session

Previous CI: 50022205555, commit b9ce6c0, success. Seven new tests pending. Next: provider config isolation, worker lifecycle and switchboard invitation routing, real service authentication compatibility, protected Web UI, Email integration and deployment. No live service or old Windows testing yet.
