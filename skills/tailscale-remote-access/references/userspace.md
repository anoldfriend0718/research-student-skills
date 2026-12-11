# Tailscale 用户态与本机转发

适用于无法使用系统 TUN、或需要与现有实例隔离的运行面。连接端和工作站均可为 Windows 或 Linux。优先使用标准客户端；用户态启动参数以该平台当前的 `tailscaled --help` 为准。Windows 便携运行模式和自定义命名管道只有在该分发版明确支持时使用。

## 连接与路径

1. 为用户态实例使用独立的状态目录和管理 socket。启动 `tailscaled --tun=userspace-networking`，需要应用显式使用 SOCKS 时指定一个可用的 `--socks5-server=127.0.0.1:端口`。对新的实例，用匹配 socket 的 `tailscale up` 按正常流程登录。已有节点恢复时继续使用原状态。不要从其他设备复制 Tailscale 状态作为新节点身份。
2. 先在工作站核实目标后端地址能从本机访问。将一个未占用的 Tailnet TCP 端口映射到它。下例仅演示端口，命令在**工作站**用正确的管理 socket 运行：

```text
tailscale --socket "YOUR_CONTROL_SOCKET" serve --bg --tcp=23775 tcp://127.0.0.1:3775
tailscale --socket "YOUR_CONTROL_SOCKET" serve status --json
```

3. 在**发起连接端**运行随包的标准库转发器。将示例地址 `100.64.0.42` 换成经确认的对端 Tailnet IP。使用 `--tailscale` 指向自定义 CLI 路径，或省略后沿用 PATH；系统默认 socket 可省略 `--socket`。服务端 TCP `23775` 和客户端新开回环 `24775` 彼此独立。

```text
python scripts/loopback_relay.py --peer 100.64.0.42 --peer-port 23775 --listen-port 24775 --socket "YOUR_CONTROL_SOCKET"
```

4. 应用在客户端打开 `127.0.0.1:24775`。RustDesk 用 `地址:端口`，T3 的桌面客户端使用自己的正式配对协议。对于 T3，先从客户端经此地址读取 `/.well-known/t3/environment` 验明目标，再通过环境设置使用以**客户端可达地址**为入口的配对链接。用 `t3 auth pairing create --help` 确认已安装版本是否支持通过 `--base-url` 指定这个地址。
5. 需要反向 T3 时，镜像部署另一条 Serve 和本机转发，改用另一个可用端口。现有客户端地址已经固定时，先在临时端口完成授权和实际会话测试，再切换正式端口。配置了两路转发还需分别核实两侧环境能读取对方。

转发器在客户端仅监听 `127.0.0.1`，为每条应用连接启动一次 `tailscale nc`。用临时监听证明连通后再纳入重启主管；单项停用用对应 socket 上的 `serve --tcp=端口 off`。真实会话活跃时保留已有管理通道。

- [Tailscale 用户态网络](https://tailscale.com/docs/concepts/userspace-networking)
- [Tailscale Serve 的 TCP 转发](https://tailscale.com/docs/reference/tailscale-cli/serve)
