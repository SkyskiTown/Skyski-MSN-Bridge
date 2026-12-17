# Skyski-MSN-Bridge

当前 develop 进度 (2026-12-17)：实验性 Python Bridge 已有独立平台工作器、SQLite 路由及投递、本机所有者管理界面和 Email 内部 API。运行状态 CI 已通过 (50057603836)。本轮新增整用户撤权，测试待 CI；Email 停用联动、Windows 原生及 Docker 部署、真实服务和生产安全验收仍未完成。以下旧计划仅作历史参考，不代表当前仓库状态。详见 docs/development.md、docs/internal-api.md。无正式版本。

开发分支更新 (2026-12-17): 已开始开发。下方原计划保留作历史参考；最新范围为 Escargot 与 CrossTalk 同时在线、Telegram、Windows 原生与 Linux Docker 共用 Web UI，以及接入 Skyski-Shared-Email 的独立即时通信授权。已编写核心路由及实验性 Telegram 连接，尚未测试、尚不可正式部署。详见 docs/development.md 与 docs/protocol-research.md。


**项目状态：计划开发（Planned / Not started）**

[English](README.en.md) | [纯文本中文](README.txt) | [Plain text English](README.en.txt)

本仓库目前仅用于保存开发计划，尚未开始程序开发，没有可部署版本或正式发布。仓库必须保持私密（Private）。

## 下一步计划

1. 在 Debian 环境验证 Escargot 登录、联系人管理、MSNP 会话建立和双向文字收发。
2. 比较 Node.js msnclient 与 libpurple / purple-msn，确认可维护性、许可证、认证兼容性及现代 TLS 支持，再确定实现方式。
3. 接入 Telegram Bot API，验证指定群组的双向文字转发。
4. 实现单 MSN 机器人、多联系人独立加入/退出、持久化、重连、去重和防循环。
5. 验证与现有 Telegram-Minecraft 互联项目的兼容性。
6. 完成 Docker Compose 部署、自动化测试、真实账号联调及长期稳定性测试后，方可考虑发布。

## 项目目标与范围

仅实现 MSN Messenger / Windows Live Messenger（Escargot）与指定 Telegram 群组之间的双向聊天互联。Telegram 与 Minecraft Spigot 之间由现有独立项目负责，不重新开发 Spigot 插件，也不将 Minecraft 接入作为本项目的必要运行条件。

整个 Bridge 在 Debian 上原生运行，优先采用 Docker Compose。无需 Windows、Wine、Windows XP 虚拟机、WHS v1 或联想 D400。D400 保留原厂 WHS v1，独立负责原有家庭服务器任务。

## 拟定架构

```text
MSN / WLM 联系人
        ↕ Escargot / MSNP
Debian: MSN 模块 ↔ 双向消息处理核心 ↔ Telegram 模块
                                            ↕ Telegram Bot API
Telegram 群组
        ↕ 现有独立 Telegram-Minecraft Bridge（可选）
Minecraft / Spigot
```

逻辑上 MSN 模块、消息处理核心和 Telegram 模块均在 Debian 上运行；MSN 模块通过 Escargot 接入，Telegram 模块通过官方 Bot API 接入。消息处理核心负责两个方向的路由及状态管理。一个专用 Escargot 机器人账号为多个 MSN 联系人提供互联，不自行搭建 MSN 服务器。

## 计划功能

- MSN 用户发送文字消息后，转发至指定 Telegram 群组和其他已加入互联的 MSN 用户，不回发给原发送者。
- Telegram 群组的文字消息转发给已加入互联的 MSN 联系人，保留来源与昵称。
- 支持“开始Skyski互联”、“停止Skyski互联”、“Skyski帮助”、“Skyski状态”和昵称设置；每位联系人独立控制状态。
- 默认不向未授权或未加入的用户转发，限制目标群组，持久化订阅状态及必要的消息标识。
- 自动重连、指数退避、限速、有限队列、超时处理、消息去重及防止机器人互相转发形成循环。
- 记录必要运行日志并限制大小，不记录账号密码、Token 或无必要的聊天正文。
- 支持 UTF-8 中文、英文和表情符号；过长消息按平台限制处理。

## 技术选型（暂定）

| 项目 | 计划 |
| --- | --- |
| 操作系统 | Debian 12 / 13 |
| 部署 | Docker Compose，无图形界面 |
| MSN 接入 | 优先验证 Node.js + msnclient（MSNP9），备选 libpurple / purple-msn；必要时重新实现协议 |
| Telegram 接入 | 官方 Bot API，优先 Long Polling |
| 数据存储 | SQLite，使用持久化卷 |
| 配置 | JSON 示例 + 环境变量或独立密钥文件 |
| 自动启动 | Docker restart 策略 |
| 网络 | 不需要公网入站端口；服务器须能访问 Escargot 与 Telegram API |

候选依赖仅用于研究，不代表已验证可用。使用前核实许可证，保留必要的版权声明。不得通过禁用 TLS 证书校验解决认证问题。

## 与现有 Telegram-Minecraft Bridge 的关系

