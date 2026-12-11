---
name: t3-code-environment-setup
description: 在 Windows 或 Linux 安装与配置 T3 Code，区分本地客户端、执行端和执行端联动。用于桌面或 CLI 安装、后台服务、Provider 登录、远程配对、连接方式选择及验证实际任务跑在哪台机器。
---

# T3 Code 本地与远程配置

先问清楚谁操作、谁执行。客户端负责显示和控制，执行端拥有项目目录、模型 Provider、工具及任务进程。客户端和执行端可以是同一台机器，也可以各自配置。许多连接问题是选错环境、Provider 装在另一端或重复启动了后端。

- 安装本机桌面版、配置执行端和 Provider、服务自启或升级，读[安装与执行端](references/install-and-host.md)。
- 配对、选择 T3 Connect／私有网络／桌面托管 SSH、区分 Linked environments 或验收远端任务，读[连接与验收](references/remote-and-validation.md)。
- 需要先建立 Tailnet、修复 Serve/本机转发或配置 RustDesk 时，按已安装的 $tailscale-remote-access 处理网络。只部署 Linux Codex CLI 或处理跨供应商代理编排时，按对应技能处理。

先读现有端口、服务与版本，再更改相应组件。当前版本与官方文档的命令或菜单有差异时，以已安装版本帮助和真实界面为准。复用现有账号、配对和工作区；登录、凭据输入与设备授权走正常入口。

如有本地私有工作站环境技能或 `~/.config/t3-code-environment-setup/`，执行前先读取适用说明和配置；仅查看当前任务需要的非秘密字段。
