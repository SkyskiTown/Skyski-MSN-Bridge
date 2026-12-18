# 开发阶段 1 / Development stage 1

状态：已开始开发，尚不可部署。main 保留原始计划，develop 为开发分支。

## 已确定的范围
- Escargot 和 CrossTalk 同时连接，各自独立机器人账号、认证和重连；Telegram Bot API 为第三个接入。
- 同一核心支持 Windows 原生后台服务和 Debian/Linux Docker Compose，两个版本使用相同 Web UI，不开发原生桌面 GUI。
- Skyski-Shared-Email 通过内部 API 提供即时消息收发。沿用现有 Console SSO 和 Email 用户认证，IM 权限独立于邮箱角色；默认拒绝，唯一所有者逐人授予或撤销，支持按平台/联系人细分。普通用户不接触机器人凭据。
- 不修改现有 Minecraft tgbridge，不提交凭据，不绕过 TLS 验证，不触发付费 CI 作为默认测试方式。

## 本阶段实现
SQLite 持久化消息路由核心、联系人注册及加入退出、房间隔离、稳定事件 ID 去重、独立发送授权、撤销时取消待发送消息、发送人审计和待发送队列。仅受信代码可调用 register/grant/receive；没有公开 HTTP 接口。没有传输消费者，队列中的消息不会发送。去重依赖适配器提供稳定 ID，echo 检测依赖适配器；不声称已解决跨机器人循环。数据库含消息正文，必须在受限数据目录，保留策略及加密存储尚待实现。

本地测试：python -m unittest discover -s tests -v

## 下一步
1. 核实两个 MSN 服务的登录协议、客户端库、许可证及 TLS；真实账号验证。
2. 实现独立传输工作器、可靠事件 ID、限速、退避、租约及明确的发送失败/未知状态；不盲目重发。
3. 实现受保护的 Web UI 与内部 API、独立权限及 Email 项目 UI/API 集成；撤权和停用联动、读取权限、审计、CSRF、请求认证和凭据加密。Email 本身现有角色和权限不应被更改。
4. Windows 本地安装/启动和 Linux Docker Compose，真实环境测试，再发布。

## 2026-12-17 — Current checkpoint / 当前进度
- Runtime dashboard commit e29b44d: offline CI 50057603836 passed. Provider status is a supervisor observation, not proof of real service health.
- Whole-actor grant revocation and pending job cancellation added in one transaction, admin-only, with audit and idempotency tests. New CI pending.
- Next: durable Email deactivation linkage, including outage recovery and authorization race tests; then Windows/Docker lifecycle and cross-service deployment. Live provider authentication, TGBridge and security acceptance remain outstanding.

## Deployment checkpoint (2026-12-17)
MSN whole-user revocation CI 50059249544 passed. Shared-Email local account deactivation integration b2fc6a2 passed all three workflows (50059906007, 50059905890, 50059905906). Added unified service and Linux Compose smoke deployment, Windows foreground launcher, lifecycle regression and standard Ubuntu Docker smoke CI. New CI pending. Next: native Windows background installation/start/stop/status, cross-container integration, security hardening and live verification.

## Docker permissions regression
Run 50061277173: four Linux/Windows unit jobs passed, Docker setup failed at chmod after chown. Corrected setup and added exact owner/mode checks. Build, API/UI and exit-code assertions retained. Full CI pending; no Docker deployment success claimed yet.

## Docker context regression
Run 50062035555: all four unit jobs passed; Docker context transfer failed on the protected data directory, after the ownership/mode assertions passed. Move state outside build context and explicitly exclude runtime material. Add non-root, mount-mode and image-content assertions. New CI pending; Windows background lifecycle remains next after Docker passes.

## Native background checkpoint
Docker build, private mounts, API/UI and clean shutdown passed in run 50069190377, plus all four unit jobs. Native background start/status/stop and optional current-user logon task added. New detached process lifecycle tests pending CI. Next: actual Windows scheduled-task test, secure cross-container integration, live verification and security acceptance.

