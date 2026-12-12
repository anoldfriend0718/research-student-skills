---
name: tailscale-remote-access
description: 从零搭建或恢复 Windows、Linux 工作站的 Tailnet 远程接入。适用于 Tailscale、RustDesk 私有远程桌面、T3 Code 配对与双向 Serve、防代理/TUN 劫持 UDP 核查、受限环境的用户态转发和断线验收。
---

# Tailscale 工作站远程接入

Windows 和 Linux 均可作为连接端或被控工作站。开始前确认两端账号、系统、工作站本地服务、Tailnet 访问授权及现有备用入口。使用客户端访问地址与工作站后端监听地址分别记录，避免把本机回环端口写成对端端口。

- 全新搭建时读[搭建配置](references/setup.md)，按 Tailscale → 防代理/TUN 劫持核查 → RustDesk 或 T3 Code → 启动恢复 → 真会话验收推进。
- **必检项：禁止本地代理或 TUN 劫持 Tailscale UDP。** 搭建、巡检及延迟突增时检查两层配置。代理规则放行 `tailscaled` 的 UDP 与 STUN 直连，保留控制面 TCP/HTTPS 原规则。启用代理 TUN 自动路由时，在 TUN 路由层排除对端工作站公网地址与 `100.64.0.0/10`。用系统路由、`tailscale netcheck`、`tailscale status` 和双向 `tailscale ping` 验收，见[搭建配置](references/setup.md#5-防止代理与-tun-劫持-tailscale-udp必检项)。
- 两端使用标准 Tailscale 网卡时，优先用标准私网连接。只有环境无法使用该方式时，再读[用户态转发](references/userspace.md)。
- 既有部署故障时，先查节点连接、端口监听、服务身份和应用会话，再恢复故障组件。核对原有 SSH、远程桌面、代理和其他 Serve 映射，保留可用的回退。
- 用现成的客户端或配对流程录入密码、登录凭据与一次性配对链接。把配置模板、连接地址和运行秘密分开；研究组共用 Tailnet 时只开放经授权的设备和端口。

如有本地私有工作站环境技能或 `~/.config/tailscale-remote-access/`，执行前先读取适用说明和配置；仅查看当前任务需要的非秘密字段。
