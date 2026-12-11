# 本地安装、Provider 与远端执行主机

## 先决定安装面

| 需求 | 安装位置 | 入口 |
| --- | --- | --- |
| 在自己的 Windows 或 Linux 图形环境写代码，也从这里看远端任务 | 本机桌面版，若本机也执行，还需本机 Provider 及项目目录 | 官方桌面安装包；首次启动核对 Local environment |
| 只从本机查看和操作远端 | 本机桌面版作为客户端，远端机器承担执行 | 在客户端配置或保留远端环境；确有需要时再关闭本地环境 |
| Windows 或 Linux 工作站提供常驻执行 | 工作站的目标操作用户，或明确选定的已有容器 | 官方 CLI 加后台服务，或复用已部署的项目专用服务 |
| 只能 SSH 到 Linux，想由 T3 Desktop 托管 | 本机桌面版和已授权 SSH 目标 | 见[远端接入](remote-and-validation.md#2-选择一种连接方式) |

1. 从[官方安装页](https://t3.codes/docs/install)选择对应 OS/架构的受支持发行包，有命令行需要再按官方方式安装 `t3`。先记录桌面或 `t3 --version`；同一状态目录已有后端时，先识别运行身份、监听与数据位置。
2. 在**实际执行端**以目标普通用户验证项目目录、Git、语言运行时和 Provider 所需的 CLI。在 T3 的 Provider 设置选要用的 Provider，按其正式流程登录，并核对实际运行同一用户、同一 Provider 实例和工作目录。本机能用某模型不能证明远端也有登录、网络或权限。CLI 的 PATH 与后台服务环境可能有差异，从该服务或托管 SSH 的上下文复验。先确认 Provider 可用状态，需要耗用模型额度的端到端验证只在授权范围内做一次轻量运行。[官方 Provider 入口](https://t3.codes/docs/remote-access)
3. 一个执行端先只启动一套负责该数据目录和端口的 T3 后端。桌面运行模式适合有人操作。需离开客户端后继续运行时，可用官方 CLI 常驻方式。切换运行方式前核实现有任务、数据位置及回退，分清桌面后端与 SSH 托管后端。

## 按 Windows、Ubuntu 或 CentOS 选择安装包

| 系统 | 图形界面 | 命令行或远端主机 |
| --- | --- | --- |
| Windows | 官方安装包，或运行 `winget install T3Tools.T3Code`。桌面带的 `t3` 可在 Settings → About 中检查是否已加入 PATH | 原生后台用 Windows 版 CLI。如果已经明确选用 WSL，把 Provider 和项目放在实际执行的 WSL 发行版 |
| Ubuntu | 下载与架构匹配的官方 .deb，用 `sudo apt install ./实际安装包.deb`，或用官方 AppImage | 无桌面时安装官方 Linux CLI，先核对普通用户 PATH、systemd 用户服务和 Provider |
| CentOS / CentOS Stream | 核对发行版、架构、图形环境和当前发行包依赖。可在兼容时试官方 AppImage | 先用 `cat /etc/os-release`、`uname -m` 和 `ldd --version` 识别运行环境，再用官方 Linux CLI 验证。如果旧系统的运行库不兼容，在受支持的 Ubuntu 虚拟机或容器中安装，保留宿主原系统库 |

使用容器时，在容器里安装 T3 CLI、实际要用的 Provider 和项目依赖。项目、T3 用户数据及获授权的 Provider 配置放到本机持久化卷。先从容器内验工作区、运行用户和版本，从宿主验服务管理与私有入站地址。不要让宿主和容器的两个 T3 后端同时写同一套用户数据。 [T3 Code 官方安装与平台选项](https://t3.codes/docs/install)

## 官方 CLI 常驻方式

下面是支持这些子命令的 T3 安装可以采用的操作。先查看 `t3 --help` 和 `t3 service --help`，在**工作站**执行。已有自定义服务先诊断现行服务，避免另装占用同一数据目录的后台进程。

```text
t3 --version
t3 service install
t3 service status
t3 status
```

默认监听先保持回环；需要其他设备访问时，按[远端接入](remote-and-validation.md)选择 T3 Connect、私有入口或托管 SSH。只在确实需要直接 LAN/Tailnet 访问并已确认防火墙和访问范围时，采用官方 `t3 up --lan` / `--lan` 选项。官方后台服务的环境参数按当前文档使用 `service.env`，例如专用的本机监听地址或端口。用启动日志和实际监听核对生效值；登录状态、密钥和代理凭据保留在本机受控的位置。

- **Windows**：官方 CLI 后台服务依托用户任务计划。锁屏与退出登录的结果分别验证，不能根据计划任务显示存在推断注销后一直可用。
- **Linux**：核对 systemd 用户服务、运行用户和实际工作区。如需开机启动或退出 SSH 后继续运行，按权限确认 linger。使用容器时单独核对宿主入口、容器内后端、挂载和持久化目录。
- **更新和回退**：先核对目标实例、当前会话、数据与版本，再用对应安装方式更新。若只想撤销一个远端环境，优先撤销路由或配对。明确退役某个官方 CLI 服务时再用该版本支持的服务卸载入口，确认影响和用户数据位置。

[T3 Code 官方安装](https://t3.codes/docs/install) · [后台服务与平台差异](https://t3.codes/docs/background-service)
