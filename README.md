# 学生科研常用 Skills

本仓库面向使用 Codex、Claude Code 或其他支持 `SKILL.md` 的学生与科研人员。公共包包含 **20 个工作流技能与 1 个第三方配套技能，共 21 项**。各技能的适用范围和版本见对应入口。维护者及上游署名、许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 远程工作站接入

先按任务选入口，只安装用得上的工具。已有工作站的同学，先向管理员领取本人能用的设备名、入口、账号和项目目录。登录确认、设备码和配对链接只在本人受信任的客户端中使用。

| 现在想做什么 | 首选 | 接下来做什么 |
| --- | --- | --- |
| 在校内操作桌面 | RustDesk → 校内 | [用校内 SSH 连接桌面](skills/tailscale-remote-access/references/setup.md#校内桌面) |
| 在家或出差操作桌面 | ToDesk | [打开获授权的设备，备用选 RustDesk → Tailscale](skills/tailscale-remote-access/references/setup.md#校外桌面) |
| 开终端、传文件 | 校内 SSH，校外系统版 Tailscale + SSH | [核对主机并传一个小文件](skills/tailscale-remote-access/references/setup.md#终端与文件) |
| 用 T3 Code 做长任务 | 校内外都用 Tailscale Serve | [连接已开通的工作站](skills/tailscale-remote-access/references/serve.md#学生接入已有工作站) |
| 两台工作站之间传算例 | 组内网 SSH 或 rsync | [在源工作站发起传输](skills/tailscale-remote-access/references/setup.md#工作站互传) |
| 切了热点、更新代理后很卡 | 先检查当前路径 | [查两条路由，再看是否需要改代理](skills/tailscale-remote-access/references/tun.md) |

### 安装与调用

只使用桌面、SSH 或排查网络，下载 [tailscale-remote-access](packages/tailscale-remote-access-v0.4.0.zip)。要配 T3 Code，再下载 [t3-code-environment-setup](packages/t3-code-environment-setup-v0.4.0.zip)。从仓库的 `packages/` 取对应 ZIP，对照同版本 [SHA256SUMS.txt](packages/SHA256SUMS.txt)，各解压为一个同名目录。Codex 可放在 `~/.agents/skills/`，Claude Code 可放在 `~/.claude/skills/`。检查每个目录的下一层就能看到 `SKILL.md`。已有同名技能时先核对来源。重新载入技能列表。

若已克隆学生仓库，也可在仓库根目录用 Python 3.11+ 安装。先核对预览列出的安装目标，再执行第二行。

```text
python install.py --agent codex --only tailscale-remote-access t3-code-environment-setup --dry-run
python install.py --agent codex --only tailscale-remote-access t3-code-environment-setup
```

装好后可以直接这样问。技能提供操作步骤，工作站账号、软件和访问权限由本人或管理员另行开通。

- `$tailscale-remote-access 我现在在校内，用 Windows 连实验室 Linux 桌面。帮我检查校内入口并验证画面。`
- `$tailscale-remote-access 我换手机热点后变卡了，先只读查系统网卡、代理 TUN 和实际连接路径。`
- `$t3-code-environment-setup 我拿到了工作站的 Serve 地址。帮我接入已有环境，确认执行目录并找回上次的线程。`

自己负责新工作站时，先配置[系统版 Tailscale](skills/tailscale-remote-access/references/setup.md#接入系统版-tailscale)，再按[Serve 配置](skills/tailscale-remote-access/references/serve.md)开通 T3。第一次拿到共享机器的同学按上表使用管理员分配的入口即可。

## 技能清单

| 类别 | 技能入口 | 适用任务 |
|---|---|---|
| 论文与知识库 | [xuqh-engineering-paper-writing](skills/xuqh-engineering-paper-writing/SKILL.md) | 根据证据组织论文贡献、正文主线、段落及返修 |
| 论文与知识库 | [manuscript-revision-diff](skills/manuscript-revision-diff/SKILL.md) | 将两份 Markdown 的英文修订差异生成逐词 HTML 对照 |
| 论文与知识库 | [researchwiki-steward](skills/researchwiki-steward/SKILL.md) | 整理论文卡、证据、术语、知识连接与项目综述 |
| 文档与引文 | [word-to-markdown-academic](skills/word-to-markdown-academic/SKILL.md) | 从学术 Word 生成带公式、图表、编号的 Markdown 工作副本 |
| 文档与引文 | [word-native-edit](skills/word-native-edit/SKILL.md) | 在 Word 副本中维护原位审稿标记、修订、公式、编号及原生引文 |
| 文档与引文 | [markdown-report-to-word](skills/markdown-report-to-word/SKILL.md) | 按参考版式将 Markdown 回排为可编辑 Word，检查公式、图表和分页 |
| 文档与引文 | [endnote-citation-audit](skills/endnote-citation-audit/SKILL.md) | 从 DOCX 提取待审核论点，用只读 EndNote 导出和本地 PDF 核对引文证据 |
| 文献全文 | [literature-fulltext-fetcher](skills/literature-fulltext-fetcher/SKILL.md) | 按 DOI、题名、网页、队列或已有正文选择全文获取或阅读路线 |
| 文献全文 | [nature-downloader](skills/nature-downloader/SKILL.md) | 按出版商 API、OA 与机构授权获取全文 |
| 文献全文 | [cnki-live-session-pdf-downloader](skills/cnki-live-session-pdf-downloader/SKILL.md) | 在已授权的 Chrome 或 Edge 会话中处理知网 PDF/CAJ 队列 |
| 文献全文 | [sciencedirect-live-session-fetcher](skills/sciencedirect-live-session-fetcher/SKILL.md) | 在已授权的浏览器会话中处理 ScienceDirect、IEEE 等出版社队列 |
| 文献全文 | [web-access](skills/web-access/SKILL.md) | 为机构全文下载提供本地浏览器 CDP 配套能力 |
| 工具与协作 | [chrome-form-filling](skills/chrome-form-filling/SKILL.md) | 按来源材料查询、导出或填写表单，暂存后刷新核对 |
| 工具与协作 | [codex-handoff](skills/codex-handoff/SKILL.md) | 保存当前目标、文件状态、已验证结果和待办事项 |
| 工具与协作 | [linux-codex-setup](skills/linux-codex-setup/SKILL.md) | 部署或排查 Linux/CentOS 上的 Codex，验证模型调用及工具执行 |
| Linux 工作站 | [linux-workstation-setup](skills/linux-workstation-setup/SKILL.md) | 判断宿主、容器与图形会话，配置科研 Python 并排查输入与显示 |
| 远程工作站 | [tailscale-remote-access](skills/tailscale-remote-access/SKILL.md) | 按地点选择桌面与 SSH 入口，配置 Tailscale Serve，检查代理 TUN 和换网卡顿 |
| 工具与协作 | [t3-code-environment-setup](skills/t3-code-environment-setup/SKILL.md) | 部署 T3 执行端，配置 Provider，接入工作站并验证原线程 |
| 工具与协作 | [antigravity-operations](skills/antigravity-operations/SKILL.md) | 安装和排查 ACP，零生成查询原生模型、订阅额度与认证 |
| Linux 浏览器与桌面 | [linux-browser-desktop](skills/linux-browser-desktop/SKILL.md) | 复用已授权 Chrome，检查 X11 窗口与配置有限会话守护 |
| 科研算力 | [slurm-case-workflow](skills/slurm-case-workflow/SKILL.md) | 用本人账户从工作站经局域网上传、提交 Slurm 作业和回传选定结果 |

`nature` 沿用上游技能命名。全文获取取决于用户的实际访问权限和出版商服务。

## 选择与安装

在安装技能的客户端准备 Git 和 Python 3.11+。仅手动安装 ZIP 时，可直接核验校验值，再解压到 Agent 使用的一个技能目录。

```text
git clone https://github.com/anoldfriend0718/research-student-skills.git
cd research-student-skills
python install.py --agent codex --only xuqh-engineering-paper-writing --dry-run
python install.py --agent codex --only xuqh-engineering-paper-writing
```

使用 `--only 技能名` 选择一项或多项。省略 `--only` 会安装全部技能。安装 `nature-downloader` 自动携带 `web-access`，安装 `researchwiki-steward` 自动携带 `word-to-markdown-academic`。全文路由器按所需路线调用下载技能。需要覆盖全部获取路线时，可一次安装相关技能。

```text
python install.py --agent codex --only literature-fulltext-fetcher cnki-live-session-pdf-downloader sciencedirect-live-session-fetcher nature-downloader
```

Codex 默认目标为 `~/.agents/skills/`，也可通过 `--destination PATH` 指定。Claude Code 使用 `--agent claude`，默认目标为 `~/.claude/skills/`。安装后重新载入技能列表，可通过 `$技能名` 调用。

安装器在写入前扫描目标目录。Codex 模式还默认检查 `~/.agents/skills/` 和 `~/.codex/skills/`，其他发现目录可重复传入 `--scan-root PATH`。它以 `SKILL.md` 的 frontmatter `name` 判重，已有副本即使位于不同根目录或使用不同文件夹名，仍会阻止整批安装。目标路径占用会单独检查。备份后可用 `--force` 更新原路径的常规目录，跨路径同名冲突仍须先处理。`--dry-run` 执行同样的检查，且不写入目标。`--no-default-scan` 适用于只需检查目标目录及显式发现目录的独立环境。

### 独立 ZIP

[packages/](packages/) 包含全部 21 项技能的独立 ZIP 和 [SHA-256 校验清单](packages/SHA256SUMS.txt)。每个 ZIP 解压出一个同名技能目录，配套技能可从相邻 ZIP 单独安装。交接技能的科研工作台参考来自可选的工程论文写作技能。Linux Codex CLI 更新随本批打包。[Linux ZIP](packages/linux-codex-setup-v0.4.0.zip) · [Linux 安装说明](skills/linux-codex-setup/README.md)

## 运行依赖

根据任务准备依赖。常用文档处理和引文审计依赖可装到独立 Python 环境中。活跃会话下载另有依赖清单。

```text
python -m venv .venv
# 激活虚拟环境后运行
python -m pip install -r requirements.txt
python -m pip install -r skills/sciencedirect-live-session-fetcher/scripts/requirements.txt
python check_environment.py
```

| 任务 | 运行条件 |
|---|---|
| 写作、资料整理和交接 | 文本操作通常可直接使用。需要跨聊天交接时，由当前 Agent 提供会话工具。 |
| Word 与 Markdown 转换 | Pandoc 可来自 PATH 或 `pypandoc_binary`。Word 转 Markdown 时，可用 MarkItDown 作文本对照。Markdown 回排使用 python-docx、lxml、Pillow 和 PyMuPDF。 |
| Word 原生修订、分页与引文 | 使用 Windows 上已安装的 Word。按任务准备 MathType、pywin32 或 EndNote Word 插件。原生修订、公式对象和分页应在文档副本中实际核验。 |
| EndNote 引文核对 | Python 导出工作簿使用 openpyxl，PDF 文本核对可用 pypdf。可选 Node 导出需运行环境提供 `@oai/artifact-tool`。 |
| 文献全文与网页操作 | 浏览器下载按路线准备 Node.js 22+、Chrome、Edge 或 Firefox。下载、填报与授权核验使用当前 Agent 实际可用的会话或工具。 |
| Linux 部署 | 需要获准的 SSH 入口和官方账号认证。可选探测脚本要求目标 Linux 有 Python 3.6+，也可先用 shell 核验。 |

## 本地检查

```text
python packages/build_packages.py
python tests/test_package.py
python tests/test_installer_dedup.py
python skills/literature-fulltext-fetcher/scripts/validate_unified_skill.py skills/literature-fulltext-fetcher
python -m unittest discover -s skills/nature-downloader/tests/python
node --test skills/nature-downloader/tests/unit/*.test.mjs
```

包检查覆盖技能清单、入口链接、安装、ZIP 内容与校验值。离线回归使用本地或合成数据。实际的机构访问、网页操作、Word/MathType/EndNote 对象和 Linux 目标机行为分别以对应任务中的实测为准。