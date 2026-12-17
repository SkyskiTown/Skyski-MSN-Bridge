# MSN switchboard / 会话状态机

Experimental offline MSNP8/9 one-to-one sessions: USR, ANS, IRO, CAL, JOI, MSG, ACK, NAK and BYE. Uses explicit acknowledgment mode A; unexpected participant or sender closes session, uncertain delivery is not blindly retried. Callers must close socket on protocol errors and invoke disconnected to resolve pending messages. No live sockets, notification server authentication or group sessions yet. Real service compatibility remains unverified.

References: https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/SBAuthentication ; https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/SB_Messages .

Previous CI run 50019075590: four Windows/Ubuntu Python 3.11/3.13 jobs succeeded. Six new offline tests pending CI. No actual account login tested.

Next: service-specific notification authentication, trusted redirects, socket integration, protected Web UI and email integration.
