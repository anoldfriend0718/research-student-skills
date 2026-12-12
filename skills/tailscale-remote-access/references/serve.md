# T3 Code 通过 Tailscale Serve 接入工作站

让工作站运行 T3 后端和长任务，笔记本只负责操作。工作站的系统 Tailscale 将指定服务提供给获授权的私网设备。Serve 负责把连接送到本机服务，设备之间走直连还是中继由 Tailscale 协商。校内外复用同一远程环境。

## 学生接入已有工作站

1. 从管理员处确认**目标环境、完整访问地址、本人账号、项目目录**。只接入分配给自己的执行环境。在笔记本按[系统版接入步骤](setup.md#接入系统版-tailscale)登录获准的 Tailnet，先做[连接检查](tun.md#先做只读检查)。
2. 打开 T3 的 **Settings → Environments**。已有环境直接选用，检查活动路由。新增路线时在原环境选 **Add route**。首次接入用工作站端生成的短时配对链接，在本人桌面客户端完成配对。链接只在受信任的客户端使用。
3. 地址若为 `https://设备名.网络名.ts.net`，用管理员给出的完整主机名。若为 `http://127.0.0.1:24775`，先确认**笔记本上**有匹配的本地转发器。若只有工作站本机的 `127.0.0.1:3775`，向管理员确认已发布的入口。每台机器的 `127.0.0.1` 都指它自己。
4. 选中该远程环境的项目，在它的终端核对 `hostname`、`whoami`、`pwd`。容器可能有独立主机名和挂载路径。只读权限可核对管理员提供的环境名、既有项目及测试线程。重新打开同一线程，确认能读到最新状态。

## 管理员先确认后端

在实际执行端以工作站项目所属用户运行 `t3 status`，检查已有服务、用户数据目录和监听。容器部署时，从运行系统 Tailscale 的宿主验证回环可达。核准该用户可用的项目和应用权限，避免把教师的个人环境共享给学生。用 `tailscale serve status` 和 `tailscale serve status --json` 记录现有映射，检查授权策略、端口归属与冲突。在隔离测试账号上核对权限。未获准的设备应无法接入，未配对的客户端应无法读取线程或执行命令。若后端默认信任回环请求，先解决应用认证，再开放转发。全程限定在 Tailnet 内。

**新工作站先选 T3 内置的 HTTPS 入口。** 已有回环后端、容器或客户端固定地址要兼容时，选下文的私有 TCP 路径。按条件选一条即可。

## 新设备使用 Serve HTTPS

1. 管理员确认设备属于同一受控 Tailnet，具备 MagicDNS、HTTPS 证书及 Serve 所需权限。Linux 检查操作用户权限。核对目标 HTTPS 端口空闲且只向获准使用者开放。
2. 桌面后端在 **Settings → Sharing & access → Tailscale HTTPS** 启用并生成短时链接。新装 CLI 时，先按 `$t3-code-environment-setup` 的 `references/install-and-host.md` 设置本人执行环境。无现有后端时，可在本人项目中用 `t3 serve --tailscale-serve` 前台试运行，退出该终端会结束前台服务。CLI 部署用 `t3 pair --help` 核对本机选项。已有运行中且支持此功能的本人后端，可在其所属账号下用以下只读配对示例。工作权限由管理员按需另授。

```text
t3 pair --tailscale --scope orchestration:read --ttl 5m
tailscale serve status
```

3. 从输出核对完整 HTTPS 主机名、端口及本地目标。浏览器使用受支持的 HTTPS 入口。若 443 已占用，先查现有服务，使用当前版本支持的 `--tailscale-serve-port` 指定批准的空闲端口并同步授权。按上面的学生步骤验收。

## 已有回环服务时使用私有 TCP

以下是**已启用认证的 HTTP 后端与桌面客户端**示例。TCP 转发沿用后端协议。先确认工作站后端接受该访问方式。每台机器的参数按实测填写。

```text
笔记本 T3 客户端
    ↓ 可直接访问私网地址，或经本地转发 127.0.0.1:24775
工作站系统 Tailscale  100.64.0.42:23775
    ↓ Serve TCP
工作站本机 T3 后端    127.0.0.1:3775
```

**第一步，工作站管理员检查后端。** Linux 用 `ss -lntp`，Windows 用 `Get-NetTCPConnection -State Listen -LocalPort 3775`。核对进程、用户、已有配对和实际端口。下例使用支持环境描述接口的 T3 版本。Linux 使用 `curl`，Windows PowerShell 使用 `curl.exe`。只在本机查看结果。

```sh
curl --noproxy '*' --max-time 5 -fsS http://127.0.0.1:3775/.well-known/t3/environment
tailscale ip -4
tailscale serve status
```

**第二步，工作站管理员添加映射。** 仅在后端已验证、目标端口空闲且 Tailnet 访问策略已限制到指定用户与目标 `tcp:23775` 时执行。已有同一映射就复用。Linux 按已有权限操作。

```text
tailscale serve --bg --tcp=23775 tcp://127.0.0.1:3775
tailscale serve status
```

应看到 `tailnet only` 和 `23775 → 127.0.0.1:3775`。`--bg` 保存后台映射，T3 后端的常驻和注销恢复须单独配置。向 Tailnet 提供的是 `23775`。其他学生各自的后端、系统用户、端口和访问策略须对应。

**第三步，学生在笔记本验证目标。** 替换示例 IP。比较工作站与本机得到的环境标识。若该版本缺少描述接口，改用客户端内的身份、活动连接和原线程交叉核对。

```powershell
Test-NetConnection 100.64.0.42 -Port 23775
curl.exe --noproxy '*' --max-time 5 -fsS http://100.64.0.42:23775/.well-known/t3/environment
```

桌面端支持私网 HTTP 时可直接使用 `http://100.64.0.42:23775`。若客户端需固定回环入口，先在笔记本的 `tailscale-remote-access` 目录运行随包的转发器。检查 `24775` 空闲，保留终端。此例使用系统实例，依赖 Python 3 和 `tailscale nc`。

```powershell
python scripts/loopback_relay.py --peer 100.64.0.42 --peer-port 23775 --listen-port 24775
```

在另一个终端检查 `curl.exe --noproxy '*' --max-time 5 -fsS http://127.0.0.1:24775/.well-known/t3/environment`。确认与第一步相同。若普通客户端失败而显式绕开代理的请求成功，检查客户端自身代理和回环、目标主机的代理例外。测试通过后按需要配置单实例登录自启，先检查监听归属再启动。

**第四步，绑定已验证的地址。** 已有配对优先复用。新配对由执行环境所有者在工作站检查 `t3 auth pairing create --help`。版本支持且使用上述本地转发时，以下示例仅申请线程读取权限，配对链接限时使用。直用私网时把 `--base-url` 改为第三步核对的私网 URL。此参数决定链接中的访问地址。

```text
t3 auth pairing create --base-url http://127.0.0.1:24775 --scope orchestration:read --ttl 5m
```

用笔记本完成配对。配对码有效期与已建立会话的授权期限分别管理。需要终端或提交任务时按实际职责授予对应权限。只从笔记本操作工作站时，配置到此即可。若工作站也要调用笔记本，另核对反向后端、端口、授权和两端在线条件，再配 Linked environments。

## 验收、定位和撤销

| 观察结果 | 下一步 |
| --- | --- |
| 工作站本机请求失败 | 核对 T3 服务、实际端口和容器到宿主的回环映射 |
| 本机成功，笔记本私网 TCP 失败 | 核对两端系统实例、目标设备、Serve 映射、访问策略及[代理路由](tun.md) |
| 私网成功，笔记本回环失败 | 查本地监听 PID、转发器目标与 `tailscale nc` 子进程。端口占用时先识别已有实例 |
| 环境身份正确，客户端仍离线 | 核对 URL 协议、实际选中路由、配对授权、客户端代理与实时连接 |
| 线程能打开，模型启动失败 | 在执行端查 Provider 登录、进程环境和目录权限 |

验收时在测试项目打开原线程，检查实时更新。仅断开测试客户端后重连，查看原线程和原任务状态，确认运行位置。对长计算用作业号和输出核对，避免再次提交。分别记录真实换网、客户端重开、工作站重启后的恢复结果。

撤销时先恢复可用的原入口，再撤销测试配对和本人启动的转发器。HTTPS 由创建它的 T3 设置管理。若只撤销本例新增的 TCP 映射，在工作站核实归属后执行 `tailscale serve --tcp=23775 off`，再查 `tailscale serve status` 并逐项对比原清单。共享工作站禁止全量重置。

[T3 远程接入](https://t3.codes/docs/remote-access) · [T3 CLI](https://t3.codes/docs/cli) · [Serve TCP 与撤销](https://tailscale.com/docs/reference/tailscale-cli/serve)
