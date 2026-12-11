# 模型和额度查询

## 零生成优先

```text
python scripts/antigravity_ops.py status
python scripts/antigravity_ops.py quota
python scripts/antigravity_ops.py models
python scripts/antigravity_ops.py acp-models --runtime original
python scripts/antigravity_ops.py acp-models --runtime claude
```

`status` 仅核配置的运行时文件、SHA 和登录文件是否存在，不证明认证或出口健康。`quota/models` 读取同一运行面的已有 credential 文件，在内存 refresh 后调用账户接口，不修改登录文件、不启动生成、不竞争生成锁。`acp-models` 在共享锁下 initialize→authenticate→session/new，随后退出，生成数为零；它可能遇到真实运行时忙，不能清锁或终止业务进程。

当前已验证的原生配额接口为 `POST /v1internal:retrieveUserQuotaSummary`，模型接口为 `POST /v1internal:fetchAvailableModels`，请求体使用已有登录中的 `project_id`。OAuth token URI 只接受 Google 官方认证域。访问 endpoint 须由本账户已验证的 onboarding/原生实现确定，不能随意降级。

两个 Google 服务入口可能返回不同的额度分组与重置时间。曾观察到 `daily-cloudcode-pa.googleapis.com` 的账户配置在切换到 `cloudcode-pa.googleapis.com` 后返回不完整分组。按本账户原生 onboarding 确认当前端点，排障时避免用另一入口当通用备用。

额度接口原始分组字段是 `groups`，本脚本整理输出为 `quotaGroups`；缺少原始分组时报告错误，不能静默返回空余额。脚本仅输出允许字段，不输出 project ID、账户信息或 token。每次报告查询时间、分组、周/5小时剩余百分比、服务端重置时间及北京时间。未返回的窗口写“未返回”，不补推。额度共享关系以当次组说明为准。未使用窗口的重置时间可能浮动，100% 不代表刚刚完成重置。

## 模型可用性的三层证据

1. 账户目录：是否拥有该模型、支持哪些 thinking levels。
2. 原生目录：当前客户端能否选择该 base ID；后端缓存列表可能落后。
3. 调用回执：原生选择 ACK、思考档 ACK、收到的完整回文及 stopReason。

历史试跑只证明相应模型与思考档在观测时点成功。当前任务须以当前目录和实际回执为证据。

客户端 `usage_update.used/size` 表示会话上下文窗口；原生 prompt usage 的输入/输出/思考 token 也不能换算为订阅百分比或费用。额度组可用不证明调用权限，目录可见也不证明尚有足够额度。
