#!/usr/bin/env python3
"""EndNote Citation Audit v3.4 Stage 0: chapter domain profile.

This script is local and read-only with respect to the manuscript. It reads a
chapter DOCX, builds a reusable domain profile for claim-review and matching,
and writes only derived audit files into the selected output directory.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from docx import Document
except ImportError as exc:
    raise SystemExit("python-docx is required; install it in the Python environment used for this skill.") from exc

PROFILE_VERSION = "v3.4-domain-profile-public-001"

SIMULATION_GATED_TERMS = [
    "field-scale simulation", "grid refinement", "grid model", "upscaling",
]

TERM_ALIASES: dict[str, dict[str, Any]] = {
    "heat transfer": {"category": "mechanism", "aliases": ["传热", "换热", "heat transfer"]},
    "thermal resistance": {"category": "parameter", "aliases": ["热阻", "thermal resistance"]},
    "phase change": {"category": "mechanism", "aliases": ["相变", "phase change"]},
    "porous media": {"category": "entity", "aliases": ["多孔介质", "孔隙介质", "porous media", "porous medium"]},
    "reaction kinetics": {"category": "model", "aliases": ["反应动力学", "动力学参数", "reaction kinetics", "kinetic parameters"]},
    "DSC": {"category": "experiment", "aliases": ["DSC", "差示扫描量热", "differential scanning calorimetry"]},
    "numerical simulation": {"category": "simulation", "aliases": ["数值模拟", "numerical simulation"]},
    "finite volume method": {"category": "method", "aliases": ["有限体积法", "finite volume method", "finite-volume method"]},
    "reactive transport simulation": {"category": "simulation", "aliases": ["反应输运模拟", "reactive transport simulation"]},
    "field-scale simulation": {"category": "simulation", "aliases": ["现场尺度模拟", "场尺度模拟", "field-scale simulation", "field scale simulation"]},
    "grid refinement": {"category": "method", "aliases": ["网格加密", "网格细化", "grid refinement", "mesh refinement"]},
    "grid model": {"category": "simulation", "aliases": ["网格模型", "grid model"]},
    "upscaling": {"category": "engineering", "aliases": ["尺度放大", "upscaling", "scale-up", "scale up"]},
    "uncertainty analysis": {"category": "method", "aliases": ["不确定度分析", "不确定性分析", "uncertainty analysis", "uncertainty propagation"]},
    "model validation": {"category": "method", "aliases": ["模型验证", "基准对比", "model validation", "benchmark"]},
    "parameter source": {"category": "parameter", "aliases": ["参数来源", "物性数据", "边界条件", "parameter source", "property data", "boundary condition"]},
}

DOMAIN_RULES: dict[str, dict[str, Any]] = {
    "thermal_transport": {
        "terms": ["heat transfer", "thermal resistance", "phase change", "DSC"],
        "allowed": ["heat transfer", "thermal resistance", "phase change", "thermal conductivity", "DSC"],
    },
    "reaction_and_transport": {
        "terms": ["reaction kinetics", "porous media", "reactive transport simulation"],
        "allowed": ["reaction kinetics", "porous media", "reactive transport simulation", "transport properties"],
    },
    "numerical_modeling": {
        "terms": ["numerical simulation", "finite volume method", "reactive transport simulation", "grid refinement", "grid model"],
        "allowed": ["numerical simulation", "finite volume method", "reactive transport simulation", "governing equations", "grid refinement", "grid model"],
    },
    "field_scale_engineering": {
        "terms": ["field-scale simulation", "upscaling"],
        "allowed": ["field-scale simulation", "field-scale model", "scale-up", "upscaling", "engineering application"],
    },
    "parameter_or_property_source": {
        "terms": ["parameter source"],
        "allowed": ["parameter source", "property data", "boundary condition", "operating condition"],
    },
    "validation_or_comparison": {
        "terms": ["model validation", "uncertainty analysis"],
        "allowed": ["validation", "benchmark", "comparison", "uncertainty analysis"],
    },
    "internal_study_settings": {
        "terms": [],
        "allowed": [],
    },
}

INTERNAL_SETTING_MARKERS = [
    "本章", "本研究", "本文", "本实验", "本模型", "本节", "取值范围", "具体实验条件", "样品编号",
    "表", "图", "配方", "设定", "方案", "模型参数",
]

REFERENCE_HEADINGS = {"参考文献", "references", "bibliography", "literature cited"}


def clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def norm(value: str | None) -> str:
    return unicodedata.normalize("NFKC", value or "").lower()


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def alias_hit(text: str, alias: str) -> bool:
    ctext = re.sub(r"\s+", "", text)
    ntext = norm(text).replace("-", " ")
    alias_norm = norm(alias).replace("-", " ")
    if re.search(r"[\u4e00-\u9fff]", alias):
        return re.sub(r"\s+", "", alias) in ctext
    if " " in alias_norm:
        return alias_norm in ntext
    return bool(re.search(rf"\b{re.escape(alias_norm)}\b", ntext))


def is_reference_heading(text: str) -> bool:
    stripped = clean(text).strip("：: ").lower()
    return stripped in REFERENCE_HEADINGS


def is_reference_entry(text: str) -> bool:
    value = clean(text)
    if re.match(r"^\s*\[\d+\]\s+", value):
        return True
    if re.match(r"^\s*\d+\.\s+.+\b(19|20)\d{2}\b", value):
        return True
    if re.search(r"\bdoi\s*[:：]\s*10\.\d{4,9}/", value, flags=re.I):
        return True
    return False


def read_docx_units(path: Path) -> list[dict[str, str]]:
    doc = Document(path)
    units: list[dict[str, str]] = []
    in_references = False
    for idx, paragraph in enumerate(doc.paragraphs, 1):
        text = clean(paragraph.text)
        if not text:
            continue
        if is_reference_heading(text):
            in_references = True
            continue
        if in_references or is_reference_entry(text):
            continue
        style = paragraph.style.name if paragraph.style else ""
        kind = "heading" if style.lower().startswith("heading") or style.startswith("标题") else "paragraph"
        if re.match(r"^(图|表)\s*\d", text):
            kind = "caption"
        units.append({"index": str(idx), "kind": kind, "text": text})
    for t_idx, table in enumerate(doc.tables, 1):
        rows = []
        for row in table.rows[:3]:
            cells = [clean(cell.text) for cell in row.cells if clean(cell.text)]
            if cells:
                rows.append(" | ".join(cells))
        if rows:
            units.append({"index": f"T{t_idx}", "kind": "table", "text": " ".join(rows)})
    return units


def detect_terms(text: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for term, meta in TERM_ALIASES.items():
        hits = [alias for alias in meta["aliases"] if alias_hit(text, alias)]
        if hits and term not in seen:
            found.append({"term": term, "category": meta["category"], "aliases": hits})
            seen.add(term)
    return found


def build_domain_profile(chapter: Path, outdir: Path | None = None) -> dict[str, Any]:
    chapter = Path(chapter).resolve()
    if not chapter.is_file() or chapter.suffix.lower() != ".docx":
        raise SystemExit("[ERROR] --chapter must be an existing .docx")
    units = read_docx_units(chapter)
    full_text = "\n".join(unit["text"] for unit in units)
    title = next((unit["text"] for unit in units if unit["kind"] == "heading"), chapter.stem)

    term_counter: Counter[str] = Counter()
    term_categories: dict[str, str] = {}
    term_examples: dict[str, str] = {}
    section_counter: Counter[str] = Counter()
    for unit in units:
        weight = 2 if unit["kind"] == "heading" else 1
        for hit in detect_terms(unit["text"]):
            term_counter[hit["term"]] += weight
            term_categories[hit["term"]] = hit["category"]
            term_examples.setdefault(hit["term"], unit["text"][:180])
            section_counter[unit["kind"]] += 1

    domain_scores: Counter[str] = Counter()
    for domain, rule in DOMAIN_RULES.items():
        for term in rule.get("terms", []):
            domain_scores[domain] += term_counter.get(term, 0)
    if any(marker in full_text for marker in INTERNAL_SETTING_MARKERS):
        domain_scores["internal_study_settings"] += 1

    positive_domains = [(domain, score) for domain, score in domain_scores.most_common() if score > 0]
    primary = [domain for domain, _ in positive_domains[:3]]
    secondary = [domain for domain, _ in positive_domains[3:8]]
    if not primary:
        primary = ["unclassified"]

    allowed: list[str] = []
    for domain in primary + secondary:
        allowed.extend(DOMAIN_RULES.get(domain, {}).get("allowed", []))
    for term, count in term_counter.most_common():
        if count > 0:
            allowed.append(term)
    allowed = list(dict.fromkeys(allowed))

    simulation_domains = {"numerical_modeling", "field_scale_engineering"}
    has_simulation_context = any(domain in primary + secondary for domain in simulation_domains)
    suppressed = [] if has_simulation_context else SIMULATION_GATED_TERMS.copy()
    suppressed = [term for term in suppressed if term not in allowed or term in SIMULATION_GATED_TERMS]

    confidence = "高" if sum(domain_scores.values()) >= 8 else ("中" if sum(domain_scores.values()) >= 3 else "低")
    warnings: list[str] = []
    if suppressed:
        warnings.append("未识别到模拟语境。只有论断明确提及时才使用相应的模拟检索词。")
    if "internal_study_settings" in primary + secondary:
        warnings.append("章节含本研究设定、表格参数或实验条件描述；Stage A 应提示人工判断是否需要外部引用。")

    terms_rows = []
    for term, count in term_counter.most_common():
        terms_rows.append({
            "term": term,
            "count": count,
            "category": term_categories.get(term, ""),
            "example": term_examples.get(term, ""),
        })

    stat = chapter.stat()
    profile = {
        "profile_version": PROFILE_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "chapter_title": title,
        "source_docx": {
            "path": str(chapter),
            "size": stat.st_size,
            "mtime": stat.st_mtime,
            "sha256": digest(chapter),
        },
        "detected_primary_domains": primary,
        "detected_secondary_domains": secondary,
        "domain_confidence": confidence,
        "domain_scores": dict(domain_scores),
        "core_terms": [row["term"] for row in terms_rows if row["category"] in {"entity", "mechanism"}][:20],
        "method_terms": [row["term"] for row in terms_rows if row["category"] in {"experiment", "method"}][:20],
        "material_or_object_terms": [row["term"] for row in terms_rows if row["category"] == "entity"][:20],
        "condition_or_parameter_terms": [row["term"] for row in terms_rows if row["category"] == "parameter"][:20],
        "model_or_theory_terms": [row["term"] for row in terms_rows if row["category"] in {"model", "simulation"}][:20],
        "experiment_or_measurement_terms": [row["term"] for row in terms_rows if row["category"] in {"experiment", "analysis"}][:20],
        "scale_or_engineering_terms": [row["term"] for row in terms_rows if row["category"] == "engineering"][:20],
        "allowed_broad_terms": allowed[:40],
        "suppressed_broad_terms": list(dict.fromkeys(suppressed)),
        "domain_gate_rules": {
            "simulation_terms_require_explicit_claim_hit": SIMULATION_GATED_TERMS,
            "require_simulation_context": True,
            "separate_numerical_from_field_scale_simulation": True,
        },
        "warnings": warnings,
        "term_rows": terms_rows,
        "paragraph_units": len([unit for unit in units if unit["kind"] == "paragraph"]),
        "heading_units": len([unit for unit in units if unit["kind"] == "heading"]),
        "caption_units": len([unit for unit in units if unit["kind"] == "caption"]),
        "table_units": len([unit for unit in units if unit["kind"] == "table"]),
    }
    if outdir is not None:
        write_profile_outputs(profile, Path(outdir))
    return profile


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_profile_outputs(profile: dict[str, Any], outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "chapter_domain_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(outdir / "domain_terms.csv", profile.get("term_rows", []), ["term", "count", "category", "example"])
    (outdir / "suppressed_terms.json").write_text(json.dumps({
        "profile_version": profile.get("profile_version"),
        "suppressed_broad_terms": profile.get("suppressed_broad_terms", []),
        "domain_gate_rules": profile.get("domain_gate_rules", {}),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = Workbook()
        ws = wb.active
        ws.title = "domain_profile"
        rows = [
            ("profile_version", profile.get("profile_version", "")),
            ("chapter_title", profile.get("chapter_title", "")),
            ("detected_primary_domains", "; ".join(profile.get("detected_primary_domains", []))),
            ("detected_secondary_domains", "; ".join(profile.get("detected_secondary_domains", []))),
            ("domain_confidence", profile.get("domain_confidence", "")),
            ("allowed_broad_terms", "; ".join(profile.get("allowed_broad_terms", []))),
            ("suppressed_broad_terms", "; ".join(profile.get("suppressed_broad_terms", []))),
            ("warnings", "; ".join(profile.get("warnings", []))),
        ]
        ws.append(["field", "value"])
        for row in rows:
            ws.append(row)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
        ws.column_dimensions["A"].width = 30
        ws.column_dimensions["B"].width = 120
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        terms = wb.create_sheet("domain_terms")
        terms.append(["term", "count", "category", "example"])
        for row in profile.get("term_rows", []):
            terms.append([row.get("term", ""), row.get("count", ""), row.get("category", ""), row.get("example", "")])
        terms.column_dimensions["A"].width = 34
        terms.column_dimensions["B"].width = 10
        terms.column_dimensions["C"].width = 18
        terms.column_dimensions["D"].width = 90
        wb.save(outdir / "domain_profile_summary.xlsx")
    except Exception as exc:
        (outdir / "domain_profile_summary.xlsx.skipped.txt").write_text(f"Could not write XLSX summary: {exc}\n", encoding="utf-8")


def profile_is_current(profile: dict[str, Any], chapter: Path) -> bool:
    source = profile.get("source_docx", {})
    if profile.get("profile_version") != PROFILE_VERSION:
        return False
    try:
        stat = chapter.stat()
    except OSError:
        return False
    return (
        source.get("path") == str(chapter.resolve())
        and int(source.get("size", -1)) == int(stat.st_size)
        and source.get("sha256") == digest(chapter)
    )


def load_or_build_domain_profile(chapter: Path, outdir: Path, force: bool = False) -> dict[str, Any]:
    profile_path = outdir / "chapter_domain_profile.json"
    if not force and profile_path.is_file():
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            if profile_is_current(profile, chapter):
                return profile
        except Exception:
            pass
    return build_domain_profile(chapter, outdir)


def main() -> None:
    parser = argparse.ArgumentParser(description="EndNote citation audit v3.4 Stage 0 domain profile")
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    profile = load_or_build_domain_profile(Path(args.chapter).resolve(), Path(args.outdir).resolve(), args.force)
    print("[OK] Domain profile created:")
    print(f"  primary: {'; '.join(profile.get('detected_primary_domains', []))}")
    print(f"  secondary: {'; '.join(profile.get('detected_secondary_domains', []))}")
    print(f"  allowed: {'; '.join(profile.get('allowed_broad_terms', [])[:12])}")
    print(f"  suppressed: {'; '.join(profile.get('suppressed_broad_terms', []))}")


if __name__ == "__main__":
    main()
