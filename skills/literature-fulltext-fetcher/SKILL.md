---
name: literature-fulltext-fetcher
description: 为文献全文请求选择公开仓已有的获取流程。适用于知网 PDF/CAJ 队列、ScienceDirect/IEEE 等出版社浏览器会话、按 DOI 或确切题名获取全文，以及判断现有全文是否应直接进入阅读或翻译。
---

# 文献全文获取路由

先检查 URL、DOI、题名、本地目录、队列文件和用户意图。按[路由表](references/routing-matrix.md)选择流程，或运行 [分类脚本](scripts/route_literature_request.py) 查看 JSON 中的 `workflow`、`delegate_skill` 和 `next_reference`。

- 知网队列与已授权的知网页面使用 `$cnki-live-session-pdf-downloader`，见[中文流程](references/workflow.zh-CN.md)。
- 支持的出版社页面使用 `$sciencedirect-live-session-fetcher`，见[英文流程](references/workflow.md)。公开仓的安装目录与技能名一致。
- 已有 DOI、确切题名、PMID 或开放全文入口时，获取全文使用 `$nature-downloader`。只有主题关键词时，先检索并确认文献身份，再交给下载技能。
- 已有 PDF、HTML 或正文且要求精读、翻译或中英对照时，按用户指定范围直接读取已有材料。尚缺全文且已提供 DOI 或公开入口时，先获取并核验正文，再阅读。
- 无法确定目标来源或动作时，按最相关的候选流程澄清。

使用用户已授权的访问方式。登录、验证码和机构权限确认由用户处理。浏览器队列先处理一条，核验落盘文件及 PDF/CAJ/KDH 文件头后再扩大。仅定位题录或链接时，记录实际状态。

## 命令示例

```text
python scripts/route_literature_request.py --input-dir data/cnki_downloads
python scripts/route_literature_request.py --url https://www.sciencedirect.com/science/article/pii/...
python scripts/route_literature_request.py --query "download full text for 10.1038/example"
python scripts/route_literature_request.py --query "精读并翻译 papers/article.pdf"
python scripts/validate_unified_skill.py .
```

故障和验收分别见[排障](references/troubleshooting.md)与[离线测试](references/testing.md)。
