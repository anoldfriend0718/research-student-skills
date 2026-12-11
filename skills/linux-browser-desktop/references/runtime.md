# 运行与健康接口

## 安装

先核 Node、现有 Playwright 模块、Chrome CDP 实际端点、Python 与 X11。`http://127.0.0.1:9222/json/version` 并非所有 Chrome 通道都提供；端口正常但此地址404时，使用本机已观察到的 WebSocket 端点或官方 channel 参数，不猜浏览器 ID，不重启用户浏览器。

准备不含秘密的配置：`node`、`playwright_entry`、`cdp_endpoint`、`health_port`、`interval_seconds`、`sites`、`uncovered`。CDP与健康端口仅限本机；默认周期不少于600秒。新站按站点登记文档填写。普通 Allow 默认关闭。

```bash
python3 scripts/manage_guard.py init --runtime-root /ABS/new/runtime --config /ABS/observed-config.json
python3 scripts/manage_guard.py start --runtime-root /ABS/new/runtime
python3 scripts/read_health.py --runtime-root /ABS/new/runtime
```

只有用户要求常驻，才在 `start` 时明确加 `--enable-autostart`。安装目录必须全新，不能覆盖正在运行的另一实例。监督程序只重启自己的子进程，保留用户浏览器和业务任务；连续失败进入退避。

升级前保存当前源码/配置SHA，冻结当前写入者，独立测试；只更新本实例已拥有的文件。必须加载代码变化时只处理已核身份的本守护子进程，不能用重启浏览器或业务掩盖错误。配置变化通过下次周期或 `SIGUSR1` 热读。

## 只读状态

- `GET http://127.0.0.1:<health_port>/health`
- `GET http://127.0.0.1:<health_port>/schema`
- 本机文件：`state/status.json`、`state/supervisor.json`、`state/normal-allow.json`。

读取 `execution.user/uid/hostname/pid` 和 `changes.*_sha256`，区分：

| 状态 | 意义 |
|---|---|
| `browser.port_reachable=true`、`connected=false` | 仅端口可达；连接/普通Allow尚未通过 |
| `authenticated_readonly` | 本次正常访问后，观察到登记的真实登录UI标志 |
| `reauthentication_required` | 发现过期或登录表单；不等于凭据可用 |
| `human_verification_required` | 看到人工验证，停止自动提交 |
| `unknown` / `stale_unknown` | 未验证或状态陈旧，不可当作已登录 |

`manual_verification` 为 `required / may_be_required / not_observed / unknown`，与登录状态分开。`institution_access` 和 `fulltext_download` 也分开；守护不为证明订阅而反复下载全文。

正常登录恢复仅对已登记主机上唯一按钮、已填凭据或已有SSO执行一次，并实际读回。重试预算在 `state/recovery-budget.json`；不能为反复尝试删预算。网站绝对会话寿命和 PDF 签名期限由服务器控制。

健康JSON不包含cookie、token、密码、原始网页正文或下载签名。停止或健康超过时限时，登录事实降为未知。原负责人可据此沿原任务ID继续或要求必要认证；不能把健康成功当作报销、全文取得或EndNote导入成功。

## 真实过期与自动重登验收

守护在原后台周期发现过期提示或登录页后，仅对登记的真实认证主机及其受信任iframe执行正常SSO或唯一已填凭据登录按钮。没有已填凭据或需人工验证则停止。30分钟重试预算在唯一控件确认后、点击前持久保存；点击结果未知也不能重复提交。

提交后最多等待约30秒SSO跳转，不能在旧表单仍可见时立即判失败。看到登录成功标志后，再次访问原站点稳定入口确认可读。证据仅保留必要字段到 `state/recovery-evidence.json`（最近50条），并由 `/health.recovery_evidence` 返回；不随下一轮正常巡检丢失，重启后从文件恢复。健康接口继续只读。

| acceptance | 可以声明的事实 |
|---|---|
| `real_expiry_recovery_verified` | 明确看见真实过期提示、已自动恢复，且再次只读访问原入口成功 |
| `login_recovery_verified_expiry_unproven` | 已自动登录并二次访问成功，但无法证实起点是真实过期 |
| `not_verified` | 未尝试、仍受验证阻塞、提交未知或二次访问未通过 |

没有恢复事件时只能说等待自然过期，不得把“当前已登录”写成恢复实测通过。不要删除cookie、调用认证绕过接口或改服务器会话寿命制造成功；不得为测试注销用户的共用SSO。用户另行明确同意控制退出时，先检查财务/科研等共享站点与未保存表单，给出具体影响范围，再安排单次正常UI测试；控制退出仍与服务器自然过期分开标注。拼图、扫码、OTP/MFA由用户正常完成。

## 登录方式菜单与真实验证

统一认证页的未选中“短信验证码、邮件验证码、扫码”等登录方式标签不能单凭文字触发人工验证；观察选中的登录方式、可见验证输入框及实际验证提示。真实验证码、OTP/MFA与扫码挑战继续停止自动提交。观察和点击共用唯一登录按钮名称匹配（含“立即登录”），只返回凭据是否已填，不能输出其内容。

密码框出现不等于浏览器自动填充已完成；首次判断缺失凭据前，在既有只读等待上限内等待自动填充。仅检查已填布尔值，不读取密码库或复制凭据。真实验证码及错误密码仍立即停止。

用户名框按 DOM 的有效 `input.type` 识别；省略 `type` 的输入框按 HTML 默认值 `text` 处理，不能只匹配显式 `input[type=text]`。

## 后台登录提交闭环

后台认证页的坐标点击可能没有完成实际登录。对已经核验主机、唯一控件和已填凭据的正常登录按钮，使用该元素原生click激活一次；不读取或传输密码，不改表单字段，不直接调用认证API。监听受信任认证路径的POST、导航及响应状态，区别“控件被激活”“观察到登录请求”“认证UI恢复并二次访问成功”。冷却期保留；不能把未观察到提交自动写成用户必须手工认证。错误凭据和可见验证仍停止自动提交。

2026-11-17在用户主动请求恢复后，财务和知网分别观察到正常登录POST→302，并通过再次访问原入口；这是已验证的重登，不包含明确自然过期提示的起点，因此不宣称自然过期验收。一次用户主动协作动作与后台重试分别记录，不删除自动预算，也不以反复点击测试。

### 恢复报告的判定顺序

| 已观察证据 | 应报告的结论 |
|---|---|
| 控件激活，但未观察到认证请求，仍在登录页 | 提交动作未奏效，检查控件/页面/事件；不能直接要求人工认证 |
| 认证请求已发出或收到302，但仍在登录页 | 已提交但未恢复；核查实际提示，不把302当成功 |
| 成功UI出现，但原入口二次访问未通过 | 恢复尚未验收，不能宣布完成 |
| 成功UI及二次访问通过，没有明确过期起点 | 重登恢复已验证；自然过期事件仍未证实 |
| 自动冷却尚未结束 | 本轮未提交且受预算限制；冷却不代表验证码或用户未授权 |
| 明确可见验证码、错误凭据或用户暂停 | 写明具体阻塞并停止相应自动动作，不把其他入口一并判为不可用 |

真实恢复回执应保留必要请求布尔值、响应状态、UI与二次访问结果；不得存请求体、认证头、密码或带票据的URL。已有授权不反复询问，但也不从一次正常登录授权推导报销、支付或批量下载授权。技能与逻辑测试通过不代替真实网站的恢复证据。
