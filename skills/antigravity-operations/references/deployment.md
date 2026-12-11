# 部署、升级及私有配置

先核实际消费端。控制端、SSH 宿主与桌面容器可能各用独立的 home、登录和技能目录。更新前检查在途调用及现有锁，记录原运行时 SHA、入口、登录目录和脱敏代理配置 SHA，并保留可原位回退的原件。

## 官方包优先

- 从[官方安装说明](https://antigravity.google/docs/install)、[ACP 文档](https://antigravity.google/docs/cli/acp)和[更新记录](https://antigravity.google/docs/changelog)核当次安装方式。使用实际平台的官方 manifest/下载地址，包经既有专用出口下载。若已有合法工具能检查官方内容，优先使用它。
- 将 manifest、版本、平台、下载 URL、校验算法及期望 digest 保存为无秘密安装回执。对下载内容验证发布方提供的完整 digest；拒绝截断包。解包到新版本目录，核实际 ELF/可执行文件 SHA；不要将压缩包 SHA 当可执行文件 SHA。先列归档成员并拒绝绝对路径和越界成员。
- 查看该版本 `--help`/`acp --help`，确认 profile 与 app-data 参数语义。已有旧版 ACP token 文件不保证新版 CLI 能复用。后台或检查模式禁用自动浏览器，出现 authentication_required 则记录未登录；需要新授权时交用户完成官方流程。
- 先验证 help、版本、原生认证与目录，再决定切换入口。升级不等于授权切换生产任务；不改变在途任务所绑定的版本。仅在业务已授权且必要时做一个最小真实调用，记录次数和 ACK，不能为安装验收重复消耗额度。

## 旧运行时与客户端兼容

账户目录含某模型而旧版 ACP 原生目录未显示时，先检查官方版本的兼容性和本地客户端识别条件。必须保留真实客户端身份和服务端权限与额度检查。兼容派生独立命名，分别记录原件、派生 SHA 和模块差异。

该 `.par` 是 ELF+ZIP，ZIP 末尾与 ELF `.par_data` 大小和相对偏移有关，普通 `zipfile.append` 会破坏加载。**不要把源代码一行改动直接当成可用二进制。** 维护旧派生时必须版本/SHA 门禁、独立副本、精确模块 diff、其他模块 CRC 比对、相关 pyc 缓存处理、ZIP 完整性和原生零生成目录验收。优先采用已验证派生或验证官方新版，不对未知版本套用固定 ELF 偏移。

## 私有运行配置

各执行面独立配置 `~/.config/antigravity-operations/runtime.json`（Linux mode 600）。下例为字段占位符。脚本要求 `schema=antigravity-ops-v1`。

直接消费端必要字段：

```json
{
  "schema": "antigravity-ops-v1",
  "transport": "local",
  "proxy": "http://127.0.0.1:VERIFIED_PORT",
  "endpoint": "https://VERIFIED_GOOGLE_ENDPOINT",
  "user_agent": "VERIFIED_NATIVE_USER_AGENT",
  "credential_file": "ABSOLUTE_EXISTING_CREDENTIAL_FILE",
  "profile": "ABSOLUTE_EXISTING_PROFILE",
  "harness": "ABSOLUTE_EXISTING_HARNESS",
  "shared_lock": "ABSOLUTE_EXISTING_WORKER_LOCK",
  "requests_root": "ABSOLUTE_PRIVATE_REQUESTS_DIRECTORY",
  "runtimes": {
    "original": {
      "command": ["ABSOLUTE_VERIFIED_EXECUTABLE", "--uid="],
      "binary": "ABSOLUTE_VERIFIED_EXECUTABLE",
      "sha256": "VERIFIED_EXECUTABLE_SHA256",
      "client_name": "antigravity-connectivity-audit"
    }
  }
}
```

Claude 运行时同样登记在 `runtimes.claude`，用真实客户端名和已验证派生/官方可执行文件，不静默回落为 original。配置只存路径、指纹和路由，不存 OAuth 值。`status` 不读取凭据内容。

宿主可用 `transport=container` 并配置 `container`、`remote_python`、`remote_script`、`remote_config`。Windows 可用 `transport=ssh-container`，再配置已授权的 `ssh_alias`。这两种路由只代理 status/quota/models/acp-models；生成必须到真正消费端，先传送并核输入，避免把本机文件名当远端文件。脚本构造 argv/SSH 引号，不接受任意 shell 片段。

部署技能与安装供应商二进制分开。逐执行面核对文件和 SHA；使用 SELinux 的容器还需恢复目标上下文并在容器内读回。不得同步登录态、订阅配置、二进制、虚拟环境或活动会话数据库。