## Cross-container checkpoint
Native detached lifecycle and Docker regression passed all five jobs in 50079497395. Added optional Linux Email network-namespace sidecar override without weakening loopback binding or changing Console/Email configuration. New CI uses the actual pinned Email transport module and tests authorization, queue/history, revocation and non-loopback isolation. CI pending. Next: Windows scheduled task verification, full application cross-container test and owner UI access/security hardening.

## Windows scheduled task checkpoint
Sidecar transport run 50082421522 passed all six jobs. Added direct scheduled runtime, private strict JSON credential loading, and a real Windows Task Scheduler lifecycle CI job. New CI pending. Next: host owner UI access in sidecar mode, full Email application integration, TGBridge and actual provider verification.

## Owner sidecar access checkpoint
Run 50086468581 passed all seven jobs including actual Windows Task Scheduler registration/start/stop/removal. Added opt-in local Docker-exec owner UI tunnel (fixed port 8766, no API forwarding, existing authentication unchanged), unit tests and host-side sidecar integration checks. New CI pending. Next: full Shared-Email application cross-container test and security/retention hardening, optional TGBridge compatibility and live provider acceptance.

## Full Email application checkpoint
Owner tunnel run 50096511551 passed all seven jobs. Added full deployed Email + Bridge sidecar integration test using pinned Email b2fc6a2 with real sessions and real API, including actual Bridge outage/restart and queued revocation. New CI pending. Next: security hardening, TGBridge compatibility and real provider acceptance. Full Console+Email+Bridge joint SSO acceptance remains outstanding.

## Windows rejected HTTP regression
Run 50100062560: full deployed Email application acceptance passed, as did six other jobs; only Windows Python 3.13 API HTTP rejection test errored (WinError 10053). Added bounded rejected-body discard for API and owner Web, with strict framing and no parsing, plus repeated HTTP rejection and helper tests. Full eight-job CI pending. Next after passing: security hardening and three-party SSO/TGBridge acceptance.

## Three-application SSO checkpoint (2026-12-18)
Run 50100964940 passed all eight jobs, including Windows rejected HTTP response regression and full deployed Email sidecar outage test. Added a ninth standard Ubuntu CI job that uses the pinned public Shared-Email b2fc6a2 existing verified Console snapshot and original HTTPS/Nginx/Chromium acceptance harness, extends it only in a generated test copy, and starts the actual Bridge service with disabled external providers. Tests cover default deny, owner-only grants, forged sender and proxy headers, queued history isolation, Console disabled-account send rejection, account switching and explicit revocation. Existing assertions retained; no Console changes or new Console files copied to this repository. New CI pending. This does not yet propagate Console account disabling into permanent Bridge grant cancellation; explicit revoke is tested and central request denial is separate. Next: close grant/requeue races, retention/security hardening and optional TGBridge compatibility, followed by live provider acceptance.

## Claimed job race checkpoint
All nine jobs in 50121614659 passed, including real Console/Email/Bridge HTTPS SSO. Added durable claimed-job revocation markers, pre-dispatch checks and retry cancellation, with regression tests for switchboard setup, Telegram rate limit, re-grant, opt-out and crash recovery. New CI pending. Next: delayed grant protection and security/data retention review, optional TGBridge compatibility and real provider testing. Console automatic upstream revocation remains outstanding.

## Grant version migration
Previous nine-job run 50132141679 passed. Phase 1 adds persistent actor versions and optional atomic compare-and-set grants with regression coverage. Next migrate Email and owner UI callers, then require version checks and run joint acceptance. Legacy callers remain unprotected in this phase. CI pending.

## Full audit restart — first remediation batch (2026-12-18)
Baseline bb4eabf: all nine jobs in 50193416426 completed successfully. Prior 50132141679 logs explicitly show 82 Windows tests executed, the Console/Email/Bridge HTTPS SSO harness passing, and actual Email/Bridge deployment/outage checks passing. These are not live provider tests. Reviewed transport, delivery/revocation, local API, owner UI, runtime config and lifecycle, deployment and pinned integration harnesses. Findings: per-read socket timeout allowed unbounded trickled frames; Telegram accepted malformed success/identity responses. Added total frame deadline and strict Telegram response validation (ambiguous send remains unknown, no retry), plus three regression tests. New CI pending. Open: unversioned legacy grants, migrate owner Web and Email callers, upstream Console durable revocation, external provider authentication and message delivery, replay/relay loop limits, retention, TGBridge, full code audit of Email modules. No production account or old Windows compatibility claim. Do not declare comprehensive acceptance until every outstanding area has actual evidence.

