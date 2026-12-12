---
name: tailscale-remote-access
description: 选择和配置 Windows、Linux 科研工作站的校内外远程接入。用于 RustDesk、ToDesk、SSH 与文件传输、Tailscale Serve、换网卡顿、检查 Mihomo 或代理 TUN 劫持 UDP、断线恢复。
---

# 先按任务选入口

先从用户给出的地点、任务和已有授权确定路线。用户已选线路时按其选择执行。若缺关键信息，只问目标工作站、所需操作或尚缺的授权。先确认入口已开通还是需要本人搭建。

| 任务 | 首选 | 如何确认 |
| --- | --- | --- |
| 校内桌面 | [RustDesk → 校内](references/setup.md#校内桌面)，经校园网 SSH 转发 | SSH 实际目标为校园地址，能操控目标桌面 |
| 校外桌面 | [ToDesk](references/setup.md#校外桌面)，备用 RustDesk → Tailscale | 核对授权设备、窗口与输入 |
| 终端、传文件 | [校内 SSH 或校外系统版 Tailscale + OpenSSH](references/setup.md#终端与文件) | 主机指纹、账号、路径和文件哈希 |
| T3 Code | [Tailscale Serve](references/serve.md)，校内外复用同一环境 | 远端项目、用户和原线程可恢复 |
| 工作站互传 | [组内网 SSH 或 rsync](references/setup.md#工作站互传) | 源机直达目标，抽查两端文件 |

- **首次配置**读[接入步骤](references/setup.md)。使用本人账号，先查已有服务、映射和授权。系统版承担日常连接。仅在系统网卡受限时读[用户态接入](references/userspace.md)。
- **必检项：禁止本地代理或 TUN 劫持 Tailscale UDP。** 首装、切网、重启、订阅更新和卡顿时按[路径检查](references/tun.md)复核。分别确认目标私网地址与外层端点的路由。记录真实业务期间的直连或中继状态。
- **换线由使用者决定。** RustDesk 只尝试所选入口。慢、超时或拒绝时报告原因，提示手动重选。Tailscale 内部可从中继切到 P2P。重连后先检查原任务。
- **交付**说明实际入口、终点身份、业务结果及待验证项。修改前记录可用入口，回退只处理本次新增项。凭据、配对链接、完整网络日志留在本人设备。

有本地私有工作站说明或 `~/.config/tailscale-remote-access/` 时，只读当前任务需要的非秘密字段。
