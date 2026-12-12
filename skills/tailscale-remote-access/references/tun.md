# 防止代理或 TUN 接管 Tailscale

**先查两条路由。** 程序访问工作站的 `100.x` 私网地址，应交给系统 Tailscale 网卡。Tailscale 再向对端的真实网络端点发送加密 UDP，通常应经当前 Wi-Fi 或以太网出站。代理规则写着 `DIRECT` 只说明代理的处理决定。实际出站还要看系统路由、进程和活跃连接。

## 先做只读检查

两端分别运行前两条。第三条换成对端的实际 Tailnet 地址，两个方向各做一次。在打开 T3 线程或操作 RustDesk 时再看最后一条。

```text
tailscale ip -4
tailscale netcheck
tailscale ping 100.64.0.42
tailscale status
```

- `netcheck` 观察 UDP 是否可用、NAT 情况与本端公网出口。把结果和本网络预期出口核对。它提供探测信息，目标以活跃通信时的对端记录为准。
- `direct` 表示设备间直连，`peer-relay` 经过同网中继设备，`relay` 经 DERP。最初几包可能先经中继。持续中继时检查两端 UDP、NAT 和代理路径。受限网络可继续用中继，单凭地区名或延迟无法判定代理接管。
- 以下 `100.64.0.42` 是示例私网 IP，`203.0.113.9` 是文档示例地址。第二条换为已核实的**对端直连端点**，去掉 UDP 端口。只见中继且无法核对端点时，先做第一条。切勿将中继地址或本机出口当成对端。

Windows PowerShell 看 `InterfaceAlias` 和源地址。

```powershell
Find-NetRoute -RemoteIPAddress 100.64.0.42
Find-NetRoute -RemoteIPAddress 203.0.113.9
```

Linux 看 `dev` 与 `src`。如有策略路由，再对照 `ip rule` 和实际进程走向。

```sh
ip route get 100.64.0.42
ip route get 203.0.113.9
```

若第一条走 Tailscale，第二条走物理上联且应用正常，记录结果即可。若第二条走代理 TUN，在有权管理该代理的设备上按下节处理。局域网直连可能显示内网端点，按实际地址查路由。以下配置只示范 IPv4，IPv6 应核对实际 IPv6 路由与接口。

## Mihomo 开启 TUN 时怎么配

先记录原配置、在线规则和可用管理入口。核实进程名、系统实例与网络策略。下面是需要**合并**的片段。使用客户端的持久化覆写功能，保留原规则和排除项。订阅管理的临时生成文件可能在更新时被覆盖。

**第一层，进程规则。** 在兜底代理规则之前放行实际 Tailscale 守护进程 UDP 和客户端 STUN。Windows 示例见下，Linux 核实进程名后去掉 `.exe`。检查当前内核能否识别进程。AI、浏览器和控制面 HTTPS 沿用各自的出口策略。

```yaml
rules:
  - AND,((NETWORK,UDP),(PROCESS-NAME,tailscaled.exe)),DIRECT
  - AND,((NETWORK,UDP),(DST-PORT,3478),(PROCESS-NAME,tailscale.exe)),DIRECT
```

**第二层，系统选路。** 已启用 `tun.auto-route` 且 TUN 接管了相关路径时，在现有 `tun` 下合并 `route-exclude-address`。先核对运营商或其他 VPN 是否也用 `100.64.0.0/10`。存在冲突时由管理员按设备缩小到已核实的目标 `/32`，验证两张网都能访问。只有确认外层端点被接管时才加入对应公网 `/32`。该例外影响发往此 IP 的全部流量，以下注释中的示例地址须替换。

```yaml
tun:
  route-exclude-address:
    - 100.64.0.0/10
    # - 203.0.113.9/32
```

1. 重载后，在代理前端核对实际生效规则和 TUN 排除项。仍进入代理的相应 UDP 应命中 `DIRECT`。已绕开代理网卡的流量可能不会出现在连接列表中。
2. 重做两条系统路由查询和双向测试，复查原 T3 线程、SSH 与日常代理应用。若重载后旧连接复用原路径，先重连自己的测试会话。异常时恢复备份并验证原入口。
3. 校园网重新认证、切热点、电脑休眠唤醒、订阅更新或重启后复查。对端公网 IP 变化时先核对固定设备身份及私网地址，再连续两次确认新端点。多个出口、离线或地址波动时暂缓改动。仅替换自己管理的旧例外，保留其他条目。端点只换 UDP 端口时，IP 例外无需改动。

## 桌面和终端一起卡怎么办

保持同一网络、同一目标、相同画质和分辨率。按下表从上往下查，每次只改一项。

| 检查 | 怎么看 | 能得出什么结论 |
| --- | --- | --- |
| 笔记本到当前物理网关 | Windows 用 `ping -n 20 网关IP`，Linux 用 `ping -c 20 网关IP`。分开记电池和接电 | 网关响应也频繁抖动时优先查 Wi-Fi、信号和省电设置。禁回 ICMP 时改用其他同网对照 |
| 笔记本到工作站 | 记录双向 ping 的首包、稳定路径、耗时和超时，换网再查端点 | 手机 5 GHz 热点只影响手机到笔记本这一段，运营商网络仍可能走中继 |
| 应用本身 | T3 重开同一线程，SSH 核对原任务，桌面用同一窗口测试滚动、中文输入和重连 | 只有画面卡时再查捕获、编解码和渲染。ToDesk 需看自身会话诊断 |

报修只提供时间、网络类型、所选入口、路径类型、异常步骤和脱敏报错。网卡地址、配对信息和完整日志留在本机。

[Tailscale 路径判断](https://tailscale.com/docs/reference/connection-types) · [Mihomo 路由排除](https://wiki.metacubex.one/config/inbound/tun/) · [Mihomo 规则](https://wiki.metacubex.one/config/rules/)