## Full audit — conditional grant enforcement
MSN 50194126042 passed nine jobs. Email c385cbf passed all three workflows (50195954938, 50195954951, 50195954944), including Windows 3.12 extracted package seven-test run (27.74 seconds). Previous login timeout not conclusively diagnosed; retain diagnostics and deadline. Require expected_version on HTTP grants, migrate owner Web, add deterministic interleaving regression and real sidecar stale/missing-version checks. Pin current Email revision in all three integration jobs. Existing assertions retained; new CI pending. Further audit: stale browser intent before version acquisition, upstream disabled-account revocation, provider transport and loops, retention, TGBridge, deployment and full Email review. No real provider acceptance yet.

## Full audit — stale owner Web forms
Run 50197068804 for 09d252b succeeded in all nine jobs, including all three updated Email integrations. The standalone owner Web previously acquired the actor version at POST, allowing a page opened before revocation to submit an otherwise-current grant. Added a persistent global revision, captured in the dashboard transaction and checked in the same SQLite transaction as grant mutation. Old or missing form revisions fail closed; manual review is required, including after unrelated grant changes. Added regression coverage for an empty revocation before submission, stale revoke after a re-grant, missing/malformed revision, unrelated actor change, persistence and rollback. Existing race regression retained. Local Python 3.12 Linux suite: 90 tests passed; remote Windows/Docker/joint CI pending. Shared-Email browser grant intent still acquired too late and remains a separate coordinated change; no live provider acceptance or main/release merge.

## Joint SSO test infrastructure repair
Run 50200733826 for 8e04902: eight of nine jobs succeeded (including all Windows/Linux unit, Docker and Email sidecar/full-app jobs). The only failure, job 154821133741, occurred before browser assertions: Uvicorn could not bind the Email server's loopback port (Errno 98, address already in use). The pinned Email harness selected three ports by individually binding then closing sockets before any server startup, leaving a reuse/race window. Email 9fb5cf31bddc54ae8ad1af9bc7f8f0d81ccb0c4d introduces concurrently held socket reservations and hands the original application sockets to Uvicorn, retains a distinct Nginx reservation until config validation/startup, and adds a real socket/server regression. Local Python 3.12 regression repeated successfully ten times, and the generated joint script compiles with all 25 baseline and 45 extended assertions retained. Nginx must still bind its own socket, so a transient external port race is possible and remains a test failure, not an automatic pass. Pin the repaired Email commit in all three integration jobs. No production code or permissions changed in this repair; remote joint HTTPS/browser test pending.

## Full audit — Shared-Email stale authorization page
Bridge 50201558731 passed all nine jobs; Email 50201471654, 50201471707 and 50201471671 passed all six jobs. The previous port startup failure did not repeat. Added admin-only snapshot API and require Email browser's earlier global revision in addition to the actor counter; a stale page cannot authorize or revoke after subsequent grant changes, including after durable deactivation/reconciliation. Invalid/missing revision fails closed and the UI requires explicit refresh after any attempted mutation. Email 6af11f3a0c95415a090932d94690091c765f94a4 contains the coordinated frontend/backend changes and regression tests. Updated all three joint jobs and extended real HTTPS browser test with stale form submission (409), refreshed form (200), and no access until fresh authorization; outage smoke retains a stale snapshot through reconciliation. All original baseline Console/Email assertions preserved. Local Bridge Python 3.12: 91 unit tests passed. A focused local check with actual Email IM routes and local Bridge HTTP/SQLite plus synthetic session context passed stale grant/revoke, fresh grant/revoke, and admin isolation. Full Email pytest/browser and Docker/Windows/three-app CI pending; no real provider test. Deploy both compatible versions together (Bridge first); no production/main/release change. Upstream Console durable revocation remains next.
