# 校内外接入步骤

管理员提供本人可用的机器别名、主机指纹、授权入口、账号和目录。下文的 `campus-host`、`lab-tail`、`lab-lan`、`student` 和端口都是示例。用手里的实际参数替换。已开通校内 SSH 或 ToDesk 的同学可以直接跳到相应章节。

## 接入系统版 Tailscale

### 先选账号与加入方式

- **加入课题组已有 Tailnet**：先确认管理员要求使用的账号，再打开管理员给的邀请链接，用自己的受邀账号登录。若同一账号有多个 Tailnet，在客户端确认选中了课题组的网络。加入后按管理员分配的权限访问。
- **自己新建 Tailnet**：在 Tailscale 注册页选择 **Sign up with Google**，登录自己的 Google 账号并按页面提示完成授权。Google 是可选登录方式，也可选页面支持的其他身份提供商。给自己的第二台设备接入时，使用同一账号，并确认客户端选中了同一个 Tailnet。
- **Linux 工作站没有桌面**：在终端运行下文的 `tailscale up`，然后在本人的可信浏览器打开终端给出的一次性登录链接。机构 Google Workspace 若显示 `admin_policy_enforced`，由该机构管理员确认应用访问权限。

[Tailscale 的 Google 登录说明](https://tailscale.com/docs/integrations/identity/google-sso) · [Tailscale 快速入门](https://tailscale.com/docs/how-to/quickstart)

1. Windows 安装官方客户端并在托盘登录。Linux 依发行版安装，在新工作站经授权执行 `sudo systemctl enable --now tailscaled` 和 `sudo tailscale up`。已配对设备复用原身份。两端运行 `tailscale ip -4` 和 `tailscale status`，确认正在使用的系统实例、设备名及所属网络。遇到两个相似节点，用系统服务与本机地址核实。
2. 管理员按用户、目标设备和 TCP 端口核对访问策略，检查已有宽泛授权。例子中，终端用 `22`，T3 使用分配的 Serve 端口，桌面仅给获批人员。对每项入口分别核对应用权限。共用硬件时按学生分配系统账号、工作区和 T3 执行环境。
3. 客户端执行 `tailscale ping 100.64.0.42`，将地址换成刚核对的目标私网 IP。按[防代理劫持检查](tun.md)查看实际路径，再按任务连接。P2P 优先，受限网络可以走 Tailscale 内部中继。T3 见[单独的 Serve 步骤](serve.md)。

## 终端与文件

已有 SSH 别名时用 `ssh -G campus-host` 或 `ssh -G lab-tail` 检查最终 `hostname`、`user`、`port`、`proxyjump` 和 `proxycommand`。首次配置可在本人 `~/.ssh/config` 中加入以下示例，放在通用匹配规则前。按管理员给出的地址替换 `.example` 域名和示例 IP。工作站已开放经授权的 OpenSSH 时，无需额外开启 Tailscale SSH 功能。

```sshconfig
Host campus-host
    HostName campus-host.example
    User student
    Port 22

Host lab-tail
    HostName 100.64.0.42
    User student
    Port 22
```

校内可达时用 `ssh campus-host`，校外用 `ssh lab-tail`。首次连接通过管理员提供的独立记录核对指纹。遇到指纹异常时暂缓登录，查清主机或密钥变更。进入 Linux 后依次运行 `hostname`、`whoami`、`pwd`。文件用 `sftp lab-tail` 或校内对应别名。先取一个有权读取的小文件，核对路径、大小和 SHA-256。Windows 用 `Get-FileHash 文件名`，Linux 用 `sha256sum 文件名`。

## 校内桌面

1. 先确认目标桌面可用、当前允许接管。已有选线快捷方式时打开 RustDesk 选「校内」。自行配时，两端安装 RustDesk。被控端管理员启用直接 IP 访问，核对后端实际端口和捕获会话，限制到回环或经批准的接口及来源。确认宿主机能连到该后端且允许本地 SSH 转发。
2. 在笔记本打开终端执行下例。左侧 `25118` 是笔记本空闲端口，右侧 `21118` 是工作站从自身回环可达的示例端口。使用前检查已有监听者。保留这个终端。

```text
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:25118:127.0.0.1:21118 campus-host
```

3. 在 RustDesk 输入 `127.0.0.1:25118`，由工作站端批准或使用本人获授权的认证方式。观察已打开的窗口并试一次输入。若占用端口，先核对旧转发的进程和目标，另选空闲端口时同步修改 RustDesk 输入。结束时断开桌面，再在自己打开的终端按 Ctrl+C 结束该转发。

## 校外桌面

- **首选 ToDesk**。安装客户端，用本人账号登录，在获授权的设备列表中选择工作站，按管理员设置完成验证。先核对工作站和桌面会话，用完断开。学生按已有授权选入口。
- **备用 RustDesk → Tailscale**。若已有快捷方式，选「Tailscale」。自行配时，管理员可将仅本机可达的 RustDesk 后端经 [Serve 的 TCP 模式](serve.md#已有回环服务时使用私有-tcp)映射到独立空闲端口，例如将后端 `21118` 映射到 `24118`。授权客户端在 RustDesk 输入 `100.64.0.42:24118`。用实际地址和端口替换示例，直接在 Tailnet 接口受限监听的已有服务可用其分配地址。
- **手动换线**。连接失败时显示当前选择和错误，返回选择界面。画面黑块先核对宿主的原桌面、Linux 的 X11/Wayland 捕获及用户。仅本地显示异常时可单独测试关闭客户端纹理渲染，再复查中文输入和重连效果。网络排查时固定画质和分辨率。

## 工作站互传

登录源工作站，在源机确认 `ssh -G lab-lan` 指向目标内网地址。用 `ip route get 目标内网IP` 核实组内网口。两端有 rsync 且已授权目标目录时，先试 `rsync -avn ./case/ lab-lan:project/case/`，核对源目录尾斜杠、目标路径和将被覆盖的文件。确认后去掉 `n`，完成后核对重要文件哈希。集群用指定登录节点，计算按 Slurm 规则提交。笔记本只发起管理操作。

## 自启与恢复

管理员分别检查系统 Tailscale、桌面会话、应用后端和可选转发器。Windows 的登录任务依赖用户登录。Linux 用户服务需核对注销后的存活条件。自启配置、实际重启、网络恢复和应用重连分别记录。断开前保留可用管理入口，恢复时先检查原进程、作业号和输出时间。

[官方安装说明](https://tailscale.com/docs/install) · [RustDesk 直接连接设置](https://rustdesk.com/docs/en/self-host/client-configuration/advanced-settings/)
