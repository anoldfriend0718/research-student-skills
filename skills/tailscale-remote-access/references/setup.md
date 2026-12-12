# Windows / Linux 工作站搭建配置

## 1. 建立 Tailnet

### 先选账号与加入方式

- **自己新建 Tailnet**：在 Tailscale 注册页选择 **Sign up with Google**，登录自己的 Google 账号并按页面提示完成授权。Google 是可选登录方式，也可选页面支持的其他身份提供商。给自己的第二台设备接入时，使用同一账号，并确认客户端选中了同一个 Tailnet。
- **加入课题组已有 Tailnet**：先确认管理员要求使用的账号，再打开管理员给的邀请链接，用自己的受邀账号登录。若同一账号有多个 Tailnet，在客户端确认选中了课题组的网络。加入后按管理员分配的权限访问。
- **Linux 工作站没有桌面**：在终端运行下文的 `tailscale up`，然后在本人的可信浏览器打开终端给出的一次性登录链接。机构 Google Workspace 若显示 `admin_policy_enforced`，由该机构管理员确认应用访问权限。

[Tailscale 的 Google 登录说明](https://tailscale.com/docs/integrations/identity/google-sso) · [Tailscale 快速入门](https://tailscale.com/docs/how-to/quickstart)

- **Windows**：从官方来源安装 Tailscale，登录受管理的 Tailnet。检查托盘客户端和 `tailscale status`。计划开机后无人登录访问时，核对当前版本的无人值守运行设置，并用实际注销与重启验收。
- **Linux**：按发行版安装 Tailscale，确认 `tailscaled` 服务可用。按操作权限使用 `sudo systemctl enable --now tailscaled` 和 `sudo tailscale up`。原来已经配对的节点直接复用。
- **两端**：记下工作站设备名、`tailscale ip -4`、客户端身份与允许访问的端口。用 `tailscale status`、`tailscale ping 工作站名` 确认连通性；再从客户端测试实际服务。共享 Tailnet 的访问策略由已有授权的管理员配置，不用公网 Funnel 代替私网访问。没有系统网卡的运行面见[用户态转发](userspace.md)。

## 2. 搭建 RustDesk

1. Windows 和 Linux 从官方发行渠道安装 RustDesk。工作站启用 **Direct IP access**。在工作站确认实际 TCP 端口，官方默认是 `21118`，改过则以设置和监听为准。
2. 只对允许的 Tailnet 客户端开放该端口。Windows 检查防火墙规则和接口范围，Linux 检查现有防火墙及接口规则，确认宽范围的既有许可不会绕过本次限制。对于监听在所有网卡上的 RustDesk，使用防火墙限制来源；若环境需要原生回环或隔离命名空间，先确保后端只通过受控接口可达。
3. 第一次连接用手动批准，客户端连接 `工作站的Tailnet地址:端口`。确认画面和输入后，如确需无人值守，再按用户授权设置独立固定密码，选择密码批准。客户端是否记住密码由设备用户决定。
4. 被控端要有实际可捕获的桌面。Windows 验收锁屏或注销后的表现。Linux 核对发行版、桌面会话、Wayland/X11 与实际用户的兼容性；用已有 VNC 作同屏对照时核对真实桌面，VNC 显示号并不等于 X11 的 `DISPLAY`。

## 3. 搭建 T3 Code

1. 在承担计算或代理任务的 Windows 或 Linux 工作站启动 T3 桌面后端，或使用当前版本支持的 `t3 up` 后台模式。确认实际监听、版本和环境身份。对计划长期运行的工作站，先验证关闭窗口、注销和重启分别会不会停止后端。
2. 有标准 Tailscale 网卡时，优先使用 T3 自带的 **Settings → Sharing & access → Tailscale HTTPS**；启用前核对 MagicDNS、HTTPS 证书和权限是否齐全。CLI 工作站可按版本支持选择 `t3 serve --tailscale-serve` 或其他官方入口。需要桌面客户端经指定私有 TCP 和本机回环访问时，先核对 T3 本地后端，再按[用户态转发](userspace.md)中的 Serve 示例挂接。面向官方托管的网页端时使用 HTTPS。
3. 在目标 T3 生成短时配对链接，在客户端的环境设置中添加实际可访问的地址。已有环境只需换路线时，优先修改路线并保留配对。双方都要远程调用时，分别从两侧完成所需授权。普通桌面访问与 Agents 的 **Settings → Labs → Linked environments** 是两种能力；后者的连接有方向性，从最小访问权限开始。
4. 用既有测试任务验证打开会话及实时更新。需要验证双向调用时，从两侧各读一次对方的会话。不要用新配对来掩盖错误的监听或转发；先区分目标身份、网络连通和权限错误。

## 4. 启动恢复、验收与撤销

- **Windows 工作站**：标准 Tailscale、RustDesk 和 T3 分别确认自身服务或自启选项。用户态额外转发器可用当前用户的登录计划任务启动。动作填实际 Python 路径和参数，引号包住含空格的路径，工作目录设到脚本目录。若需无人登录运行，按该应用支持的服务方式配置并实际注销验证。
- **Linux 工作站**：标准 Tailscale 核对系统服务。自定义转发器可以作为用户级 systemd 服务运行，使用具体的 `ExecStart`、`Restart=on-failure` 和有限重试延时；由相应 Tailscale 服务启动后再启动。需要用户管理器在注销后运行时，核对 linger 及系统授权。RustDesk 能访问网络并不能证明有图形会话。
- 验收按顺序查节点状态、监听所有者、映射、实际 RustDesk 画面或 T3 会话，再用隔离测试链路验证短时断线和恢复。标注测试网络和是否直连；冷启动另验。重连成功要看到同一个客户端恢复原桌面或原会话。
- 改前保存目标服务定义与既有映射。回退只撤销本次新增的端口、任务或单元，并复查原入口；另一个应用共享同一 Tailnet 时保留其映射。

## 5. 防止代理与 TUN 劫持 Tailscale UDP（必检项）

- **代理规则误分流。** WireGuard 与 STUN（UDP `3478`）命中代理兜底规则时，流量可能绕行海外代理节点。此时 `tailscale status` 仍可能显示 `direct`，对端看到的却是代理出口，往返延迟可升至数百毫秒。
- **TUN 自动路由接管。** 即使 `rules` 已命中 `DIRECT`，发往对端公网 IP 的 UDP 仍可能先进入代理 TUN 虚拟网卡。使用 `stack: gvisor` 时，Mihomo 在用户态接收并重新发出 UDP，在上游 NAT 之前多一层地址和端口映射。睡眠、换网或 NAT 会话老化后，原打洞路径可能失效并退回 DERP。经海外 DERP 中继时，往返延迟可能达到 500–1000+ ms，远程桌面会掉帧或卡顿。

### 判定方法

1. 在两端运行 `tailscale netcheck`。用户态实例带对应的 `--socket`。核对报告的 `IPv4` 是否为各端本地网络的实际公网出口，排查是否绕行代理。
2. 双向运行 `tailscale ping <对端Tailnet地址>`，然后在活跃通信时查看 `tailscale status`。记录 `direct` 对应的公网端点及往返延迟，或记录 `relay` 对应的 DERP 区域。
3. 在运行代理 TUN 的一侧查询到对端公网 IPv4 的系统路由。Windows 用 `Find-NetRoute -RemoteIPAddress "<工作站公网IP>"`，查看 `InterfaceAlias`。Linux 用 `ip route get "<工作站公网IP>"`，查看 `dev`。替换占位符后执行，确认公网端点经 WLAN 或以太网等物理网卡出站。
4. 查看代理活动连接（如 Mihomo API `/connections`），确认进入代理的 Tailscale UDP 命中 `DIRECT`。已在系统路由层绕开 TUN 的流量无需出现在该列表。

### 两层加固

1. **代理规则层放行 UDP。** 放行 `tailscaled` 的 UDP 与客户端的 STUN。控制面 TCP/HTTPS（登录、密钥交换、DERP 列表）沿用原策略。将以下规则加入 Mihomo 的 `rules`，位置在兜底规则之前。Windows 用示例中的进程名，Linux/macOS 去掉 `.exe`。

   ```yaml
   - AND,((NETWORK,UDP),(PROCESS-NAME,tailscaled.exe)),DIRECT
   - AND,((NETWORK,UDP),(DST-PORT,3478),(PROCESS-NAME,tailscale.exe)),DIRECT
   ```

   部分前端（如 Clash Verge 2.1.2）只合并全局 `prepend-rules` 键。通过该前端的扩展脚本把条目展开到最终 `rules`，重载后核对在线规则。

2. **TUN 路由层绕开虚拟网卡。** Mihomo 已启用 TUN `auto-route` 时，在现有 `tun:` 下追加以下排除项，保留已有条目。公网地址优先从对端工作站的 `tailscale netcheck` 读取，也可用 `tailscale status --json` 中可确认的该工作站公网端点。只填 IPv4，将端点里的 UDP 端口去掉。`100.64.0.0/10` 一并排除，让系统或现有用户态接入按原方式处理 Tailnet 地址。

   ```yaml
   tun:
     route-exclude-address:
       - <工作站公网IP>/32
       - 100.64.0.0/10
   ```

   改前备份。使用 Clash Verge 等前端时，同时更新持久化配置（如 `config.yaml`）和实际交给内核的运行配置，再热重载。之后只关闭已确认属于 `tailscaled` 的旧 UDP 连接，触发重新打洞。对端公网 IP 变化时，同步更新两处的 `/32` 条目并重新验收。

### 验收要点

- 系统路由显示对端公网 IP 经物理网卡直出。Mihomo 运行时 `GET /configs` 返回的 `tun.route-exclude-address` 包含对端公网 `/32` 与 `100.64.0.0/10`。
- `tailscale netcheck` 显示本地真实公网出口。活跃通信时 `tailscale status` 显示 `direct`，双向 `tailscale ping` 延迟较故障时明显回落。
- 检查仍进入代理的 Tailscale UDP 命中 `DIRECT`，并验证控制面 HTTPS 和常规代理可用。客户端重启或订阅更新后复核在线规则与 TUN 排除项。

- [Mihomo TUN 路由配置](https://wiki.metacubex.one/en/config/inbound/tun/)
- [Tailscale 连接类型与诊断](https://tailscale.com/docs/reference/device-connectivity)

- [Tailscale 官方安装指南](https://tailscale.com/docs/install)
- [RustDesk 官方直接连接和密码设置](https://rustdesk.com/docs/en/self-host/client-configuration/advanced-settings/)
- [T3 Code 官方远程接入指南](https://t3.codes/docs/remote-access)
