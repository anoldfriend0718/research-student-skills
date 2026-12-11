# SSH、网络出口与认证排障

按以下证据定位，不将“认证失败”直接归因为密码/登录过期：

1. SSH：从已授权别名或用户提供的端点核 DNS、TCP、SSH banner、主机指纹与 BatchMode 登录。端点变化时，先与原可信主机指纹核对，保留 StrictHostKeyChecking。
2. 执行面：核 SSH 宿主/桌面容器、实际 home、启动命令、正在运行的调用和锁。保留原任务，不为排查重启所有服务或清锁。
3. 专用出口：核实际执行端的用户服务、监听端口、脱敏配置和预期路由。端口就绪后验证到 Google 的 TLS，分别核对每个执行面的网络出口。
4. OAuth：在既有出口做零生成 quota/models 查询。区分 token refresh 阶段、loadCodeAssist 阶段、ACP 内部错误和模型调用错误。HTTP 401/invalid_grant 才有登录无效证据；429 表示额度/限流。SSLEOF/TLS handshake reset 属传输中断，不足以断言是代理节点还是上游边缘故障。
5. ACP：零生成 acp-models 比对原生与账户目录。账户有 Claude 而旧客户端不显示时，查本地兼容门禁，不反复换账户。查供应商更新再决定独立兼容派生。

旧 Python ACP 的内部日志可能在 `/tmp/agy_acp_server.par.<host>.<user>.log.ERROR.<timestamp>.<pid>`，即便外层 stderr 曾被丢弃也可能存在。只收集此次启动时间和确切 native PID 的日志，不读全局 ERROR 符号链接冒充本次错误，不把别的业务 prompt/账户字段混入。stderr 收集应脱敏并设容量上限，持续排空避免阻塞；没有 journal 权限就明确该层未读。

已有案例中，loadCodeAssist 和 token refresh 都可能出现 TLS EOF。诊断时主动终止进程产生的 SIGTERM/FatalPython 日志不能作为此前认证失败的证据。一次有限恢复成功后仍需另行观察长期稳定性。

修复按层验证：配置/代码 SHA→认证零生成→模型目录→必要时一次已授权真实调用。报告查询时刻、证据来源、实际生成数、是否改凭据和代理、已验证与未验证范围。沿用经授权的网络出口。不关闭 TLS 校验、不切账户绕额度、不做无限重连或自动重放生成。
