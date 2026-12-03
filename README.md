# OneBot Dot Bridge

用 OneBot v11 把 QQ 接入 ChatGPT Dot：`QQ ↔ OneBot v11 ↔ NoneBot2 ↔ MCP Events / 工具 ↔ Dot`。使用现有 Dot，不调用模型 API。只接收配置中主人 QQ 的好友私聊；可另外开启一个测试群，仍只接收主人明确 @ 机器人的纯文字消息。每条入站消息只允许回答一次，私聊默认不引用。主动通知仅发给主人，不提供任意发信、群成员历史或管理操作。

## 本地运行

1. 准备已登录测试 QQ 的 OneBot v11 服务端并启用带访问令牌的 WebSocket。不要用生产号或生产群做首轮测试。
2. `uv sync --frozen`，再用 `umask 077; cp .env.example .env` 创建私有配置文件。生成独立随机 `DOT_BRIDGE_TOKEN`，填写自己的 QQ 号（不是机器人的）、`ONEBOT_WS_URLS` 和 `ONEBOT_ACCESS_TOKEN`。默认不配群。
3. 在项目目录运行 `uv run --frozen python bot.py`。MCP 仅监听 `127.0.0.1:8765/mcp`。`state/` 必须是私有目录，用 SQLite 持久化短时消息和当前订阅。不要上传 `.env` 或 `state/`。

## 连接实际 Dot

1. 按 [Secure MCP Tunnel 官方说明](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)创建**专用私有**隧道，并关联到 Dot 所在工作区。使用具备 Tunnels Read + Use 的运行凭据，通过环境变量或本机安全输入提供；不要把凭据贴到聊天。使用 stdio 模式，把隧道命令设为 `<项目绝对路径>/.venv/bin/python <项目绝对路径>/tunnel_stdio.py`。只将该隧道授权给自己的工作区；隧道的 stdio 转发器会读取 `.env` 并自动给本地服务加 Bearer。
2. 在 ChatGPT → Plugins → Add custom MCP server 选择 Tunnel 并连接。验证能发现 `qq_list_pending`、`qq_read_message`、`qq_reply`、`qq_notify_owner` 四个工具。隧道权限是外层访问控制，本地 Bearer 由转发器附加，无需在 ChatGPT 插件中重复填写。已有插件若没看到新工具，先刷新工具清单，无需重建事件订阅。
3. 用未连接私人邮箱、文件或其他写入应用的测试 Dot 订阅 `qq.message.available`。第一次订阅如因空白名单被拒绝，在本机日志查看 `Rejected Dot callback host`。**独立核实它属于官方 ChatGPT 回调后**，只把该精确主机名放进 `DOT_BRIDGE_CALLBACK_HOSTS` JSON 数组，重启桥后重新订阅。不要放行通配域、私有地址或把回调完整 URL 写入配置。桥会验证回调挑战，只保留一个订阅，且不设到期时间（`refreshBefore: null`）；取消订阅或建立新订阅会移除旧记录。升级时保留原本仍有效的订阅，不恢复已过期的订阅。ChatGPT 若单独撤销任务或回调，需在 ChatGPT 侧重新订阅。
4. 给 Dot 的规则：收到事件后用 `message_id` 调 `qq_read_message`；私聊返回 QQ `sender_id` 和桥确认的 `is_owner`。事件缺少 ID 时用 `qq_list_pending`。调用 `qq_reply` 在同一会话回答，私聊默认不引用；确实回到前文时，可用 `quote_message_id` 指向同一会话中仍保留的那条消息。已配置的测试群仍默认引用当前消息。发送结果不明时先检查 QQ，不要重发。
5. 给测试机器人私聊一条唯一文本，核对 **QQ 入站 → Dot 事件运行 → Dot 调用 `qq_reply` → 原私聊收到回复**。仅看到 MCP 插件已连接或事件回调被接受，不算端到端成功。群功能在私聊通了之后再开。

文字目前最多读取 4000 字符，回复最多 1500 字符；不收附件。消息一小时后不可读或回复，下一条符合条件的消息入队时清除过期行。事件回调失败时消息仍可在有效期内用 `qq_list_pending` 手动处理。QQ 侧发送状态不确定时不自动重发。

### 主动 QQ 提醒

`qq_notify_owner` 接收 `text` 和 `idempotency_key`，无需入站消息或引用。它通过唯一已连接的 OneBot 账号向 `DOT_BRIDGE_OWNER` 发送普通私聊，不接受收件人参数。只让你信任的私人 Dot 任务访问此工具；桥本身不能验证调用是不是来自某个定时任务。

每次投递使用一个稳定的键，例如 `parcel-20261202-1900`；同次投递重试沿用原键和原文，不同投递用不同键。桥在 SQLite 持久保存键、内容指纹和发送状态，不存通知正文。`sent` 表示 OneBot 确认发送；`unknown` 时先到 QQ 核实，不要换键重发。

桥不调度提醒。在 Dot 创建两分钟后的测试任务，明确要求到点调用 `qq_notify_owner`，而不是只在 ChatGPT 发提醒；期间不要发 QQ 消息。以主号实际收到恰好一条私聊为验收标准。

订阅报错时，在桥接进程日志中查找 `Dot subscription` 或 `Rejected Dot callback host`。诊断区分参数格式、签名密钥格式、回调域拒绝、超时和挑战失败，不打印回调 URL 或密钥。隧道 HTTP 200 只表示请求已转发，不代表 JSON-RPC 订阅成功。
MCP 请求的 `params._meta` 是协议元数据，不参与事件参数校验；未知业务字段仍会被拒绝。

私聊延迟可在桥接进程日志中查找 `QQ timing`，按内部 `message_id` 关联入桥、回调开始、回调获 HTTP 2xx、读请求、回请求和 OneBot 确认发送。回调和 OneBot 发送额外记录 `elapsed_ms`。日志不含 QQ 号、正文、回调 URL 或密钥。回调获 2xx 不代表 Dot 已开始运行；回调确认到读请求、读请求到回请求仅能观察为整体，不能分离 OpenAI 内部排队、推理和传输。
