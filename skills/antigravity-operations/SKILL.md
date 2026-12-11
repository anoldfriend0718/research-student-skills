---
name: antigravity-operations
description: 部署、升级和使用 Google Antigravity ACP，以零生成接口查询模型与订阅额度，排查运行时、代理、OAuth 登录和原生模型选择故障。
metadata:
  version: "1.1.1"
---

# Antigravity 部署、查询与调用

优先复用当前订阅、已验证的原生 ACP、私有运行配置和授权设备通道。先读对应运行面的 `~/.config/antigravity-operations/runtime.json`；Windows 默认在用户 home 下同一路径。`ANTIGRAVITY_OPS_CONFIG` 或 `--config` 可指定其他配置。公共技能不保存凭据、设备地址或业务任务路径。

## 按请求执行

通用安装、登录与验收按[安装、接入与验证](references/provider-basics.md)。具体部署、查询、调用与排障按下面分流办理。

| 用户请求 | 入口与验收 |
|---|---|
| “部署、更新 Antigravity” | 读[部署与升级](references/deployment.md)，核官方包、平台、校验和、登录格式及回滚；不能把安装成功称为登录成功 |
| “有哪些模型、Neon/Claude 能用吗、还有多少额度” | 读[查询](references/query.md)，运行 `scripts/antigravity_ops.py status / models / quota`；需要确认原生可见性再用 `acp-models` |
| “用 Neon/Claude 处理此任务” | 读[调用](references/usage.md)，先核当前模型与额度，再选文字调用或现有图像顾问适配器 |
| “认证故障、SSH/代理是否异常” | 读[排障](references/troubleshooting.md)，按 SSH→执行面→网络出口→OAuth→ACP 分层取证 |

如有本地私有工作站环境技能或 `~/.config/antigravity-operations/`，执行前先读取适用说明和配置；仅查看当前任务需要的非秘密字段。

查询优先走脚本的零生成接口；不为查余额发测试 prompt。`models` 是账户目录，`acp-models` 是当前客户端目录，只有有原生 ACK 和成功回文的实际调用才证明该档位已调用成功。供应商返回的 `usage.used/size` 是上下文占用，不能当订阅余额。

## 不可丢失的运行约束

- 复用实际运行面已有登录。OAuth refresh/access token 只在内存使用；不打印、不打包、不跨设备复制，不改成 API-key 或 Vertex 计费通道。
- 保留原厂运行时；本地兼容派生必须单独命名、绑定原始 SHA 和补丁范围。新版本优先验证官方兼容性，不能伪造 IDE 身份或改服务端资格/额度检查。
- 模型和思考档须分别取得原生选择 ACK；不得把模型自述当身份证明，也不得静默回退。
- 生成发送前持久化独占 marker；已发送、结果未知、缺回执或任务已存在时只查原任务。不得通过换目录、request-id 或重置计数重放。认证恢复只可发生在有证据的零生成阶段。

`scripts/antigravity_ops.py` 使用 Python 3.6+ 标准库，提供账户查询、零生成原生目录和独占的纯文字 ACP 调用。无需安装包。脚本不自动下载、重新登录、修改代理或重试生成。使用说明和私有配置字段见上述 references。

图片和复杂任务用已验证并获授权的适配器，核对实际传入的输入及模型回执。部署技能时仅同步文档和代码。
