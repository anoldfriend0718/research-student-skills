# 学生科研常用 Skills

[下载独立 ZIP](packages/) · [安装与调用](#选择与安装) · [远程工作站接入](#远程工作站接入) · [运行依赖](#运行依赖)

## 技能清单

| 我要做什么 | 点击查看对应技能 |
| --- | --- |
| 写论文、整理资料 | [工程论文写作](skills/xuqh-engineering-paper-writing/SKILL.md) · [对比修订稿](skills/manuscript-revision-diff/SKILL.md) · [整理知识库](skills/researchwiki-steward/SKILL.md) |
| 处理 Word 和引文 | [Word 转 Markdown](skills/word-to-markdown-academic/SKILL.md) · [Markdown 转 Word](skills/markdown-report-to-word/SKILL.md) · [Word 原生修订](skills/word-native-edit/SKILL.md) · [核对 EndNote 引文](skills/endnote-citation-audit/SKILL.md) |
| 查找文献全文 | [按题名或 DOI 查找](skills/literature-fulltext-fetcher/SKILL.md) · [知网](skills/cnki-live-session-pdf-downloader/SKILL.md) · [ScienceDirect 等平台](skills/sciencedirect-live-session-fetcher/SKILL.md) · [出版商与开放获取](skills/nature-downloader/SKILL.md) · [浏览器配套](skills/web-access/SKILL.md) |
| 使用远程工作站 | [桌面与 SSH](skills/tailscale-remote-access/SKILL.md) · [T3 Code](skills/t3-code-environment-setup/SKILL.md) · [Slurm 算例提交与回传](skills/slurm-case-workflow/SKILL.md) |
| 搭建 Linux 环境 | [科研工作站](skills/linux-workstation-setup/SKILL.md) · [Codex CLI](skills/linux-codex-setup/SKILL.md) · [浏览器与桌面](skills/linux-browser-desktop/SKILL.md) |
| 日常协作 | [任务交接](skills/codex-handoff/SKILL.md) · [网页填报](skills/chrome-form-filling/SKILL.md) · [Antigravity](skills/antigravity-operations/SKILL.md) |

<details>
<summary>查看全部 21 项技能的安装名称和用途</summary>

| 安装名称 | 适用任务 |
| --- | --- |
| `xuqh-engineering-paper-writing` | 根据证据组织论文贡献、正文主线、段落及返修 |
| `manuscript-revision-diff` | 将两份 Markdown 的英文修订差异生成逐词 HTML 对照 |
| `researchwiki-steward` | 整理论文卡、证据、术语、知识连接与项目综述 |
| `word-to-markdown-academic` | 从学术 Word 生成带公式、图表、编号的 Markdown 工作副本 |
| `markdown-report-to-word` | 按参考版式将 Markdown 回排为可编辑 Word，检查公式、图表和分页 |
| `word-native-edit` | 在 Word 副本中维护原位审稿标记、修订、公式、编号及原生引文 |
| `endnote-citation-audit` | 从 DOCX 提取待审核论点，用只读 EndNote 导出和本地 PDF 核对引文证据 |
| `literature-fulltext-fetcher` | 按 DOI、题名、网页、队列或已有正文选择全文获取或阅读路线 |
| `cnki-live-session-pdf-downloader` | 在已授权的 Chrome 或 Edge 会话中处理知网 PDF/CAJ 队列 |
| `sciencedirect-live-session-fetcher` | 在已授权的浏览器会话中处理 ScienceDirect、IEEE 等出版社队列 |
| `nature-downloader` | 按出版商 API、OA 与机构授权获取全文 |
| `web-access` | 为机构全文下载提供本地浏览器 CDP 配套能力 |
| `tailscale-remote-access` | 按地点选择桌面与 SSH 入口，配置 Tailscale Serve，检查代理 TUN 和换网卡顿 |
| `t3-code-environment-setup` | 部署 T3 执行端，配置 Provider，接入工作站并验证原线程 |
| `slurm-case-workflow` | 用本人账户从工作站经局域网上传、提交 Slurm 作业和回传选定结果 |
| `linux-workstation-setup` | 判断宿主、容器与图形会话，配置科研 Python 并排查输入与显示 |
| `linux-codex-setup` | 部署或排查 Linux/CentOS 上的 Codex，验证模型调用及工具执行 |
| `linux-browser-desktop` | 复用已授权 Chrome，检查 X11 窗口与配置有限会话守护 |
| `codex-handoff` | 保存当前目标、文件状态、已验证结果和待办事项 |
| `chrome-form-filling` | 按来源材料查询、导出或填写表单，暂存后刷新核对 |
| `antigravity-operations` | 安装和排查 ACP，零生成查询原生模型、订阅额度与认证 |

`nature` 沿用上游技能命名。全文获取取决于用户的实际访问权限和出版商服务。

</details>

## 远程工作站接入

| 任务 | 校内 | 校外或手机热点 |
| --- | --- | --- |
| 远程桌面 | [RustDesk 选「校内」](skills/tailscale-remote-access/references/setup.md#校内桌面) | [ToDesk，备用 RustDesk 选「Tailscale」](skills/tailscale-remote-access/references/setup.md#校外桌面) |
| 终端和文件 | [校园网 SSH](skills/tailscale-remote-access/references/setup.md#终端与文件) | [系统版 Tailscale + SSH](skills/tailscale-remote-access/references/setup.md#接入系统版-tailscale) |
| T3 Code | [Tailscale Serve](skills/tailscale-remote-access/references/serve.md#学生接入已有工作站) | [Tailscale Serve，复用原环境](skills/tailscale-remote-access/references/serve.md#学生接入已有工作站) |

[工作站互传](skills/tailscale-remote-access/references/setup.md#工作站互传) · [新工作站配置 Serve](skills/tailscale-remote-access/references/serve.md#管理员先确认后端) · [换网卡顿与代理 TUN 排查](skills/tailscale-remote-access/references/tun.md)

<details>
<summary>第一次连接工作站时，下载哪些技能、怎样提问？</summary>

先向管理员确认设备名、本人账号、授权入口和项目目录。登录确认、设备码和配对链接只在本人受信任的客户端中使用。

- 桌面、SSH 或网络排障下载 [tailscale-remote-access](packages/tailscale-remote-access-v0.4.0.zip)。
- 使用 T3 Code 再下载 [t3-code-environment-setup](packages/t3-code-environment-setup-v0.4.0.zip)。

已克隆仓库的同学也可在仓库根目录安装这两项。核对第一行预览的目标后再执行第二行。

```text
python install.py --agent codex --only tailscale-remote-access t3-code-environment-setup --dry-run
python install.py --agent codex --only tailscale-remote-access t3-code-environment-setup
```

安装后可这样提问。

- `$tailscale-remote-access 我在校内用 Windows 连 Linux 桌面，请检查校内入口并验证画面。`
- `$tailscale-remote-access 换热点后很卡，先只读检查系统网卡、代理 TUN 和实际路径。`
- `$t3-code-environment-setup 我拿到了 Serve 地址，请接入已有环境，核对项目目录并找回原线程。`

</details>

## 选择与安装

1. 在[技能清单](#技能清单)中点开所需技能，查看文件顶部的 `name`。从 [packages](packages/) 下载同名 ZIP，对照 [SHA-256 清单](packages/SHA256SUMS.txt)核验。配套技能按需另取。
2. 解压后将同名目录放入 Codex 的 `~/.agents/skills/` 或 Claude Code 的 `~/.claude/skills/`。打开该目录应直接看到 `SKILL.md`。已有同名技能时先核对来源，避免重复安装。
3. 重新加载技能列表。在 Codex 中输入 `$技能名` 和任务，例如 `$manuscript-revision-diff 对比两版论文，标出逐句改动`。

<details>
<summary>使用 Git 和 Python 3.11+ 批量安装、预览或更新</summary>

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

Claude Code 将 `--agent codex` 换成 `--agent claude`。可用 `--destination PATH` 指定目标目录。

安装器在写入前扫描目标目录。Codex 模式还默认检查 `~/.agents/skills/` 和 `~/.codex/skills/`，其他发现目录可重复传入 `--scan-root PATH`。它以 `SKILL.md` 的 frontmatter `name` 判重，已有副本即使位于不同根目录或使用不同文件夹名，仍会阻止整批安装。目标路径占用会单独检查。备份后可用 `--force` 更新原路径的常规目录，跨路径同名冲突仍须先处理。`--dry-run` 执行同样的检查，且不写入目标。`--no-default-scan` 适用于只需检查目标目录及显式发现目录的独立环境。

</details>

## 运行依赖

按使用场景查看 [依赖清单](DEPENDENCIES.json)。[Linux CLI 安装包](packages/linux-codex-setup-v0.4.0.zip) · [Linux 安装说明](skills/linux-codex-setup/README.md)

<details>
<summary>文档、文献、浏览器与 Linux 的运行条件</summary>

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

</details>

<details>
<summary>本地检查与维护命令</summary>

```text
python packages/build_packages.py
python tests/test_package.py
python tests/test_installer_dedup.py
python skills/literature-fulltext-fetcher/scripts/validate_unified_skill.py skills/literature-fulltext-fetcher
python -m unittest discover -s skills/nature-downloader/tests/python
node --test skills/nature-downloader/tests/unit/*.test.mjs
```

包检查覆盖技能清单、入口链接、安装、ZIP 内容与校验值。离线回归使用本地或合成数据。实际的机构访问、网页操作、Word/MathType/EndNote 对象和 Linux 目标机行为分别以对应任务中的实测为准。

</details>

公共包包含 20 项工作流技能和 1 项第三方配套技能。[维护者、上游署名与许可](THIRD_PARTY_NOTICES.md)
