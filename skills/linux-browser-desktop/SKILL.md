---
name: linux-browser-desktop
description: 在 Linux 复用已授权的 Chrome 执行网页核验、表单和下载，按需操作 X11 原生窗口，维护后台会话巡检及有限登录恢复。
---

# Linux 浏览器与桌面

如有本地私有工作站环境技能或 `~/.config/linux-browser-desktop/`，执行前先读取适用说明和配置；仅查看当前任务需要的非秘密字段。

按[操作入口](references/operations.md)选择当前会话可用的工具。网页优先用浏览器语义工具，原生窗口用平台支持的桌面工具。依用户授权配置后台巡检时，读[会话守护](references/session-guard.md)、[运行维护](references/runtime.md)与[站点登记](references/site-enrollment.md)。

校外访问北京理工大学 WebVPN、图书馆数据库或财务门户时，读[北理工公网访问与会话恢复](references/bit-public-access.md)。

## Chrome Playwright MCP / CDP

- 优先使用当前会话已经公开且获授权的 Chrome 工具。核对 MCP 版本、实际执行面、配置的 CDP 入口和超时。容器运行 Chrome 时，可使用已有受控入口在容器内启动 MCP，与桌面工具连接同一个浏览器配置。安装后须重新载入技能或会话并确认工具可见。
- 对支持内建远程调试的 Chrome，在 chrome://inspect/#remote-debugging 按正常流程启用当前实例的调试，确认监听为 loopback。新连接触发的 Allow 提示由用户正常确认，或在明确授权且宿主允许时按登记的精确窗口规则处理。扩展与 CDP 是不同连接方式，分别验收。
- 先列标签，按真实 URL 或标题选中后读快照。根据当前 schema 使用 browser_tabs、browser_snapshot、browser_fill_form、browser_click 等能力；部分版本使用 target。每次状态变化后重读，废弃旧标签号与元素引用。
- 复用连接，避免同时操纵同一浏览器。仅关闭本任务已完成的自建标签。筛选、翻页或导出后查期间、归属、数量和合计；下载在真实执行端核路径、文件类型与内容。业务暂存、提交和支付以各自授权与持久回读验收。工具联调使用临时测试页。
- 记录正式工具发现、页面快照、动作结果、下载落盘及业务回读。当前浏览器的个人登录、机构访问和全文下载权限各自取证。升级 Chrome 或 MCP 时从已安装版本帮助和[上游配置说明](https://github.com/microsoft/playwright-mcp/blob/main/README.md)核支持参数。

## X11 原生窗口

只在用户要求且当前平台允许时操作桌面。先确认 DISPLAY、真实用户会话和窗口，按宿主要求优先使用语义控制。X11 诊断可用 xdotool getactivewindow 与 xwininfo 核窗口；在允许的执行面用[截图工具](scripts/capture.py)写到新建的私有 PNG 路径。

```bash
python3 /path/to/linux-browser-desktop/scripts/capture.py --window WINDOW_ID --output /path/to/private/new-window.png
```

基于当前截图定位目标。仅在宿主授权使用 X11 工具时，可用 xdotool windowactivate --sync WINDOW_ID 聚焦，使用 xdotool mousemove --window WINDOW_ID X Y click 1 点击，使用 xdotool type --clearmodifiers -- '文字' 输入或 xdotool key --clearmodifiers ctrl+l 发快捷键。每批操作后重新观察，避免并发控制与过期坐标。连接失败时报告窗口与显示层结果，账号、验证码及系统授权由用户完成。
