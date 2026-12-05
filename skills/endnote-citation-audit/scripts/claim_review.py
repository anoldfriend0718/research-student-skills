#!/usr/bin/env python3
"""EndNote Citation Audit v3.4: role-aware claim-review gate.

Stage A only: read a chapter DOCX, extract sentence-level claims, infer
chapter domain profile, citation intent and evidence-role needs, and produce a human-review package.
This script does not parse EndNote exports, does not read PDFs, and does not
recommend citations.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{NS}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

K = {
    "para": "段落编号",
    "section": "章节位置",
    "claim": "claim 原文",
    "core": "claim 核心句",
    "type": "claim 类型",
    "intent": "引用意图",
    "auto_intent": "自动引用意图",
    "manual_intent": "人工确认引用意图",
    "evidence_roles": "证据角色需求",
    "next_suggestion": "后续匹配建议",
    "concepts": "检索概念",
    "auto_need": "是否建议外部引用（自动）",
    "no_reason": "不宜外部引用原因",
    "action": "人工操作",
    "manual_need": "人工确认是否需要引用",
    "edited": "人工修改后的 claim",
    "merge_split": "人工合并/拆分说明",
    "note": "人工备注",
    "next": "阶段B处理状态（自动，不需填写）",
}
YES = "是"
NO = "否"
KEEP = "保留"
PAUSE = "暂缓"
PENDING_MATCH = "待匹配"
SKIP_PENDING = "跳过待确认"
DEFAULT_NO_REASON = "自动判断该 claim 可能不需要外部文献，建议人工确认。"


def load_audit_module():
    script_path = Path(__file__).resolve().with_name("audit_chapter.py")
    spec = importlib.util.spec_from_file_location("endnote_audit_chapter", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_domain_profile_module():
    script_path = Path(__file__).resolve().with_name("domain_profile.py")
    spec = importlib.util.spec_from_file_location("endnote_domain_profile", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str] | None = None) -> None:
    if fields is None:
        fields = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            out = row.copy()
            for key, value in out.items():
                if isinstance(value, (list, dict)):
                    out[key] = json.dumps(value, ensure_ascii=False)
            writer.writerow(out)


def add_paragraph(body: ET.Element, text: str, style: str | None = None, bold: bool = False, page_break: bool = False) -> None:
    p = ET.Element(W + "p")
    if style:
        ppr = ET.SubElement(p, W + "pPr")
        ET.SubElement(ppr, W + "pStyle").set(W + "val", style)
    if page_break:
        r_break = ET.SubElement(p, W + "r")
        ET.SubElement(r_break, W + "br").set(W + "type", "page")
    r = ET.SubElement(p, W + "r")
    if bold:
        ET.SubElement(ET.SubElement(r, W + "rPr"), W + "b")
    t = ET.SubElement(r, W + "t")
    t.set(XML_SPACE, "preserve")
    t.text = text
    sect = body.find(W + "sectPr")
    if sect is not None:
        body.insert(list(body).index(sect), p)
    else:
        body.append(p)


def claim_review_docx(source_path: Path, target_path: Path, rows: list[dict[str, Any]]) -> None:
    with zipfile.ZipFile(source_path) as src:
        root = ET.fromstring(src.read("word/document.xml"))
        body = root.find(W + "body")
        if body is None:
            raise RuntimeError("Cannot find DOCX body.")
        add_paragraph(body, "引用 claim 审阅附录（v3.1）", "Heading1", True, True)
        add_paragraph(body, "本附录仅列出候选 claim 供作者审阅；未推荐文献，未读取 PDF，未修改原始正文或 EndNote 字段。人工确认后再进入文献匹配阶段。")
        for row in rows:
            marker = f"{row['claim ID']} | {row[K['type']]} | {K['auto_need']}：{row[K['auto_need']]}"
            add_paragraph(body, marker, "Heading2", True)
            add_paragraph(body, f"{K['section']}：{row[K['section']]}；{K['para']}：{row[K['para']]}")
            add_paragraph(body, f"{K['core']}：{row[K['core']]}")
            add_paragraph(body, f"{K['claim']}：{row[K['claim']]}")
            add_paragraph(body, f"{K['intent']}：{row[K['intent']]}")
            if row.get(K["no_reason"]):
                add_paragraph(body, f"{K['no_reason']}：{row[K['no_reason']]}")
            add_paragraph(body, f"{K['action']}：{row[K['action']]}；{K['manual_need']}：{row[K['manual_need']]}")
        xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                dst.writestr(item, xml if item.filename == "word/document.xml" else src.read(item.filename))


def row_from_claim(claim: dict[str, Any]) -> dict[str, Any]:
    concepts = claim.get("concepts", {}) or {}
    needs = bool(claim.get("needs_external_citation"))
    warning = claim.get("internal_data_warning", "") or ("" if needs else DEFAULT_NO_REASON)
    auto_intent = claim.get("auto_citation_intent") or claim.get("citation_intent", "")
    evidence_roles = claim.get("evidence_role_needs") or "; ".join(claim.get("evidence_roles", []) or [])
    next_suggestion = claim.get("next_matching_suggestion", "")
    return {
        "claim ID": claim.get("claim_id", ""),
        K["para"]: claim.get("paragraph_index", ""),
        K["section"]: claim.get("section", ""),
        K["claim"]: claim.get("claim", ""),
        K["core"]: claim.get("claim_core", ""),
        K["type"]: claim.get("claim_type", ""),
        "claim \u9886\u57df\u5224\u65ad": claim.get("claim_domain", concepts.get("claim_domain", "")),
        K["intent"]: auto_intent,
        K["auto_intent"]: auto_intent,
        K["manual_intent"]: "",
        K["evidence_roles"]: evidence_roles,
        "\u8bc1\u636e\u89d2\u8272\u9700\u6c42\uff0c\u7b80\u5199": evidence_roles,
        K["next_suggestion"]: next_suggestion,
        K["concepts"]: "; ".join(concepts.get("all_terms", [])),
        "phenomenon": "; ".join(concepts.get("phenomenon", [])),
        "entity": "; ".join(concepts.get("entity", [])),
        "relationship": "; ".join(concepts.get("relationship", [])),
        "context": "; ".join(concepts.get("context", [])),
        "boundary": "; ".join(concepts.get("boundary", [])),
        "precise query": "; ".join(concepts.get("precise", [])),
        "synonym query": "; ".join(concepts.get("synonym", [])),
        "broad query": "; ".join(concepts.get("broad", [])),
        "retrieval terms": "; ".join(concepts.get("retrieval_terms", concepts.get("all_terms", []))),
        "\u68c0\u7d22\u6982\u5ff5\u6765\u6e90": concepts.get("concept_sources", ""),
        "\u662f\u5426\u4f7f\u7528 broad fallback": concepts.get("used_broad_fallback", ""),
        "allowed broad terms": "; ".join(concepts.get("allowed_broad_terms", [])),
        "suppressed broad terms": "; ".join(concepts.get("suppressed_broad_terms", [])),
        "\u88ab\u6291\u5236\u7684\u6cdb\u5316\u8bcd": "; ".join(concepts.get("suppressed_terms_hit", [])),
        "\u68c0\u7d22\u6982\u5ff5\u7f6e\u4fe1\u5ea6": concepts.get("concept_confidence", ""),
        "\u672c\u7814\u7a76\u8bbe\u5b9a\u98ce\u9669": claim.get("internal_setting_risk", ""),
        K["auto_need"]: YES if needs else NO,
        K["no_reason"]: warning,
        K["action"]: KEEP if needs else PAUSE,
        K["manual_need"]: "",
        K["edited"]: "",
        K["merge_split"]: "",
        K["note"]: "",
        K["next"]: PENDING_MATCH if needs else SKIP_PENDING,
    }

def build_claim_review(chapter: Path, outdir: Path, segment_chars: int, allow_nonempty: bool) -> None:
    if not chapter.is_file() or chapter.suffix.lower() != ".docx":
        raise SystemExit("[ERROR] --chapter must be an existing .docx")
    if outdir.exists() and any(outdir.iterdir()) and not allow_nonempty:
        raise SystemExit("[ERROR] --outdir is non-empty; choose a new directory or pass --allow-nonempty-outdir")
    outdir.mkdir(parents=True, exist_ok=True)
    audit = load_audit_module()
    domain_module = load_domain_profile_module()
    domain_profile = domain_module.load_or_build_domain_profile(chapter, outdir)
    claims = audit.claims_from_docx(chapter, segment_chars, domain_profile)
    if not claims:
        raise SystemExit("[ERROR] No chapter claims parsed")
    rows = [row_from_claim(claim) for claim in claims]
    fields = list(rows[0].keys())
    claim_fields = ["claim_id", "paragraph_index", "section", "claim", "claim_core", "claim_type", "claim_domain", "citation_intent", "auto_citation_intent", "manual_citation_intent", "final_citation_intent", "evidence_role_needs", "evidence_role_needs_short", "next_matching_suggestion", "needs_external_citation", "internal_data_warning", "internal_setting_risk", "concepts"]
    write_csv(outdir / "claim_segments.csv", claims, claim_fields)
    (outdir / "claim_segments.json").write_text(json.dumps(claims, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(outdir / "claim_review_rows.csv", rows, fields)
    (outdir / "claim_review_rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    review = outdir / f"{chapter.stem}_claim_review_v3_4.docx"
    claim_review_docx(chapter, review, rows)
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "tool": "endnote-citation-audit v3.4 claim-review",
        "readonly_guarantee": "No EndNote export, .enl, .Data, PDF, source DOCX or existing Word citation field was modified. Stage A does not recommend references.",
        "source_files": {"chapter": {"path": str(chapter), "sha256": digest(chapter)}},
        "counts": {
            "claims": len(claims),
            "auto_external_yes": sum(1 for row in rows if row[K["auto_need"]] == YES),
            "auto_external_no": sum(1 for row in rows if row[K["auto_need"]] == NO),
            "internal_or_no_external_claims": sum(1 for claim in claims if not claim.get("needs_external_citation")),
        },
        "outputs": {
            "claim_review_rows_json": str(outdir / "claim_review_rows.json"),
            "claim_review_rows_csv": str(outdir / "claim_review_rows.csv"),
            "claim_segments_csv": str(outdir / "claim_segments.csv"),
            "claim_segments_json": str(outdir / "claim_segments.json"),
            "review_docx": str(review),
            "chapter_domain_profile_json": str(outdir / "chapter_domain_profile.json"),
            "domain_profile_summary_xlsx": str(outdir / "domain_profile_summary.xlsx"),
            "domain_terms_csv": str(outdir / "domain_terms.csv"),
            "suppressed_terms_json": str(outdir / "suppressed_terms.json"),
        },
        "domain_profile": {
            "profile_version": domain_profile.get("profile_version", ""),
            "detected_primary_domains": domain_profile.get("detected_primary_domains", []),
            "detected_secondary_domains": domain_profile.get("detected_secondary_domains", []),
            "domain_confidence": domain_profile.get("domain_confidence", ""),
            "allowed_broad_terms": domain_profile.get("allowed_broad_terms", []),
            "suppressed_broad_terms": domain_profile.get("suppressed_broad_terms", []),
        },
        "manual_gate": {
            "human_action_options": ["保留", "删除", "修改", "合并", "拆分", "补充", "暂缓"],
            "human_citation_options": ["是", "否", "仅背景引用", "暂不确定"],
            "next_step": "After author review, run Stage B match-approved only on rows whose manual action is not delete and whose manual citation need is yes or background-only. The Stage B status column is automatic and does not need manual editing.",
        },
    }
    (outdir / "claim_review_audit.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[OK] Claim-review v3.4 package created:")
    for path in [outdir / "claim_review_rows.json", outdir / "claim_review_rows.csv", outdir / "claim_segments.csv", outdir / "claim_segments.json", outdir / "claim_review_audit.json", review]:
        if path.exists():
            print(f"  {path}")
    print("[NEXT] Build simplified claim_review_table.xlsx with build_workbook.py review, then review/edit the manual columns.")


def main() -> None:
    parser = argparse.ArgumentParser(description="EndNote citation audit v3.4 domain-profile claim-review gate")
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--segment-chars", type=int, default=260)
    parser.add_argument("--allow-nonempty-outdir", action="store_true")
    args = parser.parse_args()
    build_claim_review(Path(args.chapter).resolve(), Path(args.outdir).resolve(), args.segment_chars, args.allow_nonempty_outdir)


if __name__ == "__main__":
    main()
