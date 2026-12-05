#!/usr/bin/env python3
"""Classify a literature full-text request into a delegated workflow."""
from __future__ import annotations

import argparse
import json
import pathlib
import re
from urllib.parse import urlparse

WORKFLOWS = {
    "cnki-live-session": {
        "delegate_skill": "cnki-live-session-pdf-downloader",
        "next_reference": "references/workflow.zh-CN.md",
    },
    "publisher-live-session": {
        "delegate_skill": "sciencedirect-live-session-fetcher",
        "next_reference": "references/workflow.md",
    },
    "academic-metadata-fulltext": {
        "delegate_skill": "nature-downloader",
        "next_reference": "references/workflow.md",
    },
    "reader-postprocess": {
        "delegate_skill": None,
        "next_reference": "references/workflow.md",
    },
    "manual-clarification": {
        "delegate_skill": None,
        "next_reference": "references/routing-matrix.md",
    },
}

PUBLISHER_HOST_KEYWORDS = [
    "sciencedirect.com",
    "elsevier.com",
    "ieeexplore.ieee.org",
    "ieee.org",
    "wiley.com",
    "onlinelibrary.wiley.com",
    "springer.com",
    "link.springer.com",
    "tandfonline.com",
    "acs.org",
    "mdpi.com",
    "frontiersin.org",
    "sagepub.com",
    "oup.com",
    "academic.oup.com",
    "cambridge.org",
    "rsc.org",
    "aip.org",
]

CNKI_HOST_KEYWORDS = ["cnki.net"]
PUBLIC_FULLTEXT_HOSTS = ["arxiv.org", "ncbi.nlm.nih.gov"]
RESEARCH_PUBLISHER_HOSTS = ["nature.com", "science.org", "cell.com"]
READING_TERMS = ["translate", "translation", "read", "reader", "bilingual", "精读", "阅读", "翻译", "中英", "对照", "全文解读", "论文翻译"]
CNKI_TERMS = ["cnki", "知网", "caj"]
PUBLISHER_TERMS = ["sciencedirect", "elsevier", "ieee", "wiley", "springer", "taylor & francis", "acs", "mdpi", "frontiers", "sage", "cambridge", "rsc", "aip"]
ACADEMIC_TERMS = ["nature", "science", "cell", "doi", "arxiv", "pmc", "pubmed", "full text", "全文", "metadata", "citation", "ris", "bibtex", "文献检索", "查文献"]
DOWNLOAD_TERMS = ["download", "fetch", "下载", "保存"]
SESSION_TERMS = ["browser session", "live browser", "已登录", "浏览器会话", "机构权限"]
LOCAL_ARTIFACT = re.compile(r"(?<![\w.])[^\s<>]+\.(?:pdf|html?|txt)(?![\w.])", re.I)
DOI_RE = re.compile(r"\b10\.\d{4,9}/\S+", re.I)


def make_result(workflow: str, confidence: float, reason: str) -> dict:
    meta = WORKFLOWS[workflow]
    return {
        "workflow": workflow,
        "delegate_skill": meta["delegate_skill"],
        "confidence": confidence,
        "reason": reason,
        "next_reference": meta["next_reference"],
    }


def has_any(text: str, terms: list[str]) -> bool:
    lower = text.casefold()
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lower)
        if term.isascii() else term in lower
        for term in terms
    )


def host_matches(host: str, domains: list[str]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def classify_input_dir(input_dir: str | None, query: str) -> dict | None:
    if not input_dir:
        return None
    path = pathlib.Path(input_dir)
    if not path.is_dir():
        return None
    if all((path / name).is_file() for name in ("download_queue.tsv", "cnki_link_audit.tsv")):
        return make_result("cnki-live-session", 0.98, "input directory contains both CNKI queue files")
    if not has_any(query, DOWNLOAD_TERMS) and any(
        child.is_file() and child.suffix.lower() == ".pdf" for child in path.iterdir()
    ):
        return make_result("reader-postprocess", 0.70, "input directory contains local PDF files")
    return None


def classify_url(url: str, query: str) -> dict | None:
    parsed = urlparse(url if "://" in url else "https://" + url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host_matches(host, CNKI_HOST_KEYWORDS):
        return make_result("cnki-live-session", 0.97, "CNKI host detected")
    if host_matches(host, PUBLIC_FULLTEXT_HOSTS + RESEARCH_PUBLISHER_HOSTS + ["doi.org"]):
        return make_result("academic-metadata-fulltext", 0.93, "scholarly full-text or metadata host detected")
    if host_matches(host, PUBLISHER_HOST_KEYWORDS):
        if (has_any(query, READING_TERMS) or has_any(query, ["metadata", "citation", "bibtex", "题录"])) and not has_any(query, DOWNLOAD_TERMS + SESSION_TERMS):
            return make_result("academic-metadata-fulltext", 0.85, "resolve the article identity and obtain full text only if needed")
        return make_result("publisher-live-session", 0.90, "supported publisher URL detected")
    return None


def classify_query(query: str) -> dict | None:
    if has_any(query, CNKI_TERMS):
        return make_result("cnki-live-session", 0.90, "CNKI source indicated by query")
    if has_any(query, PUBLISHER_TERMS) and has_any(query, SESSION_TERMS):
        return make_result("publisher-live-session", 0.86, "publisher name with live browser intent")
    if DOI_RE.search(query) or has_any(query, ["arxiv", "pmc", "pmid", "pubmed central"]):
        return make_result("academic-metadata-fulltext", 0.90, "scholarly identifier detected")
    if has_any(query, PUBLISHER_TERMS) and has_any(query, DOWNLOAD_TERMS):
        return make_result("publisher-live-session", 0.80, "named publisher with download intent; check article identity and session authorization")
    if has_any(query, ACADEMIC_TERMS + ["paper title", "exact title", "keyword", "keywords", "题名", "标题", "关键词"]):
        return make_result("academic-metadata-fulltext", 0.70, "identify the requested paper before full-text acquisition")
    return None


def classify(args: argparse.Namespace) -> dict:
    result = classify_input_dir(args.input_dir, args.query)
    if result:
        return result
    local_query = re.sub(r"https?://\S+", "", args.query, flags=re.I)
    if has_any(local_query, READING_TERMS) and (
        LOCAL_ARTIFACT.search(local_query) or has_any(local_query, ["pasted text", "supplied text", "粘贴的正文", "所附正文"])
    ):
        return make_result("reader-postprocess", 0.94, "available local artifact with reading or translation intent")
    if args.url:
        result = classify_url(args.url, args.query)
        if result:
            return result
    result = classify_query(args.query)
    if result:
        return result
    return make_result("manual-clarification", 0.30, "insufficient source or intent information")


def main() -> int:
    parser = argparse.ArgumentParser(description="Route a literature full-text request to the correct workflow.")
    parser.add_argument("--url", default="", help="Article, DOI resolver, CNKI, publisher, arXiv, or PMC URL")
    parser.add_argument("--input-dir", default="", help="Local directory to inspect for queue files or PDFs")
    parser.add_argument("--query", default="", help="Natural-language request, DOI, title, or local file hint")
    args = parser.parse_args()
    result = classify(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