两个项目可以尝试通过同一 Telegram 群组互联。机器人消息是否能被对方接收，取决于 Telegram 当前的 Bot-to-Bot 功能、双方配置、权限和现有插件的消息过滤逻辑。必须查阅官方文档并进行双向实测，不能假设两个机器人一定能互相收到消息。

如果现有 Bridge 过滤机器人消息，应优先使用其配置或已有接口解决；若不能兼容，则单独评估对接方式，不擅自重写现有插件。无论 Minecraft 端是否可用，MSN-Telegram 基本互联均应独立工作。

## 验收与发布

- 真实 Escargot 账号登录、联系人状态、多并发会话及中英文收发通过。
- Telegram 指定群组双向收发、独立加入/退出、重启恢复、断网重连、去重、限速及防循环通过。
- Docker 构建、启动、停止、重启和持久化测试通过；记录实际 CPU、内存和磁盘占用。
- Minecraft 双向串联作为额外兼容性验收，失败时应明确记录限制。
- 编写中英文 README（Markdown 与 TXT）及部署文档；开发提交使用 develop，main 仅保留已明确批准的稳定内容或当前初始计划。
- 不提交实际凭据、私聊记录或敏感配置。未经实际测试不得标记为正式可用版本。

## 参考资料（待验证）

- https://escargot.chat/
- https://github.com/tutmonde/msnclient
- https://github.com/Zombie-Ryushu/purple-msn
- https://core.telegram.org/bots/api
- https://core.telegram.org/bots/features#bot-to-bot-communication

## 当前完成情况

- 已确定开发范围及纯 Debian 部署方向。
- 尚未完成技术验证、程序编写、自动化测试或真实服务联调。
- 历史代码尚未恢复；本计划不等同于已完成的历史版本。

## 已指定的 Minecraft 互联项目: vanutp/tgbridge

用户已确认采用 vanutp/tgbridge (MIT)。官网: https://tgbridge.vanutp.dev/ ; 源代码: https://github.com/vanutp/tgbridge 。

- 保持 Skyski-MSN-Bridge 仅负责 MSN 与 Telegram 群组互联，不重复开发 Minecraft 插件。
- 优先为两个 Bridge 分配独立 Telegram Bot Token，并配置同一群组及同一话题 (如启用话题)。禁止两个独立轮询程序共用同一 Token。
- 依据 Telegram 的 Bot-to-Bot 功能验证两个机器人之间的双向消息接收，检查 TGBridge 的权限、消息过滤、前缀及话题配置。尚未实际验证。
- 若直接互联失败，优先研究 TGBridge 已有开发者 API (https://tgbridge.vanutp.dev/en/api)，评估最小化可选适配层，未经用户确认不修改现有 TGBridge 实例。
- 验收: MSN 到 Minecraft、Minecraft 到 MSN、普通 Telegram 用户到双方，均无重复或无限循环。基本 MSN-Telegram 功能应独立于 TGBridge 工作。
- TGBridge 官方列出的平台包括 Paper、Purpur、Folia、Fabric、Forge、NeoForge; 不假定原版 Spigot 已获得官方支持，实际服务端及版本待核对。

参考: https://tgbridge.vanutp.dev/en/quickstart ; https://tgbridge.vanutp.dev/en/reference ; https://tgbridge.vanutp.dev/en/api ; https://modrinth.com/plugin/tgbridge

部署开发进度 (2026-12-17)：新增统一后台入口、Linux Docker Compose 和 Windows 前台启动脚本，待 CI 验证。Windows 原生后台生命周期及真实服务验收仍待完成。详见 docs/deployment.md。

原生后台进度：Docker 测试 50069190377 已通过。新增 Start-Background.cmd、Stop.cmd、Status.cmd 和可选登录自启脚本 Install-Autostart.ps1，生命周期测试待 CI。登录任务不是 Windows SCM 服务。详见 docs/deployment.md。

跨容器开发进度：原生后台 CI 50079497395 已通过。新增 Linux Shared-Email 可选同网络命名空间部署，实际 Email 传输模块测试待 CI。侧车模式下独立所有者网页的宿主机浏览器访问仍待完善。详见 docs/deployment.md。

计划任务进度：跨容器 CI 50082421522 已通过。新增 Windows 登录任务直接运行后台及实际注册、启动、停止、卸载测试，待 CI。详见 docs/deployment.md。

侧车所有者网页：Windows 计划任务 CI 50086468581 已通过。新增宿主机本地所有者网页转发，待 CI。详见 docs/deployment.md。

完整应用联调：所有者网页 CI 50096511551 已通过。新增实际 Email 容器与 Bridge 联合验收及离线撤权恢复测试，待 CI。详见 docs/deployment.md。

三方 SSO 进度：50100964940 八项测试全部通过。新增 Console + Email + Bridge 真实 HTTPS 浏览器联调，待 CI。Console 停用账户自动永久撤权仍待完成。详见 docs/deployment.md。

安全加固进度：三方 SSO CI 50121614659 已通过。新增已领取任务撤权标记、发送前检查及重试取消，待 CI。已在传输中的消息不保证撤回。详见 docs/internal-api.md。
