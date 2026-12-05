#!/usr/bin/env python3
"""EndNote Citation Audit v3.2: approved-claim, passage-grounded citation screening.

This script is intentionally local and read-only. It reads a chapter DOCX, an
EndNote XML/RIS export, and local PDF attachments, then writes review artifacts
into a new output directory. In match-approved mode it reads the v3.1
claim-review workbook/JSON and matches only author-approved claims. It never writes to .enl, .Data, the source DOCX, or
existing Word EndNote fields.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import re
import sqlite3
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from xml.etree import ElementTree as ET

try:
    from docx import Document
except ImportError as exc:
    raise SystemExit("python-docx is required; install it in the Python environment used for this skill.") from exc
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{NS}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

DOMAIN_CONCEPTS: list[dict[str, Any]] = [
    {"term": "heat transfer", "category": "mechanism", "aliases": ["传热", "换热", "heat transfer"]},
    {"term": "thermal resistance", "category": "parameter", "aliases": ["热阻", "thermal resistance", "contact resistance"]},
    {"term": "phase change", "category": "mechanism", "aliases": ["相变", "phase change"]},
    {"term": "porous media", "category": "entity", "aliases": ["孔隙介质", "多孔介质", "porous media", "porous medium"]},
    {"term": "reaction kinetics", "category": "mechanism", "aliases": ["反应动力学", "动力学参数", "reaction kinetics", "kinetic model", "kinetic parameters"]},
    {"term": "DSC", "category": "method", "aliases": ["DSC", "差示扫描量热", "differential scanning calorimetry"]},
    {"term": "numerical simulation", "category": "method", "aliases": ["数值模拟", "numerical simulation"]},
    {"term": "reactive transport simulation", "category": "method", "aliases": ["反应输运模拟", "reactive transport simulation"]},
    {"term": "finite volume method", "category": "method", "aliases": ["有限体积法", "finite volume", "finite-volume"]},
    {"term": "field-scale simulation", "category": "context", "aliases": ["现场尺度模拟", "场尺度模拟", "field-scale simulation", "field scale simulation"]},
    {"term": "grid refinement", "category": "method", "aliases": ["网格加密", "网格细化", "grid refinement", "mesh refinement"]},
    {"term": "upscaling", "category": "context", "aliases": ["尺度放大", "upscaling", "scale-up", "scale up"]},
    {"term": "model validation", "category": "method", "aliases": ["模型验证", "基准对比", "model validation", "benchmark"]},
    {"term": "uncertainty analysis", "category": "method", "aliases": ["不确定度分析", "不确定性分析", "uncertainty analysis", "uncertainty propagation"]},
]

RELATIONSHIP_HINTS = [("降低", "decreases/reduces"), ("提高", "increases/improves"), ("改善", "improves"), ("诱导", "induces"), ("维持", "maintains"), ("控制", "controls"), ("决定", "determines"), ("评价", "evaluates"), ("嵌入", "embeds"), ("建立", "establishes"), ("对比", "compares"), ("敏感性", "sensitivity"), ("影响", "affects"), ("消耗", "consumes"), ("释放", "releases")]
BROAD_TERMS = {
    "heat transfer": ["thermal transport"],
    "thermal resistance": ["contact resistance"],
    "reaction kinetics": ["kinetic parameters", "kinetic rate law"],
    "numerical simulation": ["governing equations", "model validation"],
    "finite volume method": ["spatial discretization"],
    "model validation": ["benchmark", "experimental comparison"],
}
STOPWORDS = {"the", "and", "for", "with", "from", "that", "this", "these", "those", "are", "was", "were", "into", "using", "used", "study", "studies", "analysis", "model", "models", "method", "methods", "paper", "process", "processes", "result", "results", "based", "between", "during", "through", "group"}
INTERNAL_DATA_PATTERNS = [
    r"本章|本研究|本文|本实验|本模型|样品编号",
    r"(?:表|图)\s*\d",
    r"\b(?:this|our)\s+(?:study|model|experiment|dataset|work)\b",
]
SECTION_PATTERNS = [("参考文献", [r"^\s*references\s*$", r"^\s*literature cited\s*$", r"^\s*bibliography\s*$"]), ("摘要", [r"\babstract\b", r"summary"]), ("引言", [r"\bintroduction\b", r"background"]), ("方法", [r"\bmethod", r"\bexperimental", r"\bmaterials", r"\bmodel", r"\bsimulation", r"procedure"]), ("结果", [r"\bresults?\b", r"discussion", r"observations"]), ("结论", [r"\bconclusions?\b", r"summary and conclusions", r"concluding"])]


PROFILE_VERSION = "v3.4-domain-profile-public-001"
QUERY_SCHEMA_VERSION = "v3.4-domain-gated-query-public-001"
READING_VERSION = "v3.4-role-reading-public-001"
ASSESSMENT_VERSION = "v3.4-role-assessment-public-001"
ROLE_SCHEMA_VERSION = "v3.4-evidence-role-schema-001"

REVIEW_COL = {
    "claim_id": "claim ID",
    "original_claim": "claim \u539f\u6587",
    "core": "claim \u6838\u5fc3\u53e5",
    "type": "claim \u7c7b\u578b",
    "action": "\u4eba\u5de5\u64cd\u4f5c",
    "manual_need": "\u4eba\u5de5\u786e\u8ba4\u662f\u5426\u9700\u8981\u5f15\u7528",
    "edited_claim": "\u4eba\u5de5\u4fee\u6539\u540e\u7684 claim",
    "merge_split": "\u4eba\u5de5\u5408\u5e76/\u62c6\u5206\u8bf4\u660e",
    "note": "\u4eba\u5de5\u5907\u6ce8",
    "auto_intent": "\u81ea\u52a8\u5f15\u7528\u610f\u56fe",
    "manual_intent": "\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe",
    "evidence_roles": "\u8bc1\u636e\u89d2\u8272\u9700\u6c42",
    "next_suggestion": "\u540e\u7eed\u5339\u914d\u5efa\u8bae",
}


def clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def norm(value: str | None) -> str:
    value = unicodedata.normalize("NFKC", value or "").lower()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", value).strip()


def compact(value: str | None) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "").lower())


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()



def english_tokens(value: str | None) -> list[str]:
    n = norm(value)
    return [t for t in re.findall(r"[a-z][a-z0-9-]{2,}", n) if t not in STOPWORDS]


INDEX_STOPWORDS = {"the", "and", "for", "with", "from", "that", "this", "these", "those", "are", "was", "were", "into", "using", "used", "study", "studies", "analysis", "paper", "process", "processes", "result", "results", "based", "between", "during", "through", "than", "then", "also", "have", "has", "had", "can", "may"}


def index_tokens(value: str | None) -> list[str]:
    """Tokenize passage text for local SQLite retrieval without dropping domain words."""
    n = norm(value)
    tokens = [t for t in re.findall(r"[a-z][a-z0-9-]{2,}", n) if t not in INDEX_STOPWORDS]
    return list(dict.fromkeys(tokens))


def tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower()


def texts(record: ET.Element, names: set[str]) -> list[str]:
    result: list[str] = []
    for element in record.iter():
        if tag(element) in names:
            value = clean(" ".join(element.itertext()))
            if value and value not in result:
                result.append(value)
    return result


def one(record: ET.Element, names: set[str]) -> str:
    return next(iter(texts(record, names)), "")


def find_doi(value: str) -> str:
    match = re.search(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", value.lower())
    return match.group(0).rstrip(".,;)") if match else ""


def internal_pdf_url_to_text(value: str) -> str:
    low = value.lower()
    if low.startswith("internal-pdf://"):
        return unquote(value[len("internal-pdf://"):]).replace("/", "\\")
    if low.startswith("file://"):
        return unquote(value[len("file://"):])
    return value


def database_pdf_roots(xml_path: Path) -> list[Path]:
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return []
    result: list[Path] = []
    seen: set[str] = set()
    for element in root.iter():
        if tag(element) != "database":
            continue
        database_path = clean(element.attrib.get("path"))
        if not database_path:
            continue
        candidate = Path(database_path).with_suffix(".Data") / "PDF"
        key = str(candidate).lower()
        if candidate.is_dir() and key not in seen:
            result.append(candidate); seen.add(key)
    return result


def normalise_pdf_dir(path: Path) -> Path:
    if path.name.lower().endswith(".data") and (path / "PDF").is_dir():
        return path / "PDF"
    if (path / "PDF").is_dir() and not any(path.glob("*.pdf")):
        return path / "PDF"
    return path


def parse_xml(path: Path) -> list[dict[str, Any]]:
    root = ET.parse(path).getroot(); result: list[dict[str, Any]] = []
    for i, record in enumerate((x for x in root.iter() if tag(x) == "record"), 1):
        title = one(record, {"title"})
        if not title:
            continue
        urls = texts(record, {"url", "related-url"})
        attachments = texts(record, {"file", "pdf"}) + [internal_pdf_url_to_text(url) for url in urls]
        result.append({"record_number": one(record, {"rec-number", "record-number"}) or str(i), "title": title, "authors": texts(record, {"author"}), "year": one(record, {"year"}), "journal": one(record, {"secondary-title", "journal", "periodical"}), "doi": find_doi(" ".join([one(record, {"electronic-resource-num", "doi"}), *urls])), "abstract": one(record, {"abstract"}), "keywords": texts(record, {"keyword"}), "attachments": attachments, "urls": urls, "source_format": "EndNote XML"})
    return result


def parse_ris(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []; current: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        match = re.match(r"^([A-Z0-9]{2})  - (.*)$", line)
        if not match:
            continue
        code, value = match.groups()
        if code == "TY" and current:
            current = {}
        current.setdefault(code, []).append(value.strip())
        if code == "ER":
            title = " ".join(current.get("TI", current.get("T1", []))).strip()
            if title:
                records.append({"record_number": f"RIS-{len(records)+1}", "title": title, "authors": current.get("AU", current.get("A1", [])), "year": " ".join(current.get("PY", current.get("Y1", [])))[:4], "journal": " ".join(current.get("JO", current.get("JF", current.get("T2", [])))), "doi": find_doi(" ".join(current.get("DO", []) + current.get("UR", []))), "abstract": " ".join(current.get("AB", current.get("N2", []))), "keywords": current.get("KW", []), "attachments": [], "urls": current.get("UR", []), "source_format": "RIS"})
            current = {}
    return records


def dedupe(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []; seen: set[str] = set()
    for item in records:
        key = item.get("doi") or f"{norm(item.get('title'))}|{item.get('year')}"
        if key not in seen:
            result.append(item); seen.add(key)
    return result


def split_sentences(text: str) -> list[str]:
    text = clean(text)
    if not text:
        return []
    parts = re.split(r"(?<=[。！？!?；;])\s*", text)
    result = [clean(p) for p in parts if len(clean(p)) >= 8]
    return result or [text]


def claim_blocks_from_paragraph(text: str, max_chars: int) -> list[str]:
    sentences = split_sentences(text); blocks: list[str] = []; buf: list[str] = []
    for sentence in sentences:
        candidate = clean("".join(buf + [sentence]))
        if buf and (len(candidate) > max_chars or len(buf) >= 2):
            blocks.append(clean("".join(buf))); buf = [sentence]
        else:
            buf.append(sentence)
    if buf:
        blocks.append(clean("".join(buf)))
    final: list[str] = []
    for block in blocks:
        if len(block) <= max_chars + 80:
            final.append(block)
        else:
            final.extend([s for s in split_sentences(block) if len(s) >= 12])
    return [x for x in final if len(x) >= 16]


def is_internal_data_claim(text: str) -> bool:
    return any(re.search(pattern, text, flags=re.I) for pattern in INTERNAL_DATA_PATTERNS)


def claim_type(text: str) -> str:
    low = norm(text)
    if is_internal_data_claim(text):
        if re.search(r"表\s*\d|图\s*\d|样品编号|取值范围|网格尺度|\b(?:table|fig(?:ure)?\.?|sample)\s*\d", text, re.I):
            return "不宜外部引用的数据/模型说明"
        return "本研究描述"
    if re.search(r"\d|℃|°c|kpa|mpa|md|%|m\b|km2|温度|压力|速率|时间|浓度|参数", text, re.I):
        return "参数/工况"
    if any(x in text or x in low for x in ["结果", "表明", "增加", "降低", "提高", "改善", "对比"]):
        return "定量结论"
    if any(x in text or x in low for x in ["机制", "机理", "诱导", "导致", "控制", "维持", "氧化反应", "生热", "放热", "消耗", "mechanism", "kinetic"]):
        return "机理"
    if any(x in text or x in low for x in ["模型", "模拟", "方程", "算法", "有限体积", "敏感性", "method", "simulation"]):
        return "方法/模型"
    return "背景"


def detect_concepts(text: str) -> list[dict[str, str]]:
    ctext = compact(text); ntext = norm(text); result: list[dict[str, str]] = []; seen: set[str] = set()
    for item in DOMAIN_CONCEPTS:
        for alias in item["aliases"]:
            alias_norm = norm(alias); alias_compact = compact(alias); hit = False
            if re.search(r"[\u4e00-\u9fff]", alias):
                hit = alias_compact in ctext
            elif " " in alias_norm or "-" in alias_norm:
                hit = alias_norm.replace("-", " ") in ntext.replace("-", " ")
            else:
                hit = bool(re.search(rf"\b{re.escape(alias_norm)}\b", ntext))
            if hit and item["term"] not in seen:
                result.append({"term": item["term"], "category": item["category"]}); seen.add(item["term"]); break
    return result


def detect_relationships(text: str) -> list[str]:
    result: list[str] = []
    for zh, en in RELATIONSHIP_HINTS:
        if zh in text and en not in result:
            result.append(en)
    return result[:5]



def profile_list(profile: dict[str, Any] | None, key: str) -> list[str]:
    if not profile:
        return []
    value = profile.get(key, [])
    if isinstance(value, str):
        return [clean(v) for v in value.split(";") if clean(v)]
    if isinstance(value, list):
        return [clean(str(v)) for v in value if clean(str(v))]
    return []


def term_explicitly_in_text(text: str, term: str) -> bool:
    ntext = norm(text).replace("-", " ")
    t = norm(term).replace("-", " ")
    if not t:
        return False
    if re.search(r"[\u4e00-\u9fff]", term):
        return re.sub(r"\s+", "", term) in re.sub(r"\s+", "", text)
    if " " in t:
        return t in ntext
    return bool(re.search(rf"\b{re.escape(t)}\b", ntext))


def domain_term_allowed(term: str, text: str, profile: dict[str, Any] | None) -> bool:
    suppressed = {norm(t) for t in profile_list(profile, "suppressed_broad_terms")}
    if norm(term) in suppressed and not term_explicitly_in_text(text, term):
        return False
    return True


def filter_terms_by_domain(terms: list[str], text: str, profile: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    kept: list[str] = []
    suppressed_hits: list[str] = []
    for term in terms:
        if domain_term_allowed(term, text, profile):
            if term not in kept:
                kept.append(term)
        elif term not in suppressed_hits:
            suppressed_hits.append(term)
    return kept, suppressed_hits


def claim_domain_from_profile(text: str, concepts: list[dict[str, str]], profile: dict[str, Any] | None) -> str:
    concept_terms = {c.get("term", "") for c in concepts}
    if {"field-scale simulation", "upscaling"} & concept_terms:
        return "field_scale_engineering"
    if {"finite volume method", "grid refinement", "numerical simulation"} & concept_terms:
        return "numerical_modeling"
    if {"heat transfer", "thermal resistance", "phase change", "DSC"} & concept_terms:
        return "thermal_transport"
    domains = profile_list(profile, "detected_primary_domains")
    return "; ".join(domains[:2]) if domains else "未判定"


def domain_profile_broad_terms(text: str, concepts: list[dict[str, str]], profile: dict[str, Any] | None) -> list[str]:
    allowed = profile_list(profile, "allowed_broad_terms")
    if not allowed:
        return []
    concept_terms = {c.get("term", "") for c in concepts}
    selected: list[str] = []
    for term in allowed:
        if term in concept_terms or term_explicitly_in_text(text, term):
            selected.append(term)
    if not selected:
        selected = allowed[:6]
    filtered, _ = filter_terms_by_domain(selected, text, profile)
    return filtered[:8]


def concept_query_terms(concepts: dict[str, Any]) -> list[str]:
    terms = concepts.get("retrieval_terms") or concepts.get("all_terms") or []
    return [str(t) for t in terms if str(t).strip()]


def claim_query_terms(claim: dict[str, Any]) -> list[str]:
    return concept_query_terms(claim.get("concepts", {}) or {})



def load_domain_profile_module():
    script_path = Path(__file__).resolve().with_name("domain_profile.py")
    spec = importlib.util.spec_from_file_location("endnote_domain_profile", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_domain_profile(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_or_build_domain_profile_for_audit(chapter: Path, outdir: Path, review_path_text: str = "", explicit_path: str = "") -> tuple[dict[str, Any], str]:
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).resolve())
    if review_path_text:
        candidates.append(Path(review_path_text).resolve().parent / "chapter_domain_profile.json")
    candidates.append(outdir / "chapter_domain_profile.json")
    for candidate in candidates:
        profile = read_domain_profile(candidate)
        if profile:
            return profile, str(candidate)
    module = load_domain_profile_module()
    profile = module.load_or_build_domain_profile(chapter, outdir)
    return profile, str(outdir / "chapter_domain_profile.json")


def query_groups(text: str, domain_profile: dict[str, Any] | None = None) -> dict[str, Any]:
    raw_concepts = detect_concepts(text)
    suppressed_concepts: list[str] = []
    concepts: list[dict[str, str]] = []
    for concept in raw_concepts:
        term = concept["term"]
        if domain_term_allowed(term, text, domain_profile):
            concepts.append(concept)
        elif term not in suppressed_concepts:
            suppressed_concepts.append(term)
    terms = [c["term"] for c in concepts]
    rels = detect_relationships(text)
    phenomenon = [c["term"] for c in concepts if c["category"] in {"mechanism", "outcome"}]
    entity = [c["term"] for c in concepts if c["category"] == "entity"]
    context = [c["term"] for c in concepts if c["category"] in {"context", "method", "operation", "model"}]
    boundary = [
        term for term in ("boundary condition", "operating condition", "initial condition")
        if term_explicitly_in_text(text, term)
    ]
    precise: list[str] = []
    for group in (entity, phenomenon, context, boundary):
        for term in group:
            if term not in precise:
                precise.append(term)
    synonym: list[str] = []
    for concept in concepts:
        for item in DOMAIN_CONCEPTS:
            if item["term"] == concept["term"]:
                for alias in item["aliases"]:
                    if re.search(r"[a-z]", alias, flags=re.I):
                        value = norm(alias).replace(" - ", "-")
                        if len(value) >= 3 and value not in synonym and value != item["term"]:
                            synonym.append(value)
                break
    broad: list[str] = []
    for term in terms:
        broad.extend(BROAD_TERMS.get(term, []))
    broad.extend(domain_profile_broad_terms(text, concepts, domain_profile))
    broad, suppressed_broad_hits = filter_terms_by_domain(list(dict.fromkeys(broad)), text, domain_profile)
    suppressed = list(dict.fromkeys(suppressed_concepts + suppressed_broad_hits))
    all_terms = list(dict.fromkeys(precise + [x for x in synonym if x not in precise] + broad))
    confidence = "高" if precise else ("中" if broad else "低")
    source = []
    if precise:
        source.append("claim explicit concept")
    if broad:
        source.append("chapter domain profile / concept broadening")
    if suppressed:
        source.append("domain-gated suppression applied")
    return {
        "phenomenon": phenomenon,
        "entity": entity,
        "relationship": rels,
        "context": context,
        "boundary": boundary,
        "precise": precise[:10],
        "synonym": [x for x in synonym if x not in precise][:12],
        "broad": list(dict.fromkeys(broad))[:8],
        "all_terms": all_terms[:28],
        "retrieval_terms": all_terms[:28],
        "claim_domain": claim_domain_from_profile(text, concepts, domain_profile),
        "concept_sources": "; ".join(source) if source else "no strong concept hit",
        "used_broad_fallback": "是" if (not precise and bool(broad)) else "否",
        "allowed_broad_terms": profile_list(domain_profile, "allowed_broad_terms")[:30],
        "suppressed_broad_terms": profile_list(domain_profile, "suppressed_broad_terms")[:30],
        "suppressed_terms_hit": suppressed,
        "concept_confidence": confidence,
    }

def citation_intent(ctype: str) -> str:
    return {"背景": "支撑领域背景或已有认识", "机理": "支撑物理/化学机制与反应方向", "方法/模型": "支撑模型、实验方法或数值模拟方法", "参数/工况": "支撑参数范围、工况设定或敏感性变量", "定量结论": "支撑定量趋势或比较结果", "本研究描述": "说明本研究工作内容，通常不需要外部文献直接支撑", "不宜外部引用的数据/模型说明": "本研究数据、现场模型或表格设定，通常不宜强行找外部论文支撑"}.get(ctype, "支撑该论断")


INTENT_BACKGROUND = "背景/领域共识"
INTENT_MECHANISM = "机理/过程解释"
INTENT_METHOD = "方法/实验流程"
INTENT_MODEL_STRUCTURE = "模型结构/理论框架"
INTENT_METHOD_COMPONENT = "方法组件/模型组件"
INTENT_PARAMETER = "参数/物性/边界条件来源"
INTENT_VALIDATION = "验证/benchmark/对比对象"
INTENT_SCALE_WORKFLOW = "尺度转化/工程应用/工作流"
INTENT_QUANTITATIVE = "定量趋势/结论"
INTENT_INTERNAL = "本研究数据/设定，不宜外部引用"

ROLE_LABELS = {
    "object_entity": "object/entity",
    "phenomenon_mechanism": "phenomenon/mechanism",
    "method_procedure": "method/procedure",
    "model_structure": "model_structure",
    "method_component": "method_component",
    "parameter_source": "parameter_source",
    "scale_workflow": "scale/workflow",
    "validation_comparison": "validation/comparison",
    "quantitative_trend": "quantitative_trend",
    "boundary_condition": "boundary/condition",
}

ROLE_LEXICON = {
    "method_component": ["nusselt", "pressure drop", "diffusion coefficient", "kinetic rate", "rate law", "thermal conductivity", "contact resistance", "mesh refinement", "grid refinement", "adaptive mesh", "dynamic gridding", "time step", "time-step", "signal filtering", "baseline correction", "image processing", "inverse fitting", "surrogate model", "response surface", "numerical stabilization", "uncertainty propagation", "permeability", "porosity", "correlation"],
    "model_structure": ["governing equation", "conservation equation", "mass conservation", "energy conservation", "momentum conservation", "constitutive", "equation of state", " eos ", "arrhenius", "enthalpy-porosity", "vof", "volume of fluid", "darcy", "brinkman", "forchheimer", "butler-volmer", "population balance", "adsorption isotherm", "closure relation", "reaction model", "kinetic model", "compositional model", "multicomponent", "finite volume"],
    "scale_workflow": ["scale-up", "scale up", "upscaling", "field-scale", "field scale", "system scale", "device scale", "engineering application", "workflow", "from laboratory", "field performance", "engineering design", "pilot", "field test", "scale transition", "laboratory to field"],
    "parameter_source": ["parameter", "property", "properties", "boundary condition", "initial condition", "operating condition", "temperature range", "pressure range", "flow rate", "measurement", "measured", "calibrated", "correlation", "coefficient", "viscosity", "density", "thermal conductivity", "heat capacity", "permeability"],
    "validation_comparison": ["validation", "validated", "benchmark", "comparison", "history matching", "matched", "error", "rmse", "deviation", "experimental data", "model verification", "verify", "agreement", "compare"],
    "phenomenon_mechanism": ["mechanism", "process", "controls", "dominant", "induced", "caused", "leads to", "results in", "oxidation", "combustion", "reaction", "diffusion", "heat transfer", "mass transfer", "phase change", "viscosity reduction", "heat generation"],
    "method_procedure": ["method", "procedure", "experiment", "experimental", "measurement", "characterization", "simulation", "numerical", "algorithm", "protocol", "workflow", "test", "analysis"],
    "quantitative_trend": ["increase", "decrease", "reduce", "improve", "enhance", "sensitivity", "trend", "effect of", "higher", "lower", "optimum", "optimal", "recovery factor", "efficiency", "rate"],
    "boundary_condition": ["temperature", "pressure", "flow rate", "geometry", "scale", "condition", "boundary", "initial", "material", "porous media"],
}
ROLE_LEXICON.update({
    "method_component": ROLE_LEXICON["method_component"] + ["相对渗透率", "端点值", "端点饱和度", "束缚水", "残余油", "局部细化", "网格细化", "动态网格", "扩散系数", "反应速率", "速率方程", "传热系数", "努塞尔", "压降关联式", "导热系数", "接触热阻", "时间步长", "基线校正", "信号滤波", "图像处理", "反演拟合", "响应面", "代理模型", "数值稳定", "不确定性传播"],
    "model_structure": ROLE_LEXICON["model_structure"] + ["控制方程", "守恒方程", "质量守恒", "能量守恒", "动量守恒", "本构关系", "状态方程", "EOS", "Arrhenius", "有限体积", "组分模型", "多组分", "动力学模型", "反应模型", "闭合关系", "理论框架", "算法框架", "达西", "Forchheimer", "VOF", "焓-孔隙率", "Butler-Volmer", "种群平衡", "吸附等温式"],
    "scale_workflow": ROLE_LEXICON["scale_workflow"] + ["现场尺度", "场尺度", "工程应用", "工程设计", "尺度转化", "尺度放大", "实验到工程", "室内到现场", "模型到设计", "单元到系统", "工作流", "现场应用", "现场试验", "试点"],
    "parameter_source": ROLE_LEXICON["parameter_source"] + ["参数", "物性", "边界条件", "初始条件", "工况", "操作条件", "温度范围", "压力范围", "流量", "注气速率", "注气时间", "焖井时间", "测量", "标定", "拟合", "黏度", "密度", "导热系数", "比热", "渗透率", "孔隙度", "饱和度"],
    "validation_comparison": ROLE_LEXICON["validation_comparison"] + ["验证", "benchmark", "对比", "历史拟合", "拟合", "误差", "偏差", "实验数据", "模型验证", "校核", "一致性", "对照"],
    "phenomenon_mechanism": ROLE_LEXICON["phenomenon_mechanism"] + ["机理", "过程", "主控", "诱导", "导致", "氧化", "燃烧", "反应", "扩散", "传热", "传质", "相变", "生热", "放热"],
    "method_procedure": ROLE_LEXICON["method_procedure"] + ["方法", "流程", "实验", "表征", "模拟", "数值", "算法", "分析", "测试", "计算"],
    "quantitative_trend": ROLE_LEXICON["quantitative_trend"] + ["增加", "降低", "提高", "减少", "改善", "增强", "敏感性", "趋势", "影响", "优化", "最优", "采收率", "效率", "速率", "响应"],
    "boundary_condition": ROLE_LEXICON["boundary_condition"] + ["温度", "压力", "流量", "流速", "浓度", "几何", "尺度", "工况", "边界条件", "初始条件", "材料", "多孔介质"],
})
for _role, _terms in list(ROLE_LEXICON.items()):
    ROLE_LEXICON[_role] = list(dict.fromkeys(_terms))


INTENT_TO_ROLES = {
    INTENT_BACKGROUND: ["object_entity", "phenomenon_mechanism"],
    INTENT_MECHANISM: ["object_entity", "phenomenon_mechanism", "boundary_condition"],
    INTENT_METHOD: ["method_procedure", "boundary_condition"],
    INTENT_MODEL_STRUCTURE: ["model_structure", "boundary_condition"],
    INTENT_METHOD_COMPONENT: ["method_component", "boundary_condition"],
    INTENT_PARAMETER: ["parameter_source", "boundary_condition"],
    INTENT_VALIDATION: ["validation_comparison", "boundary_condition"],
    INTENT_SCALE_WORKFLOW: ["scale_workflow", "validation_comparison", "boundary_condition"],
    INTENT_QUANTITATIVE: ["quantitative_trend", "boundary_condition"],
    INTENT_INTERNAL: [],
}

INTERNAL_SETTING_HINTS = ["本章", "本研究", "本文", "本模型", "本实验", "样品编号", "取值范围", "参数表"]

def role_norm_hit(ntext: str, term: str) -> bool:
    t = norm(term).replace("-", " ")
    h = ntext.replace("-", " ")
    if not t:
        return False
    if re.search(r"[一-鿿]", t):
        return t.replace(" ", "") in h.replace(" ", "")
    if " " in t:
        return t in h
    return bool(re.search(rf"{re.escape(t)}", h))


def role_terms_for_claim(role: str, claim: dict[str, Any] | None = None) -> list[str]:
    terms = list(ROLE_LEXICON.get(role, []))
    if claim:
        concepts = claim.get("concepts", {}) or {}
        if role == "object_entity":
            terms.extend(concepts.get("entity", []))
        elif role == "phenomenon_mechanism":
            terms.extend(concepts.get("phenomenon", [])); terms.extend(concepts.get("relationship", []))
        elif role == "boundary_condition":
            terms.extend(concepts.get("boundary", [])); terms.extend(concepts.get("context", []))
        elif role == "method_procedure":
            terms.extend(concepts.get("context", []))
    return list(dict.fromkeys([t for t in terms if t]))


def role_hits_in_text(ntext: str, role: str, claim: dict[str, Any] | None = None) -> list[str]:
    return [term for term in role_terms_for_claim(role, claim) if role_norm_hit(ntext, term)]


def has_role_terms(text: str, role: str) -> bool:
    return bool(role_hits_in_text(norm(text), role, None))


def detect_citation_intent(text: str, ctype: str, concepts: dict[str, Any] | None = None) -> str:
    has_component = has_role_terms(text, "method_component")
    has_structure = has_role_terms(text, "model_structure")
    has_scale = has_role_terms(text, "scale_workflow")
    has_validation = has_role_terms(text, "validation_comparison")
    explicit_external_role = has_component or has_structure or has_scale or has_validation
    if ctype in {"本研究描述", "不宜外部引用的数据/模型说明"} and not explicit_external_role:
        return INTENT_INTERNAL
    if any(hint in text for hint in INTERNAL_SETTING_HINTS) and not explicit_external_role:
        return INTENT_INTERNAL
    if has_component:
        return INTENT_METHOD_COMPONENT
    if has_structure:
        return INTENT_MODEL_STRUCTURE
    if has_scale:
        return INTENT_SCALE_WORKFLOW
    if has_validation:
        return INTENT_VALIDATION
    if ctype == "参数/工况" or has_role_terms(text, "parameter_source"):
        return INTENT_PARAMETER
    if ctype == "定量结论" or has_role_terms(text, "quantitative_trend"):
        return INTENT_QUANTITATIVE
    if ctype == "机理" or has_role_terms(text, "phenomenon_mechanism"):
        return INTENT_MECHANISM
    if ctype == "方法/模型" or has_role_terms(text, "method_procedure"):
        return INTENT_METHOD
    return INTENT_BACKGROUND


def evidence_roles_for_claim(text: str, ctype: str, concepts: dict[str, Any] | None, intent: str) -> list[str]:
    roles = list(INTENT_TO_ROLES.get(intent, []))
    if intent == INTENT_INTERNAL:
        return []
    concepts = concepts or {}
    if concepts.get("entity") and "object_entity" not in roles:
        roles.insert(0, "object_entity")
    for role in ["method_component", "model_structure", "scale_workflow", "validation_comparison", "parameter_source", "phenomenon_mechanism", "method_procedure", "quantitative_trend", "boundary_condition"]:
        if has_role_terms(text, role) and role not in roles:
            roles.append(role)
    return roles


def roles_to_text(roles: list[str]) -> str:
    return "; ".join(ROLE_LABELS.get(role, role) for role in roles)


def roles_from_text(value: str | None) -> list[str]:
    if not value:
        return []
    reverse = {label: key for key, label in ROLE_LABELS.items()}
    roles: list[str] = []
    for part in re.split(r"[;?,?]+", value):
        item = clean(part)
        if item:
            roles.append(reverse.get(item, item))
    return list(dict.fromkeys(roles))


def role_query_terms(text: str, roles: list[str]) -> list[str]:
    terms: list[str] = []
    for role in roles:
        terms.extend(ROLE_LEXICON.get(role, [])[:8])
    terms.extend([t for t in english_tokens(text) if len(t) >= 4][:10])
    return list(dict.fromkeys(terms))[:32]


def citation_intent_v33(text: str, ctype: str, concepts: dict[str, Any] | None = None) -> tuple[str, list[str], str]:
    intent = detect_citation_intent(text, ctype, concepts)
    roles = evidence_roles_for_claim(text, ctype, concepts, intent)
    if intent == INTENT_INTERNAL:
        suggestion = "默认不匹配；若句中包含通用方法/模型/组件，请人工判断是否拆分后再匹配。"
    else:
        suggestion = "优先核查候选文献是否覆盖证据角色：" + roles_to_text(roles)
    return intent, roles, suggestion


def claim_role_needs(claim: dict[str, Any]) -> list[str]:
    roles = claim.get("evidence_roles") or roles_from_text(claim.get("evidence_role_needs", ""))
    if roles:
        return roles
    intent = claim.get("final_citation_intent") or claim.get("auto_citation_intent") or claim.get("citation_intent", "")
    return evidence_roles_for_claim(claim.get("claim", ""), claim.get("claim_type", ""), claim.get("concepts", {}), intent)


def evaluate_candidate_roles(claim: dict[str, Any], record: dict[str, Any] | None, passages: list[dict[str, Any]]) -> dict[str, Any]:
    roles = claim_role_needs(claim)
    record = record or {}
    joined = " ".join([record_index_text(record), " ".join(p.get("text", "") for p in passages)])
    ntext = norm(joined)
    role_hits: dict[str, list[str]] = {}
    role_passages: dict[str, str] = {}
    for role in roles:
        hits = role_hits_in_text(ntext, role, claim)
        if hits:
            role_hits[role] = hits[:6]
            for passage in passages:
                if role_hits_in_text(norm(passage.get("text", "")), role, claim):
                    role_passages[role] = f"{passage.get('section','')}, p.{passage.get('page')}: {clean(passage.get('text',''))[:260]}"
                    break
    missing = [role for role in roles if role not in role_hits]
    topic_terms = claim_query_terms(claim)
    topic_hits = detect_terms_in_text(ntext, topic_terms[:24]) if topic_terms else []
    topic_only = bool(topic_hits) and not role_hits
    reasons = ["缺少证据角色：" + ROLE_LABELS.get(role, role) for role in missing]
    if topic_only:
        reasons.append("只命中研究主题，未命中 claim 所需证据角色")
    return {"target_roles": roles, "role_hits": role_hits, "missing_roles": missing, "role_passages": role_passages, "topic_hits": topic_hits, "topic_only": topic_only, "downgrade_reasons": reasons}


def role_score_adjustment(claim: dict[str, Any], record: dict[str, Any], passages: list[dict[str, Any]]) -> float:
    ev = evaluate_candidate_roles(claim, record, passages)
    roles = ev.get("target_roles", [])
    hits = set(ev.get("role_hits", {}).keys())
    missing = set(ev.get("missing_roles", []))
    weights = {"method_component": 9.0, "model_structure": 9.0, "scale_workflow": 9.0, "parameter_source": 7.0, "validation_comparison": 7.0, "phenomenon_mechanism": 5.0, "method_procedure": 5.0, "quantitative_trend": 5.0, "object_entity": 3.0, "boundary_condition": 3.0}
    score = 0.0
    for role in roles:
        if role in hits:
            score += weights.get(role, 4.0)
        elif role in missing and role in {"method_component", "model_structure", "scale_workflow", "parameter_source", "validation_comparison"}:
            score -= weights.get(role, 4.0) * 0.8
    if ev.get("topic_only"):
        score -= 6.0
    return score


def core_sentence(text: str) -> str:
    sentences = split_sentences(re.sub(r"\[[0-9,\-\s]+\]", "", text))
    if not sentences:
        return clean(text)[:220]
    ranked = sorted(sentences, key=lambda s: (len(detect_concepts(s)), bool(re.search(r"因此|核心|需要|目标|采用|建立|评价|控制|影响", s))), reverse=True)
    core = ranked[0]
    return core[:240] + ("…" if len(core) > 240 else "")



def is_reference_heading_text(text: str) -> bool:
    stripped = clean(text).strip("\uff1a: ").lower()
    return stripped in {"\u53c2\u8003\u6587\u732e", "references", "bibliography", "literature cited"}


def is_reference_entry_text(text: str) -> bool:
    value = clean(text)
    if re.match(r"^\s*\[\d+\]\s+", value):
        return True
    if re.match(r"^\s*\d+\.\s+.+\b(19|20)\d{2}\b", value):
        return True
    if re.search(r"\bdoi\s*[:\uff1a]\s*10\.\d{4,9}/", value, flags=re.I):
        return True
    return False


def is_non_claim_line(text: str) -> bool:
    value = clean(text)
    if re.fullmatch(r"[\d.\s]+", value):
        return True
    if re.fullmatch(r"(\u56fe|\u8868)\s*\d+(\.\d+)?\s*", value):
        return True
    if len(value) <= 3:
        return True
    return False


def claims_from_docx(path: Path, max_chars: int, domain_profile: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    document = Document(path); result: list[dict[str, Any]] = []; section = "\u672a\u547d\u540d\u7ae0\u8282"
    in_references = False
    for paragraph_no, paragraph in enumerate(document.paragraphs, 1):
        text = clean(paragraph.text); style = paragraph.style.name if paragraph.style else ""
        if not text:
            continue
        if is_reference_heading_text(text):
            in_references = True
            break
        if in_references or is_reference_entry_text(text):
            continue
        if style.lower().startswith("heading") or style.startswith("??"):
            section = text; continue
        if is_non_claim_line(text):
            continue
        for block in claim_blocks_from_paragraph(text, max_chars):
            if is_reference_entry_text(block) or is_non_claim_line(block):
                continue
            ctype = claim_type(block)
            q = query_groups(block, domain_profile)
            auto_intent, roles, next_suggestion = citation_intent_v33(block, ctype, q)
            q["retrieval_terms"] = list(dict.fromkeys(q.get("all_terms", []) + role_query_terms(block, roles)))[:48]
            is_internal = auto_intent == INTENT_INTERNAL
            mixed_internal_hint = any(hint in block for hint in INTERNAL_SETTING_HINTS) and not is_internal
            internal_warning = "\u53ef\u80fd\u5c5e\u4e8e\u672c\u7814\u7a76\u6570\u636e/\u8bbe\u5b9a\uff0c\u4e0d\u5b9c\u5f3a\u884c\u627e\u5916\u90e8\u8bba\u6587\u652f\u6491\u3002\u82e5\u5305\u542b\u901a\u7528\u65b9\u6cd5/\u6a21\u578b/\u7ec4\u4ef6\uff0c\u8bf7\u4eba\u5de5\u5224\u65ad\u662f\u5426\u62c6\u5206\u540e\u518d\u5339\u914d\u3002" if is_internal else ("\u8be5 claim \u53ef\u80fd\u540c\u65f6\u5305\u542b\u672c\u7814\u7a76\u8bbe\u5b9a\u548c\u53ef\u5916\u90e8\u5f15\u7528\u7684\u901a\u7528\u65b9\u6cd5/\u6a21\u578b/\u7ec4\u4ef6\uff1b\u672c\u5de5\u5177\u4e0d\u81ea\u52a8\u62c6\u5206\uff0c\u8bf7\u4eba\u5de5\u5224\u65ad\u662f\u5426\u6539\u5199\u6216\u62c6\u5206\u540e\u518d\u5339\u914d\u3002" if mixed_internal_hint else "")
            result.append({
                "claim_id": f"C{len(result)+1:03d}",
                "paragraph_index": paragraph_no,
                "section": section,
                "claim": block,
                "claim_core": core_sentence(block),
                "claim_type": ctype,
                "claim_domain": q.get("claim_domain", ""),
                "citation_intent": auto_intent,
                "auto_citation_intent": auto_intent,
                "manual_citation_intent": "",
                "final_citation_intent": auto_intent,
                "evidence_roles": roles,
                "evidence_role_needs": roles_to_text(roles),
                "evidence_role_needs_short": roles_to_text(roles),
                "next_matching_suggestion": next_suggestion,
                "concepts": q,
                "needs_external_citation": not is_internal,
                "internal_data_warning": internal_warning,
                "internal_setting_risk": "\u662f" if (is_internal or mixed_internal_hint) else "\u5426",
            })
    return result

def record_index_text(record: dict[str, Any]) -> str:
    return " ".join([record.get("title", ""), record.get("abstract", ""), " ".join(record.get("keywords", [])), record.get("journal", ""), " ".join(record.get("authors", []))])


def phrase_hit(text_norm: str, term: str) -> bool:
    t = norm(term).replace("-", " "); h = text_norm.replace("-", " ")
    if not t:
        return False
    if " " in t:
        return t in h
    return bool(re.search(rf"\b{re.escape(t)}\b", h))


def metadata_score(record: dict[str, Any], terms: list[str]) -> tuple[float, list[str]]:
    title = norm(record.get("title", "")); abstract = norm(record.get("abstract", "")); keywords = norm(" ".join(record.get("keywords", []))); all_text = norm(record_index_text(record))
    score = 0.0; found: list[str] = []
    for term in terms:
        if phrase_hit(title, term): score += 6.0; found.append(term)
        elif phrase_hit(keywords, term): score += 4.0; found.append(term)
        elif phrase_hit(abstract, term): score += 3.0; found.append(term)
        elif phrase_hit(all_text, term): score += 1.0; found.append(term)
    return score, list(dict.fromkeys(found))


def citation(record: dict[str, Any]) -> str:
    authors = "; ".join(record.get("authors", [])[:3]) + (" et al." if len(record.get("authors", [])) > 3 else "")
    return ". ".join(x for x in (authors, record.get("year", ""), record.get("title", ""), record.get("journal", "")) if x)


def build_pdf_lookup(pdfs: list[Path]) -> dict[str, list[Path]]:
    lookup: dict[str, list[Path]] = defaultdict(list)
    for pdf in pdfs:
        lookup[pdf.name.lower()].append(pdf); lookup[norm(pdf.stem)].append(pdf)
    return lookup


def locate_pdf(record: dict[str, Any], pdfs: list[Path], lookup: dict[str, list[Path]]) -> Path | None:
    attachment_text = " ".join(record.get("attachments", [])).lower()
    for pdf in pdfs:
        if pdf.name.lower() in attachment_text:
            return pdf
    for attachment in record.get("attachments", []):
        name = Path(attachment).name.lower()
        if name in lookup:
            return lookup[name][0]
    title_terms = {x for x in english_tokens(record.get("title", "")) if len(x) >= 4}; best: tuple[float, Path | None] = (0.0, None)
    for pdf in pdfs:
        overlap = len(title_terms & set(english_tokens(pdf.stem))) / max(len(title_terms), 1)
        if overlap > best[0]: best = (overlap, pdf)
    return best[1] if best[0] >= 0.45 else None


def section_from_page(text: str, page_no: int) -> str:
    low = text.lower(); lines = [clean(x).lower() for x in text.splitlines()[:30] if clean(x)]; head = "\n".join(lines)
    for label, patterns in SECTION_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, head, flags=re.I | re.M):
                return label
    if page_no <= 2 and "abstract" in low:
        return "摘要"
    return "未知"


def is_reference_like(text: str) -> bool:
    low = text.lower()
    if re.search(r"\breferences\b|\bbibliography\b", low[:800]):
        return True
    return len(re.findall(r"\b(19|20)\d{2}\b", text)) >= 12 or len(re.findall(r"10\.\d{4,9}/", low)) >= 5


def split_passages(text: str, target_chars: int) -> list[str]:
    text = clean(text)
    if not text:
        return []
    sentences = re.split(r"(?<=[。！？!?\.])\s+", text); passages: list[str] = []; buf = ""
    for sentence in sentences:
        sentence = clean(sentence)
        if not sentence:
            continue
        if buf and len(buf) + len(sentence) > target_chars:
            passages.append(buf); buf = sentence
        else:
            buf = clean((buf + " " + sentence).strip())
    if buf:
        passages.append(buf)
    final: list[str] = []
    for passage in passages:
        if len(passage) <= max(900, target_chars + 250):
            final.append(passage)
        else:
            for start in range(0, len(passage), target_chars):
                chunk = passage[start:start + target_chars]
                if len(chunk) >= 80:
                    final.append(chunk)
    return [p for p in final if len(p) >= 80]


def extract_pdf_pages(pdf: Path, max_pages: int) -> tuple[list[dict[str, Any]], str]:
    if PdfReader is None:
        return [], "pypdf unavailable"
    pages: list[dict[str, Any]] = []
    try:
        reader = PdfReader(str(pdf)); limit = len(reader.pages) if max_pages <= 0 else min(max_pages, len(reader.pages))
        for i, page in enumerate(reader.pages[:limit], 1):
            try:
                text = clean(page.extract_text() or "")
            except Exception as exc:
                pages.append({"page": i, "text": "", "error": f"page extraction failed: {exc}"}); continue
            pages.append({"page": i, "text": text, "error": ""})
        return pages, ""
    except Exception as exc:
        return [], str(exc)[:300]


def default_cache_dir_for_endnote(endnote_path: Path, explicit_cache_dir: str | None = None) -> Path:
    if explicit_cache_dir:
        return Path(explicit_cache_dir).resolve()
    project_root: Path | None = None
    for parent in endnote_path.resolve().parents:
        if parent.name == "02_source_materials":
            project_root = parent.parent
            break
    if project_root is None:
        project_root = Path.cwd().resolve()
    return project_root / "04_cache" / "endnote_passage_index" / endnote_path.stem


def connect_passage_db(cache_dir: Path) -> sqlite3.Connection:
    cache_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cache_dir / "index.sqlite"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def init_passage_db(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS meta (
      key TEXT PRIMARY KEY,
      value TEXT
    );
    CREATE TABLE IF NOT EXISTS records (
      record_number TEXT PRIMARY KEY,
      title TEXT,
      authors_json TEXT,
      year TEXT,
      journal TEXT,
      doi TEXT,
      abstract TEXT,
      keywords_json TEXT,
      attachments_json TEXT,
      source_format TEXT,
      record_fingerprint TEXT,
      updated_at_utc TEXT
    );
    CREATE TABLE IF NOT EXISTS pdf_documents (
      record_number TEXT PRIMARY KEY,
      pdf_path TEXT,
      pdf_size INTEGER,
      pdf_mtime REAL,
      max_pages INTEGER,
      passage_chars INTEGER,
      pages_indexed INTEGER,
      passages_indexed INTEGER,
      extraction_error TEXT,
      updated_at_utc TEXT
    );
    CREATE TABLE IF NOT EXISTS passages (
      passage_id TEXT PRIMARY KEY,
      record_number TEXT NOT NULL,
      page INTEGER,
      section TEXT,
      text TEXT,
      pdf_path TEXT,
      is_title_page INTEGER,
      is_reference_section INTEGER,
      tokens TEXT
    );
    CREATE TABLE IF NOT EXISTS token_stats (
      token TEXT PRIMARY KEY,
      df INTEGER
    );
    CREATE TABLE IF NOT EXISTS paper_reading_cache (
      cache_key TEXT PRIMARY KEY,
      record_number TEXT,
      doi TEXT,
      title TEXT,
      pdf_path TEXT,
      pdf_size INTEGER,
      pdf_mtime REAL,
      reading_version TEXT,
      reading_scope TEXT,
      selected_pages TEXT,
      selected_passage_ids TEXT,
      study_object TEXT,
      method_or_model TEXT,
      experiment_or_simulation_conditions TEXT,
      temperature_pressure_oxygen_conditions TEXT,
      scale_boundary TEXT,
      mechanism_direction TEXT,
      key_findings TEXT,
      limitations TEXT,
      evidence_summary TEXT,
      reading_json TEXT,
      created_at_utc TEXT,
      updated_at_utc TEXT
    );
    CREATE TABLE IF NOT EXISTS claim_paper_assessments (
      assessment_id TEXT PRIMARY KEY,
      claim_id TEXT,
      claim_hash TEXT,
      record_number TEXT,
      reading_version TEXT,
      assessment_version TEXT,
      claim_text TEXT,
      reference_title TEXT,
      top_passage_ids TEXT,
      semantic_alignment_summary TEXT,
      supports_object TEXT,
      supports_mechanism TEXT,
      supports_context TEXT,
      supports_boundary TEXT,
      supports_quantitative_value TEXT,
      mismatch_risks TEXT,
      final_auto_support_grade TEXT,
      support_reason TEXT,
      manual_confirm_grade TEXT,
      created_at_utc TEXT,
      updated_at_utc TEXT
    );
    CREATE TABLE IF NOT EXISTS reading_prompt_versions (
      version_key TEXT PRIMARY KEY,
      version_value TEXT,
      updated_at_utc TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_reading_cache_record ON paper_reading_cache(record_number, reading_version);
    CREATE INDEX IF NOT EXISTS idx_assessments_claim_record ON claim_paper_assessments(claim_hash, record_number, reading_version, assessment_version);
    CREATE INDEX IF NOT EXISTS idx_passages_record ON passages(record_number);
    CREATE INDEX IF NOT EXISTS idx_passages_page ON passages(record_number, page);
    CREATE INDEX IF NOT EXISTS idx_pdf_documents_path ON pdf_documents(pdf_path);
    """)
    now = datetime.now(timezone.utc).isoformat()
    conn.executemany("INSERT INTO reading_prompt_versions(version_key,version_value,updated_at_utc) VALUES(?,?,?) ON CONFLICT(version_key) DO UPDATE SET version_value=excluded.version_value,updated_at_utc=excluded.updated_at_utc", [("reading_version", READING_VERSION, now), ("assessment_version", ASSESSMENT_VERSION, now), ("role_schema_version", ROLE_SCHEMA_VERSION, now)])
    conn.commit()


def record_fingerprint(record: dict[str, Any]) -> str:
    payload = json.dumps({
        "record_number": record.get("record_number", ""),
        "title": record.get("title", ""),
        "year": record.get("year", ""),
        "journal": record.get("journal", ""),
        "doi": record.get("doi", ""),
        "abstract": record.get("abstract", ""),
        "keywords": record.get("keywords", []),
        "attachments": record.get("attachments", []),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def upsert_records(conn: sqlite3.Connection, records: list[dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for record in records:
        rows.append((str(record.get("record_number", "")), record.get("title", ""), json.dumps(record.get("authors", []), ensure_ascii=False), str(record.get("year", "")), record.get("journal", ""), record.get("doi", ""), record.get("abstract", ""), json.dumps(record.get("keywords", []), ensure_ascii=False), json.dumps(record.get("attachments", []), ensure_ascii=False), record.get("source_format", ""), record_fingerprint(record), now))
    conn.executemany("""
      INSERT INTO records(record_number,title,authors_json,year,journal,doi,abstract,keywords_json,attachments_json,source_format,record_fingerprint,updated_at_utc)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(record_number) DO UPDATE SET
        title=excluded.title, authors_json=excluded.authors_json, year=excluded.year,
        journal=excluded.journal, doi=excluded.doi, abstract=excluded.abstract,
        keywords_json=excluded.keywords_json, attachments_json=excluded.attachments_json,
        source_format=excluded.source_format, record_fingerprint=excluded.record_fingerprint,
        updated_at_utc=excluded.updated_at_utc
    """, rows)
    conn.commit()


def stored_pdf_is_current(row: sqlite3.Row | None, pdf: Path, max_pages: int, passage_chars: int) -> bool:
    if row is None:
        return False
    try:
        stat = pdf.stat()
    except OSError:
        return False
    return (
        str(row["pdf_path"]) == str(pdf)
        and int(row["pdf_size"] or -1) == int(stat.st_size)
        and abs(float(row["pdf_mtime"] or 0.0) - float(stat.st_mtime)) < 1e-6
        and int(row["max_pages"] or -999) == int(max_pages)
        and int(row["passage_chars"] or -999) == int(passage_chars)
        and not (row["extraction_error"] or "")
    )


def index_pdf_record(conn: sqlite3.Connection, record: dict[str, Any], pdf: Path, max_pages: int, passage_chars: int) -> tuple[int, int, str]:
    pages, error = extract_pdf_pages(pdf, max_pages)
    rec_no = str(record["record_number"])
    conn.execute("DELETE FROM passages WHERE record_number=?", (rec_no,))
    now = datetime.now(timezone.utc).isoformat()
    stat = pdf.stat()
    if error:
        conn.execute("""
          INSERT INTO pdf_documents(record_number,pdf_path,pdf_size,pdf_mtime,max_pages,passage_chars,pages_indexed,passages_indexed,extraction_error,updated_at_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(record_number) DO UPDATE SET pdf_path=excluded.pdf_path,pdf_size=excluded.pdf_size,pdf_mtime=excluded.pdf_mtime,max_pages=excluded.max_pages,passage_chars=excluded.passage_chars,pages_indexed=excluded.pages_indexed,passages_indexed=excluded.passages_indexed,extraction_error=excluded.extraction_error,updated_at_utc=excluded.updated_at_utc
        """, (rec_no, str(pdf), stat.st_size, stat.st_mtime, max_pages, passage_chars, 0, 0, error, now))
        conn.commit()
        return 0, 0, error
    title_norm = norm(record.get("title", ""))
    passage_rows: list[tuple[Any, ...]] = []
    indexed_pages = 0
    for page in pages:
        text = page.get("text", "")
        if not text:
            continue
        indexed_pages += 1
        section = "\u53c2\u8003\u6587\u732e" if is_reference_like(text) else section_from_page(text, int(page["page"]))
        page_norm = norm(text)
        title_page = int(page["page"]) <= 2 and bool(title_norm and any(tok in page_norm for tok in english_tokens(record.get("title", ""))[:4]))
        for idx, passage in enumerate(split_passages(text, passage_chars), 1):
            toks = index_tokens(passage)
            passage_rows.append((f"{rec_no}-p{int(page['page']):03d}-{idx:02d}", rec_no, int(page["page"]), section, passage, str(pdf), 1 if title_page else 0, 1 if section == "\u53c2\u8003\u6587\u732e" else 0, " ".join(toks)))
    if passage_rows:
        conn.executemany("""
          INSERT INTO passages(passage_id,record_number,page,section,text,pdf_path,is_title_page,is_reference_section,tokens)
          VALUES(?,?,?,?,?,?,?,?,?)
        """, passage_rows)
    conn.execute("""
      INSERT INTO pdf_documents(record_number,pdf_path,pdf_size,pdf_mtime,max_pages,passage_chars,pages_indexed,passages_indexed,extraction_error,updated_at_utc)
      VALUES(?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(record_number) DO UPDATE SET pdf_path=excluded.pdf_path,pdf_size=excluded.pdf_size,pdf_mtime=excluded.pdf_mtime,max_pages=excluded.max_pages,passage_chars=excluded.passage_chars,pages_indexed=excluded.pages_indexed,passages_indexed=excluded.passages_indexed,extraction_error=excluded.extraction_error,updated_at_utc=excluded.updated_at_utc
    """, (rec_no, str(pdf), stat.st_size, stat.st_mtime, max_pages, passage_chars, indexed_pages, len(passage_rows), "", now))
    conn.commit()
    return indexed_pages, len(passage_rows), ""


def rebuild_token_stats(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM token_stats")
    counter: Counter[str] = Counter()
    for row in conn.execute("SELECT tokens FROM passages"):
        counter.update(set((row["tokens"] or "").split()))
    conn.executemany("INSERT INTO token_stats(token, df) VALUES(?,?)", sorted(counter.items()))
    conn.commit()


def build_or_update_sqlite_index(records: list[dict[str, Any]], pdfs: list[Path], cache_dir: Path, max_pages: int, passage_chars: int, rebuild: bool = False) -> tuple[sqlite3.Connection, dict[str, Any]]:
    if rebuild:
        db_path = cache_dir / "index.sqlite"
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(db_path) + suffix)
            if candidate.exists():
                candidate.unlink()
    conn = connect_passage_db(cache_dir)
    init_passage_db(conn)
    upsert_records(conn, records)
    lookup = build_pdf_lookup(pdfs)
    updated = skipped = missing_pdf = errored = located = pages_indexed = passages_indexed = 0
    pdf_errors: dict[str, str] = {}
    for record in records:
        rec_no = str(record.get("record_number", ""))
        pdf = locate_pdf(record, pdfs, lookup)
        if not pdf:
            missing_pdf += 1
            continue
        located += 1
        row = conn.execute("SELECT * FROM pdf_documents WHERE record_number=?", (rec_no,)).fetchone()
        if stored_pdf_is_current(row, pdf, max_pages, passage_chars):
            skipped += 1
            continue
        page_count, passage_count, error = index_pdf_record(conn, record, pdf, max_pages, passage_chars)
        if error:
            errored += 1
            pdf_errors[rec_no] = error
        else:
            updated += 1
            pages_indexed += page_count
            passages_indexed += passage_count
    rebuild_token_stats(conn)
    total_passages = conn.execute("SELECT COUNT(*) FROM passages").fetchone()[0]
    indexed_records = conn.execute("SELECT COUNT(DISTINCT record_number) FROM passages").fetchone()[0]
    now = datetime.now(timezone.utc).isoformat()
    meta = {
        "created_or_updated_at_utc": now,
        "cache_dir": str(cache_dir),
        "index_db": str(cache_dir / "index.sqlite"),
        "pdf_files_available": len(pdfs),
        "records_requested": len(records),
        "records_with_located_pdf": located,
        "records_indexed_with_passages": indexed_records,
        "records_updated": updated,
        "records_skipped_unchanged": skipped,
        "records_missing_pdf": missing_pdf,
        "records_with_pdf_errors": errored,
        "pages_indexed_this_run": pages_indexed,
        "passages_indexed_this_run": passages_indexed,
        "passages": total_passages,
        "max_pages_per_pdf": max_pages if max_pages > 0 else "all",
        "passage_chars": passage_chars,
        "pdf_errors": pdf_errors,
        "rebuild_requested": bool(rebuild),
    }
    conn.executemany("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()])
    conn.commit()
    return conn, meta


def query_tokens_for_terms(terms: list[str]) -> list[str]:
    tokens: list[str] = []
    for term in terms:
        for token in re.findall(r"[a-z][a-z0-9-]{2,}", norm(term)):
            if token not in INDEX_STOPWORDS and token not in tokens:
                tokens.append(token)
    return tokens[:18]


def idf_for_terms(conn: sqlite3.Connection, terms: list[str]) -> dict[str, float]:
    tokens = set(query_tokens_for_terms(terms))
    for term in terms:
        tokens.update(index_tokens(term))
    total = conn.execute("SELECT COUNT(*) FROM passages").fetchone()[0] or 1
    result: dict[str, float] = {}
    if not tokens:
        return result
    placeholders = ",".join("?" for _ in tokens)
    for row in conn.execute(f"SELECT token, df FROM token_stats WHERE token IN ({placeholders})", tuple(tokens)):
        result[row["token"]] = math.log((total + 1) / (int(row["df"]) + 1)) + 1.0
    return result


def fetch_candidate_passages(conn: sqlite3.Connection, claim: dict[str, Any], fetch_limit: int = 2500) -> list[dict[str, Any]]:
    tokens = query_tokens_for_terms(claim_query_terms(claim))
    if not tokens:
        return []
    clauses = ["(' ' || tokens || ' ') LIKE ?" for _ in tokens]
    params = [f"% {token} %" for token in tokens]
    sql = f"""
      SELECT passage_id,record_number,page,section,text,pdf_path,is_title_page,is_reference_section,tokens
      FROM passages
      WHERE {' OR '.join(clauses)}
      ORDER BY is_reference_section ASC, is_title_page ASC, page ASC
      LIMIT ?
    """
    rows = []
    for row in conn.execute(sql, (*params, fetch_limit)):
        rows.append({
            "passage_id": row["passage_id"],
            "record_number": row["record_number"],
            "page": row["page"],
            "section": row["section"],
            "text": row["text"],
            "pdf_path": row["pdf_path"],
            "is_title_page": bool(row["is_title_page"]),
            "is_reference_section": bool(row["is_reference_section"]),
            "tokens": (row["tokens"] or "").split(),
        })
    return rows


def top_passages_for_claim_db(conn: sqlite3.Connection, claim: dict[str, Any], limit_per_record: int, fetch_limit: int = 2500) -> dict[str, list[dict[str, Any]]]:
    idf = idf_for_terms(conn, claim_query_terms(claim))
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for passage in fetch_candidate_passages(conn, claim, fetch_limit):
        score, hits, coverage = passage_score(claim, passage, idf)
        if score <= 0:
            continue
        item = {k: v for k, v in passage.items() if k != "tokens"}
        item.update({"passage_score": round(score, 2), "matched_terms": hits, "coverage": coverage})
        grouped[str(passage["record_number"])].append(item)
    for record_no in list(grouped):
        grouped[record_no].sort(key=lambda x: (x["passage_score"], x.get("section") in {"\u6458\u8981", "\u65b9\u6cd5", "\u7ed3\u679c", "\u7ed3\u8bba"}), reverse=True)
        grouped[record_no] = grouped[record_no][:limit_per_record]
    return grouped


def build_passage_idf(passages: list[dict[str, Any]]) -> dict[str, float]:
    df: Counter[str] = Counter()
    for passage in passages:
        df.update(set(passage.get("tokens", english_tokens(passage.get("text", "")))))
    total = max(len(passages), 1)
    return {token: math.log((total + 1) / (count + 1)) + 1.0 for token, count in df.items()}


def passage_score(claim: dict[str, Any], passage: dict[str, Any], idf: dict[str, float]) -> tuple[float, list[str], dict[str, bool]]:
    text = passage.get("text", ""); ntext = norm(text); concepts = claim["concepts"]; score = 0.0; hits: list[str] = []
    for group, weight in [("precise", 5.0), ("synonym", 2.5), ("broad", 1.5)]:
        for term in concepts.get(group, []):
            if phrase_hit(ntext, term): score += weight; hits.append(term)
    token_set = set(passage.get("tokens") or english_tokens(text))
    for term in concept_query_terms(concepts):
        for tok in english_tokens(term):
            if tok in token_set: score += min(idf.get(tok, 1.0), 4.0) * 0.35
    category_terms = {"entity": concepts.get("entity", []), "mechanism": concepts.get("phenomenon", []), "context": concepts.get("context", []) + concepts.get("boundary", [])}
    coverage = {cat: any(phrase_hit(ntext, term) for term in terms) for cat, terms in category_terms.items()}
    coverage_count = sum(coverage.values())
    if coverage_count >= 2: score += 4.0
    if coverage_count >= 3: score += 4.0
    section = passage.get("section", "未知")
    if section in {"摘要", "方法", "结果", "结论"}: score += 2.0
    elif section == "引言": score += 1.0
    if passage.get("is_title_page"): score -= 4.0
    if passage.get("is_reference_section"): score -= 8.0
    if claim["claim_type"] in {"方法/模型", "参数/工况"} and any(phrase_hit(ntext, t) for t in ["simulation", "model", "kinetics", "experiment", "condition", "temperature", "pressure", "field scale", "boundary condition"]): score += 2.0
    return max(score, 0.0), list(dict.fromkeys(hits)), coverage


def top_passages_for_claim(claim: dict[str, Any], passages: list[dict[str, Any]], idf: dict[str, float], limit_per_record: int) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for passage in passages:
        score, hits, coverage = passage_score(claim, passage, idf)
        if score <= 0: continue
        item = {k: v for k, v in passage.items() if k != "tokens"}; item.update({"passage_score": round(score, 2), "matched_terms": hits, "coverage": coverage})
        grouped[passage["record_number"]].append(item)
    for record_no in list(grouped):
        grouped[record_no].sort(key=lambda x: (x["passage_score"], x.get("section") in {"摘要", "方法", "结果", "结论"}), reverse=True)
        grouped[record_no] = grouped[record_no][:limit_per_record]
    return grouped


def mismatch_risks(claim: dict[str, Any], record: dict[str, Any] | None, passages: list[dict[str, Any]]) -> list[str]:
    text = " ".join([record_index_text(record or {}), " ".join(p.get("text", "") for p in passages)]).lower(); claim_terms = set(claim["concepts"].get("all_terms", [])); risks: list[str] = []
    if claim["claim_type"] in {"本研究描述", "不宜外部引用的数据/模型说明"}: risks.append("该 claim 可能是本研究数据、现场模型或参数设定，不宜强行外部引用。")
    if "field-scale simulation" in claim_terms and not re.search(r"field[- ]scale|upscal|field\s+simulation", text): risks.append("未见现场尺度模拟限定，可能只支持实验或局部模型。")
    if "medium-temperature oxidation" in claim_terms and not re.search(r"medium[- ]temperature oxidation|intermediate[- ]temperature oxidation|\bmto\b|中温氧化", text, flags=re.I): risks.append("未见中温氧化限定，可能只支持低温或高温氧化背景。")
    if any(p.get("is_title_page") for p in passages) and not any(p.get("section") in {"方法", "结果", "结论"} for p in passages): risks.append("top passage 主要位于题名页/首页，需核查正文证据。")
    if any(p.get("is_reference_section") for p in passages): risks.append("命中参考文献列表，不能作为正文证据。")
    if record and not passages and record.get("title"): risks.append("仅题录/摘要相关，未定位 PDF 正文证据。")
    return risks


def support_grade(claim: dict[str, Any], record: dict[str, Any] | None, passages: list[dict[str, Any]], meta_score: float) -> tuple[str, str, list[str]]:
    risks = mismatch_risks(claim, record, passages)
    if claim["claim_type"] in {"本研究描述", "不宜外部引用的数据/模型说明"}: return "不支持/不匹配（需人工确认）", "该句主要描述本研究对象、模型、参数或表格设定，外部文献通常只能作背景，不能直接证明本研究数据。", risks
    if not passages:
        if meta_score > 0: return "仅元数据候选（需人工确认）", "候选仅在题名、摘要或题录层面相关，未定位可核查 PDF passage。", risks
        return "不支持/不匹配（需人工确认）", "未发现可定位证据。", risks
    best = passages[0]; best_score = best.get("passage_score", 0); coverage = best.get("coverage", {}); coverage_count = sum(1 for v in coverage.values() if v)
    if best.get("is_reference_section"): return "不支持/不匹配（需人工确认）", "最高分片段来自参考文献列表，不是论文正文证据。", risks
    if best_score >= 24 and coverage_count >= 3 and best.get("section") in {"摘要", "方法", "结果", "结论"} and not risks: return "强支持（需人工确认）", "top passage 同时覆盖研究对象、机制/方法和上下文边界，且位于可核查正文部分。", risks
    if best_score >= 14 and coverage_count >= 2 and not best.get("is_title_page"): return "部分支持（需人工确认）", "top passage 覆盖 claim 的主要概念，但对象、尺度、条件或结论方向仍需人工核查。", risks
    if best_score >= 5 or meta_score >= 5: return "背景支持（需人工确认）", "候选与领域主题相关，但当前 passage 只支持背景或局部概念，不能直接支撑具体论断。", risks
    return "不支持/不匹配（需人工确认）", "候选相关性弱或证据不足。", risks


def suggested_insert_position(claim: dict[str, Any], grade: str) -> str:
    if claim["claim_type"] in {"本研究描述", "不宜外部引用的数据/模型说明"}: return "不建议强行插入外部引用；如需说明，引用应放在方法背景句而非本研究数据句。"
    if grade.startswith("不支持") or grade.startswith("仅元数据"): return "暂不建议插入；先人工核查或补充文献。"
    return f"建议置于 {claim['claim_id']} 对应 claim 句末，人工确认后再用 EndNote Word 插件插入。"


def should_supplement(grade: str, claim: dict[str, Any]) -> str:
    if claim["claim_type"] in {"本研究描述", "不宜外部引用的数据/模型说明"}: return "否（可能属于本研究数据/模型设定）"
    if grade.startswith("不支持") or grade.startswith("仅元数据"): return "是（库内证据不足，建议人工补充或重新检索）"
    if grade.startswith("背景"): return "视人工核查结果决定"
    return "否（先人工确认当前候选）"


def read_claim_review_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("rows") or data.get("claim_review_rows") or data.get("claims") or []
        if not isinstance(data, list):
            raise SystemExit("[ERROR] claim review JSON must contain a list of rows")
        return [dict(row) for row in data if isinstance(row, dict)]
    if suffix == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise SystemExit("[ERROR] openpyxl is required to read claim_review_table.xlsx") from exc
        wb = load_workbook(path, data_only=False, read_only=False)
        best_sheet = None
        header_row = None
        headers: list[str] = []
        worksheets = []
        preferred = wb["作者审查表"] if "作者审查表" in wb.sheetnames else None
        if preferred is not None:
            worksheets.append(preferred)
        worksheets.extend([ws for ws in wb.worksheets if ws is not preferred])
        for ws in worksheets:
            for r in range(1, min(ws.max_row, 30) + 1):
                values = [cell.value for cell in ws[r]]
                text_values = [str(v).strip() if v is not None else "" for v in values]
                if "claim ID" in text_values and REVIEW_COL["action"] in text_values and REVIEW_COL["manual_need"] in text_values:
                    best_sheet = ws
                    header_row = r
                    headers = text_values
                    break
            if best_sheet is not None:
                break
        if best_sheet is None or header_row is None:
            raise SystemExit("[ERROR] cannot locate claim review header row in xlsx")
        rows: list[dict[str, Any]] = []
        for r in range(header_row + 1, best_sheet.max_row + 1):
            row: dict[str, Any] = {}
            empty = True
            for c, header in enumerate(headers, 1):
                if not header:
                    continue
                value = best_sheet.cell(r, c).value
                if value is not None and str(value).strip():
                    empty = False
                row[header] = clean(str(value)) if value is not None else ""
            if not empty and row.get("claim ID"):
                rows.append(row)
        return rows
    raise SystemExit("[ERROR] --claim-review-table/--claim-review-rows must be .xlsx or .json")


def review_decision(row: dict[str, Any]) -> tuple[bool, str, str, str]:
    action = clean(row.get(REVIEW_COL["action"], "")) or "\u4fdd\u7559"
    manual_need = clean(row.get(REVIEW_COL["manual_need"], "")) or "\u6682\u4e0d\u786e\u5b9a"
    status = ""
    skip_reason = ""
    if action == "\u5220\u9664":
        return False, "\u8df3\u8fc7\uff1a\u4eba\u5de5\u5220\u9664", action, manual_need
    if manual_need == "\u662f":
        return True, "\u9636\u6bb5B\u5f85\u5339\u914d", action, manual_need
    if manual_need == "\u4ec5\u80cc\u666f\u5f15\u7528":
        return True, "\u9636\u6bb5B\u5f85\u5339\u914d\uff08\u80cc\u666f\uff09", action, manual_need
    if manual_need == "\u5426":
        return False, "\u8df3\u8fc7\uff1a\u4eba\u5de5\u786e\u8ba4\u4e0d\u9700\u8981\u5f15\u7528", action, manual_need
    return False, "\u6682\u7f13\uff1a\u9700\u4eba\u5de5\u786e\u8ba4", action, manual_need


def claim_from_review_row(row: dict[str, Any], parsed_by_id: dict[str, dict[str, Any]], domain_profile: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    claim_id = clean(row.get("claim ID", ""))
    approved, status, action, manual_need = review_decision(row)
    original_claim = clean(row.get(REVIEW_COL["original_claim"], ""))
    edited_claim = clean(row.get(REVIEW_COL["edited_claim"], ""))
    manual_intent = clean(row.get(REVIEW_COL.get("manual_intent", ""), ""))
    reviewed_roles_text = clean(row.get(REVIEW_COL.get("evidence_roles", ""), "") or row.get("证据角色需求，简写", ""))
    base = dict(parsed_by_id.get(claim_id, {}))
    if not original_claim:
        original_claim = clean(base.get("claim", ""))
    skip = {
        "claim_id": claim_id,
        "original_claim": original_claim,
        "manual_action": action,
        "manual_citation_need": manual_need,
        "stage_b_status": status,
    }
    if not approved:
        skip["skip_reason"] = status
        return None, skip
    match_text = edited_claim or original_claim
    if not match_text:
        skip["skip_reason"] = "\u8df3\u8fc7\uff1aclaim \u6587\u672c\u4e3a\u7a7a"
        return None, skip
    source = "\u4eba\u5de5\u4fee\u6539" if edited_claim else "\u81ea\u52a8\u539f\u59cb"
    if not base:
        base = {
            "claim_id": claim_id,
            "paragraph_index": row.get("\u6bb5\u843d\u7f16\u53f7", ""),
            "section": row.get("\u7ae0\u8282\u4f4d\u7f6e", ""),
        }
    ctype = claim_type(match_text)
    if manual_need == "\u4ec5\u80cc\u666f\u5f15\u7528":
        ctype = "\u80cc\u666f"
    q = query_groups(match_text, domain_profile)
    detected_intent, detected_roles, next_suggestion = citation_intent_v33(match_text, ctype, q)
    auto_intent = clean(row.get(REVIEW_COL.get("auto_intent", ""), "")) or detected_intent
    final_intent = manual_intent or auto_intent
    roles = roles_from_text(reviewed_roles_text) or detected_roles
    q["retrieval_terms"] = list(dict.fromkeys(q.get("all_terms", []) + role_query_terms(match_text, roles)))[:48]
    base.update({
        "claim_id": claim_id,
        "claim": match_text,
        "claim_core": core_sentence(match_text),
        "claim_type": ctype,
        "citation_intent": final_intent,
        "auto_citation_intent": auto_intent,
        "manual_citation_intent": manual_intent,
        "final_citation_intent": final_intent,
        "evidence_roles": roles,
        "evidence_role_needs": roles_to_text(roles),
        "next_matching_suggestion": next_suggestion,
        "concepts": q,
        "needs_external_citation": True,
        "internal_data_warning": clean(base.get("internal_data_warning", "")),
        "claim_source": source,
        "claim_review_status": status,
        "manual_action": action,
        "manual_citation_need": manual_need,
        "skip_reason": "",
        "original_claim": original_claim,
        "matching_claim": match_text,
        "manual_merge_split_note": clean(row.get(REVIEW_COL["merge_split"], "")),
        "manual_note": clean(row.get(REVIEW_COL["note"], "")),
    })
    return base, None


def approved_claims_from_review(review_rows: list[dict[str, Any]], parsed_claims: list[dict[str, Any]], domain_profile: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    parsed_by_id = {str(c.get("claim_id", "")): c for c in parsed_claims}
    approved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for row in review_rows:
        claim, skip = claim_from_review_row(row, parsed_by_id, domain_profile)
        if claim is not None:
            approved.append(claim)
        if skip is not None:
            skipped.append(skip)
    return approved, skipped


def stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def claim_text_hash(claim: dict[str, Any]) -> str:
    payload = json.dumps({
        "claim_id": claim.get("claim_id", ""),
        "claim": claim.get("claim", ""),
        "type": claim.get("claim_type", ""),
        "citation_intent": claim.get("final_citation_intent") or claim.get("citation_intent", ""),
        "evidence_roles": claim.get("evidence_roles", []),
        "evidence_role_needs": claim.get("evidence_role_needs", ""),
        "role_schema_version": ROLE_SCHEMA_VERSION,
    }, ensure_ascii=False, sort_keys=True)
    return stable_hash(payload)


def pdf_state_for_record(conn: sqlite3.Connection, record_number: str, passages: list[dict[str, Any]]) -> dict[str, Any]:
    row = conn.execute("SELECT pdf_path,pdf_size,pdf_mtime FROM pdf_documents WHERE record_number=?", (str(record_number),)).fetchone()
    pdf_path = ""
    pdf_size = 0
    pdf_mtime = 0.0
    if row:
        pdf_path = row["pdf_path"] or ""
        pdf_size = int(row["pdf_size"] or 0)
        pdf_mtime = float(row["pdf_mtime"] or 0.0)
    elif passages:
        pdf_path = passages[0].get("pdf_path", "") or ""
    if pdf_path:
        try:
            stat = Path(pdf_path).stat()
            pdf_size = int(stat.st_size)
            pdf_mtime = float(stat.st_mtime)
        except OSError:
            pass
    return {"pdf_path": pdf_path, "pdf_size": pdf_size, "pdf_mtime": pdf_mtime}


def passage_from_sql_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "passage_id": row["passage_id"],
        "record_number": row["record_number"],
        "page": row["page"],
        "section": row["section"],
        "text": row["text"],
        "pdf_path": row["pdf_path"],
        "is_title_page": bool(row["is_title_page"]),
        "is_reference_section": bool(row["is_reference_section"]),
        "tokens": (row["tokens"] or "").split(),
    }


def collect_reading_passages(conn: sqlite3.Connection, claim: dict[str, Any], record_number: str, top_passages: list[dict[str, Any]], limit: int = 14) -> list[dict[str, Any]]:
    idf = idf_for_terms(conn, claim_query_terms(claim))
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for passage in top_passages:
        pid = str(passage.get("passage_id", ""))
        if pid and pid not in seen:
            selected.append(passage)
            seen.add(pid)
    top_pages = {int(p.get("page", 0)) for p in top_passages if p.get("page")}
    scored: list[dict[str, Any]] = []
    for row in conn.execute("SELECT passage_id,record_number,page,section,text,pdf_path,is_title_page,is_reference_section,tokens FROM passages WHERE record_number=?", (str(record_number),)):
        item = passage_from_sql_row(row)
        pid = str(item.get("passage_id", ""))
        if pid in seen:
            continue
        score, hits, coverage = passage_score(claim, item, idf)
        page = int(item.get("page") or 0)
        adjacent = any(abs(page - p) <= 1 for p in top_pages)
        useful_section = item.get("section") in {"\u6458\u8981", "\u5f15\u8a00", "\u65b9\u6cd5", "\u7ed3\u679c", "\u7ed3\u8bba"}
        if score > 0 or adjacent or useful_section:
            item.update({"passage_score": round(score, 2), "matched_terms": hits, "coverage": coverage})
            scored.append(item)
    scored.sort(key=lambda x: (x.get("passage_score", 0), x.get("section") in {"\u65b9\u6cd5", "\u7ed3\u679c", "\u7ed3\u8bba", "\u6458\u8981"}, not x.get("is_title_page"), not x.get("is_reference_section")), reverse=True)
    for item in scored:
        if len(selected) >= limit:
            break
        pid = str(item.get("passage_id", ""))
        if pid not in seen:
            selected.append({k: v for k, v in item.items() if k != "tokens"})
            seen.add(pid)
    return selected[:limit]


def yes_no_partial(value: bool, partial: bool = False) -> str:
    if value:
        return "\u662f"
    if partial:
        return "\u90e8\u5206"
    return "\u5426"


def detect_terms_in_text(ntext: str, terms: list[str]) -> list[str]:
    found: list[str] = []
    for term in terms:
        if phrase_hit(ntext, term) and term not in found:
            found.append(term)
    return found


def key_sentences(text: str, terms: list[str], limit: int = 3) -> list[str]:
    result: list[str] = []
    nterms = [norm(t) for t in terms if t]
    for sentence in split_sentences(text):
        ns = norm(sentence)
        if any(t and t in ns for t in nterms):
            result.append(clean(sentence)[:280])
        if len(result) >= limit:
            break
    if not result:
        for sentence in split_sentences(text)[:limit]:
            if clean(sentence):
                result.append(clean(sentence)[:280])
    return result


def rule_based_paper_reading(record: dict[str, Any], claim: dict[str, Any], passages: list[dict[str, Any]], pdf_state: dict[str, Any], reading_scope: str, selected_ids: list[str]) -> dict[str, Any]:
    concepts = claim.get("concepts", {})
    joined = "\n".join(p.get("text", "") for p in passages)
    ntext = norm(" ".join([record_index_text(record), joined]))
    object_terms = concepts.get("entity", [])
    mechanism_terms = concepts.get("phenomenon", []) + concepts.get("relationship", [])
    context_terms = concepts.get("context", [])
    boundary_terms = concepts.get("boundary", [])
    quantitative = bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|m|cm|mm|km2|km|MPa|kPa|Pa|K|\u2103|C|d|h|m3|t|kg|mol)", claim.get("claim", "")))
    detected_object = detect_terms_in_text(ntext, object_terms)
    detected_mechanism = detect_terms_in_text(ntext, mechanism_terms)
    detected_context = detect_terms_in_text(ntext, context_terms)
    detected_boundary = detect_terms_in_text(ntext, boundary_terms)
    method_hits = detect_terms_in_text(ntext, ["field-scale simulation", "reaction kinetics", "finite volume method", "DSC", "model", "simulation", "experiment"])
    condition_hits = detect_terms_in_text(ntext, ["temperature", "pressure", "flow rate", "boundary condition", "operating condition"])
    scale_hits = detect_terms_in_text(ntext, ["field-scale simulation", "field-scale", "device scale", "lab scale", "upscaling"])
    limitations: list[str] = []
    if object_terms and not detected_object:
        limitations.append("\u672a\u660e\u786e\u547d\u4e2d claim \u7684\u7814\u7a76\u5bf9\u8c61")
    if mechanism_terms and not detected_mechanism:
        limitations.append("\u672a\u660e\u786e\u547d\u4e2d claim \u7684\u673a\u5236\u65b9\u5411")
    if boundary_terms and not detected_boundary:
        limitations.append("\u5c3a\u5ea6/\u8fb9\u754c\u6761\u4ef6\u672a\u5b8c\u5168\u5bf9\u9f50")
    if all(p.get("is_title_page") for p in passages) and passages:
        limitations.append("\u6240\u9009 passage \u4e3b\u8981\u6765\u81ea\u9898\u540d\u9875")
    if any(p.get("is_reference_section") for p in passages):
        limitations.append("\u5b58\u5728\u53c2\u8003\u6587\u732e\u5217\u8868\u547d\u4e2d")
    pages = sorted({int(p.get("page")) for p in passages if p.get("page")})
    sections = list(dict.fromkeys(p.get("section", "\u672a\u77e5") for p in passages))
    findings = key_sentences(joined, concept_query_terms(concepts)[:12], 4)
    role_eval = evaluate_candidate_roles(claim, record, passages)
    if role_eval.get("downgrade_reasons"):
        limitations.extend(role_eval.get("downgrade_reasons", []))
    reading = {
        "record_number": str(record.get("record_number", "")),
        "doi": record.get("doi", ""),
        "title": record.get("title", ""),
        "pdf_path": pdf_state.get("pdf_path", ""),
        "pdf_size": pdf_state.get("pdf_size", 0),
        "pdf_mtime": pdf_state.get("pdf_mtime", 0.0),
        "reading_version": READING_VERSION,
        "reading_scope": reading_scope,
        "selected_pages": pages,
        "selected_passage_ids": selected_ids,
        "selected_sections": sections,
        "study_object": "; ".join(detected_object) or "\u672a\u660e\u786e",
        "method_or_model": "; ".join(method_hits) or "\u672a\u660e\u786e",
        "experiment_or_simulation_conditions": "; ".join(condition_hits + method_hits) or "\u672a\u660e\u786e",
        "temperature_pressure_oxygen_conditions": "; ".join(condition_hits) or "\u672a\u660e\u786e",
        "scale_boundary": "; ".join(detected_boundary + scale_hits) or "\u672a\u660e\u786e",
        "mechanism_direction": "; ".join(detected_mechanism) or "\u672a\u660e\u786e",
        "key_findings": findings,
        "limitations": limitations,
        "evidence_summary": "\u57fa\u4e8e\u9898\u5f55\u548c\u672c\u5730 SQLite passage \u7684\u89d2\u8272\u5b9a\u5411\u89c4\u5219\u5316\u9605\u8bfb\uff1b\u672a\u8c03\u7528\u5916\u90e8 API\u3002",
        "quantitative_claim": quantitative,
        "role_schema_version": ROLE_SCHEMA_VERSION,
        "role_directed_reading_completed": bool(passages),
        "target_evidence_roles": role_eval.get("target_roles", []),
        "role_hits_by_role": role_eval.get("role_hits", {}),
        "role_passages": role_eval.get("role_passages", {}),
        "missing_key_roles": role_eval.get("missing_roles", []),
        "role_downgrade_reasons": role_eval.get("downgrade_reasons", []),
        "topic_only": role_eval.get("topic_only", False),
    }
    return reading


def support_grade_from_semantic(claim: dict[str, Any], reading: dict[str, Any], passages: list[dict[str, Any]], base_risks: list[str]) -> tuple[str, str, dict[str, str], list[str]]:
    concepts = claim.get("concepts", {})
    has_passages = bool(passages)
    has_body_passage = any(not p.get("is_title_page") and not p.get("is_reference_section") for p in passages)
    supports_object = reading.get("study_object") not in {"", "\u672a\u660e\u786e"}
    supports_mechanism = reading.get("mechanism_direction") not in {"", "\u672a\u660e\u786e"} or not concepts.get("phenomenon")
    supports_context = bool((reading.get("method_or_model") or "") != "\u672a\u660e\u786e" or (reading.get("experiment_or_simulation_conditions") or "") != "\u672a\u660e\u786e")
    supports_boundary = reading.get("scale_boundary") not in {"", "\u672a\u660e\u786e"} or not concepts.get("boundary")
    quantitative_needed = claim.get("claim_type") == "\u5b9a\u91cf\u7ed3\u8bba" or reading.get("quantitative_claim")
    joined = " ".join(p.get("text", "") for p in passages)
    quantitative_supported = (not quantitative_needed) or bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|m|cm|mm|km2|km|MPa|kPa|Pa|K|\u2103|C|d|h|m3|t|kg|mol)", joined))
    risks = list(dict.fromkeys(base_risks + list(reading.get("limitations", []))))
    missing_roles = list(reading.get("missing_key_roles", []))
    critical_missing = [r for r in missing_roles if r in {"method_component", "model_structure", "scale_workflow", "parameter_source", "validation_comparison"}]
    topic_only = bool(reading.get("topic_only"))
    fields = {
        "supports_object": yes_no_partial(supports_object),
        "supports_mechanism": yes_no_partial(supports_mechanism),
        "supports_context": yes_no_partial(supports_context),
        "supports_boundary": yes_no_partial(supports_boundary),
        "supports_quantitative_value": "\u4e0d\u9002\u7528" if not quantitative_needed else yes_no_partial(quantitative_supported),
    }
    if not has_passages:
        return "\u4ec5\u5143\u6570\u636e\u5019\u9009\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u672a\u5b8c\u6210 PDF passage \u6216\u8bed\u4e49\u9605\u8bfb\u6838\u67e5\uff0c\u4ec5\u80fd\u4f5c\u5143\u6570\u636e\u5019\u9009\u3002", fields, risks
    if not has_body_passage:
        return "\u4ec5\u5143\u6570\u636e\u5019\u9009\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u547d\u4e2d passage \u4e3b\u8981\u4e3a\u9898\u540d\u9875\u6216\u53c2\u8003\u6587\u732e\u5217\u8868\uff0c\u4e0d\u8db3\u4ee5\u4f5c\u4e3a\u6b63\u6587\u8bc1\u636e\u3002", fields, risks
    alignment_count = sum([supports_object, supports_mechanism, supports_context, supports_boundary])
    serious_risk = any("\u4e0d\u4e00\u81f4" in r or "\u4e0d\u80fd" in r or "\u9898\u540d\u9875" in r or "\u53c2\u8003\u6587\u732e" in r for r in risks)
    if topic_only:
        return "\u80cc\u666f\u652f\u6301\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u89d2\u8272\u5b9a\u5411\u9605\u8bfb\u663e\u793a\u5019\u9009\u53ea\u547d\u4e2d\u4e3b\u9898\uff0c\u672a\u8986\u76d6 claim \u6240\u9700\u7684\u5173\u952e\u8bc1\u636e\u89d2\u8272\u3002", fields, risks
    if critical_missing and alignment_count >= 1:
        return "\u80cc\u666f\u652f\u6301\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u6587\u732e\u6709\u4e3b\u9898\u76f8\u5173\u6027\uff0c\u4f46\u7f3a\u5c11\u5173\u952e\u8bc1\u636e\u89d2\u8272\uff1a" + roles_to_text(critical_missing), fields, risks
    if supports_object and supports_mechanism and supports_boundary and supports_context and quantitative_supported and not serious_risk and not missing_roles:
        return "\u5f3a\u652f\u6301\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u8bed\u4e49\u9605\u8bfb\u663e\u793a\u7814\u7a76\u5bf9\u8c61\u3001\u673a\u5236\u65b9\u5411\u3001\u4e0a\u4e0b\u6587/\u5c3a\u5ea6\u8fb9\u754c\u5747\u5bf9\u9f50\uff0c\u4e14\u8bc1\u636e\u6765\u81ea\u53ef\u6838\u67e5\u6b63\u6587 passage\u3002", fields, risks
    if alignment_count >= 2 and quantitative_supported:
        return "\u90e8\u5206\u652f\u6301\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u8bed\u4e49\u9605\u8bfb\u652f\u6301 claim \u7684\u4e3b\u8981\u5bf9\u8c61\u6216\u673a\u5236\uff0c\u4f46\u5c3a\u5ea6\u3001\u5de5\u51b5\u3001\u6a21\u578b\u6216\u5b9a\u91cf\u6761\u4ef6\u672a\u5b8c\u5168\u4e00\u81f4\u3002", fields, risks
    if alignment_count >= 1:
        return "\u80cc\u666f\u652f\u6301\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u6587\u732e\u53ea\u652f\u6301\u9886\u57df\u80cc\u666f\u6216\u5c40\u90e8\u6982\u5ff5\uff0c\u4e0d\u8db3\u4ee5\u652f\u6491\u5177\u4f53\u8bba\u65ad\u3002", fields, risks
    return "\u4e0d\u652f\u6301/\u4e0d\u5339\u914d\uff08\u9700\u4eba\u5de5\u786e\u8ba4\uff09", "\u5bf9\u8c61\u3001\u673a\u5236\u3001\u5c3a\u5ea6\u6216\u5de5\u51b5\u4e0e claim \u4e0d\u5339\u914d\u6216\u8bc1\u636e\u4e0d\u8db3\u3002", fields, risks


def semantic_assess_claim_paper(conn: sqlite3.Connection, claim: dict[str, Any], record: dict[str, Any], top_passages: list[dict[str, Any]], base_risks: list[str], stats: dict[str, Any]) -> dict[str, Any]:
    record_no = str(record.get("record_number", ""))
    c_hash = claim_text_hash(claim)
    reading_scope = f"claim:{c_hash}"
    selected = collect_reading_passages(conn, claim, record_no, top_passages)
    selected_ids = [str(p.get("passage_id", "")) for p in selected if p.get("passage_id")]
    top_ids = [str(p.get("passage_id", "")) for p in top_passages if p.get("passage_id")]
    pdf_state = pdf_state_for_record(conn, record_no, top_passages)
    reading_key_payload = json.dumps({"record_number": record_no, "reading_version": READING_VERSION, "reading_scope": reading_scope, "pdf_path": pdf_state.get("pdf_path", ""), "pdf_size": pdf_state.get("pdf_size", 0), "pdf_mtime": pdf_state.get("pdf_mtime", 0.0), "selected_passage_ids": selected_ids, "target_roles": claim_role_needs(claim), "role_schema_version": ROLE_SCHEMA_VERSION}, ensure_ascii=False, sort_keys=True)
    reading_cache_key = stable_hash(reading_key_payload)
    now = datetime.now(timezone.utc).isoformat()
    row = conn.execute("SELECT * FROM paper_reading_cache WHERE cache_key=?", (reading_cache_key,)).fetchone()
    if row:
        stats["paper_reading_cache_hits"] = stats.get("paper_reading_cache_hits", 0) + 1
        reading = json.loads(row["reading_json"] or "{}")
    else:
        stats["paper_reading_cache_misses"] = stats.get("paper_reading_cache_misses", 0) + 1
        reading = rule_based_paper_reading(record, claim, selected, pdf_state, reading_scope, selected_ids)
        conn.execute("""
          INSERT INTO paper_reading_cache(cache_key,record_number,doi,title,pdf_path,pdf_size,pdf_mtime,reading_version,reading_scope,selected_pages,selected_passage_ids,study_object,method_or_model,experiment_or_simulation_conditions,temperature_pressure_oxygen_conditions,scale_boundary,mechanism_direction,key_findings,limitations,evidence_summary,reading_json,created_at_utc,updated_at_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(cache_key) DO UPDATE SET updated_at_utc=excluded.updated_at_utc
        """, (reading_cache_key, record_no, record.get("doi", ""), record.get("title", ""), pdf_state.get("pdf_path", ""), pdf_state.get("pdf_size", 0), pdf_state.get("pdf_mtime", 0.0), READING_VERSION, reading_scope, json.dumps(reading.get("selected_pages", []), ensure_ascii=False), json.dumps(selected_ids, ensure_ascii=False), reading.get("study_object", ""), reading.get("method_or_model", ""), reading.get("experiment_or_simulation_conditions", ""), reading.get("temperature_pressure_oxygen_conditions", ""), reading.get("scale_boundary", ""), reading.get("mechanism_direction", ""), "\n".join(reading.get("key_findings", [])), "; ".join(reading.get("limitations", [])), reading.get("evidence_summary", ""), json.dumps(reading, ensure_ascii=False), now, now))
        conn.commit()
    assessment_payload = json.dumps({"claim_hash": c_hash, "record_number": record_no, "top_passage_ids": top_ids, "reading_cache_key": reading_cache_key, "reading_version": READING_VERSION, "assessment_version": ASSESSMENT_VERSION, "role_schema_version": ROLE_SCHEMA_VERSION, "target_roles": claim_role_needs(claim), "pdf_size": pdf_state.get("pdf_size", 0), "pdf_mtime": pdf_state.get("pdf_mtime", 0.0)}, ensure_ascii=False, sort_keys=True)
    assessment_id = stable_hash(assessment_payload)
    cached = conn.execute("SELECT * FROM claim_paper_assessments WHERE assessment_id=?", (assessment_id,)).fetchone()
    if cached:
        stats["claim_paper_assessment_hits"] = stats.get("claim_paper_assessment_hits", 0) + 1
        assessment = {
            "assessment_id": cached["assessment_id"],
            "reading_cache_key": reading_cache_key,
            "semantic_alignment_summary": cached["semantic_alignment_summary"] or "",
            "supports_object": cached["supports_object"] or "",
            "supports_mechanism": cached["supports_mechanism"] or "",
            "supports_context": cached["supports_context"] or "",
            "supports_boundary": cached["supports_boundary"] or "",
            "supports_quantitative_value": cached["supports_quantitative_value"] or "",
            "mismatch_risks": cached["mismatch_risks"] or "",
            "final_auto_support_grade": cached["final_auto_support_grade"] or "",
            "support_reason": cached["support_reason"] or "",
            "reading": reading,
        }
    else:
        stats["claim_paper_assessment_misses"] = stats.get("claim_paper_assessment_misses", 0) + 1
        final_grade, final_reason, fields, risks = support_grade_from_semantic(claim, reading, selected, base_risks)
        summary = f"\u5bf9\u8c61:{fields['supports_object']}\uff1b\u673a\u5236:{fields['supports_mechanism']}\uff1b\u4e0a\u4e0b\u6587:{fields['supports_context']}\uff1b\u5c3a\u5ea6/\u8fb9\u754c:{fields['supports_boundary']}\u3002"
        assessment = {
            "assessment_id": assessment_id,
            "reading_cache_key": reading_cache_key,
            "semantic_alignment_summary": summary,
            "supports_object": fields["supports_object"],
            "supports_mechanism": fields["supports_mechanism"],
            "supports_context": fields["supports_context"],
            "supports_boundary": fields["supports_boundary"],
            "supports_quantitative_value": fields["supports_quantitative_value"],
            "mismatch_risks": "; ".join(risks),
            "final_auto_support_grade": final_grade,
            "support_reason": final_reason,
            "reading": reading,
        }
        conn.execute("""
          INSERT INTO claim_paper_assessments(assessment_id,claim_id,claim_hash,record_number,reading_version,assessment_version,claim_text,reference_title,top_passage_ids,semantic_alignment_summary,supports_object,supports_mechanism,supports_context,supports_boundary,supports_quantitative_value,mismatch_risks,final_auto_support_grade,support_reason,manual_confirm_grade,created_at_utc,updated_at_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(assessment_id) DO UPDATE SET updated_at_utc=excluded.updated_at_utc
        """, (assessment_id, claim.get("claim_id", ""), c_hash, record_no, READING_VERSION, ASSESSMENT_VERSION, claim.get("claim", ""), record.get("title", ""), json.dumps(top_ids, ensure_ascii=False), assessment["semantic_alignment_summary"], assessment["supports_object"], assessment["supports_mechanism"], assessment["supports_context"], assessment["supports_boundary"], assessment["supports_quantitative_value"], assessment["mismatch_risks"], assessment["final_auto_support_grade"], assessment["support_reason"], "\u5f85\u786e\u8ba4", now, now))
        conn.commit()
    stats.setdefault("paper_reading_cache_keys_seen", set()).add(reading_cache_key)
    stats.setdefault("assessment_ids_seen", set()).add(assessment_id)
    assessment["completed"] = bool(selected)
    assessment["reading_version"] = READING_VERSION
    assessment["assessment_version"] = ASSESSMENT_VERSION
    return assessment


def grade_priority(grade: str) -> int:
    if grade.startswith("\u5f3a\u652f\u6301"):
        return 5
    if grade.startswith("\u90e8\u5206\u652f\u6301"):
        return 4
    if grade.startswith("\u80cc\u666f\u652f\u6301"):
        return 3
    if grade.startswith("\u4ec5\u5143\u6570\u636e"):
        return 2
    if grade.startswith("\u4e0d\u652f\u6301"):
        return 1
    return 0


def row_from_candidate(claim: dict[str, Any], record: dict[str, Any] | None, passages: list[dict[str, Any]], rank: int, grade: str, reason: str, risks: list[str], meta_hits: list[str], score: float, semantic: dict[str, Any] | None = None) -> dict[str, Any]:
    semantic = semantic or {}
    reading = semantic.get("reading", {}) if semantic else {}
    concepts = claim["concepts"]
    pages = "; ".join(f"\u7b2c {p['page']} \u9875" for p in passages)
    passage_text = "\n---\n".join(f"[{p.get('section','\u672a\u77e5')} | \u7b2c {p['page']} \u9875 | score {p.get('passage_score','')}] {p.get('text','')}" for p in passages)
    sections = "; ".join(dict.fromkeys(p.get("section", "\u672a\u77e5") for p in passages))
    pdf_path = passages[0].get("pdf_path", "") if passages else ""
    record = record or {}
    completed_semantic = bool(semantic.get("completed"))
    semantic_summary = reading.get("evidence_summary", "")
    if reading.get("key_findings"):
        semantic_summary = semantic_summary + "\n" + "\n".join(reading.get("key_findings", [])[:3])
    semantic_risks = semantic.get("mismatch_risks", "")
    if not semantic_risks and semantic.get("reading", {}).get("limitations"):
        semantic_risks = "; ".join(semantic["reading"].get("limitations", []))
    role_eval = reading.get("role_evaluation") or evaluate_candidate_roles(claim, record, passages)
    if reading.get("target_evidence_roles") is not None:
        role_eval = {**role_eval, "target_roles": reading.get("target_evidence_roles", []), "role_hits": reading.get("role_hits_by_role", {}), "missing_roles": reading.get("missing_key_roles", []), "role_passages": reading.get("role_passages", {}), "topic_only": reading.get("topic_only", False), "downgrade_reasons": reading.get("role_downgrade_reasons", [])}
    role_hits_text = "; ".join(f"{ROLE_LABELS.get(k,k)}: {', '.join(v[:4])}" for k, v in role_eval.get("role_hits", {}).items())
    role_passage_text = "\n---\n".join(f"{ROLE_LABELS.get(k,k)} => {v}" for k, v in role_eval.get("role_passages", {}).items())
    missing_role_text = roles_to_text(role_eval.get("missing_roles", []))
    role_downgrade_text = "; ".join(role_eval.get("downgrade_reasons", []))
    return {
        "\u5ba1\u6838\u72b6\u6001": "\u5f85\u786e\u8ba4",
        "claim ID": claim["claim_id"],
        "claim \u6765\u6e90": claim.get("claim_source", "\u672a\u7ecf\u5ba1\u9605\u8868"),
        "claim \u5ba1\u9605\u72b6\u6001": claim.get("claim_review_status", ""),
        "\u4eba\u5de5\u786e\u8ba4\u662f\u5426\u9700\u8981\u5f15\u7528": claim.get("manual_citation_need", ""),
        "\u8df3\u8fc7\u539f\u56e0": claim.get("skip_reason", ""),
        "\u539f\u59cb claim": claim.get("original_claim", claim.get("claim", "")),
        "\u5339\u914d\u7528 claim": claim.get("matching_claim", claim.get("claim", "")),
        "claim \u539f\u6587": claim["claim"],
        "claim \u6838\u5fc3\u53e5": claim["claim_core"],
        "claim \u7c7b\u578b": claim["claim_type"],
        "\u5f15\u7528\u610f\u56fe": claim["citation_intent"],
        "\u81ea\u52a8\u5f15\u7528\u610f\u56fe": claim.get("auto_citation_intent", ""),
        "\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe": claim.get("manual_citation_intent", ""),
        "\u8bc1\u636e\u89d2\u8272\u9700\u6c42": claim.get("evidence_role_needs", roles_to_text(claim_role_needs(claim))),
        "\u68c0\u7d22\u6982\u5ff5": "; ".join(concepts.get("all_terms", [])),
        "phenomenon": "; ".join(concepts.get("phenomenon", [])),
        "entity": "; ".join(concepts.get("entity", [])),
        "relationship": "; ".join(concepts.get("relationship", [])),
        "context": "; ".join(concepts.get("context", [])),
        "boundary": "; ".join(concepts.get("boundary", [])),
        "precise query": "; ".join(concepts.get("precise", [])),
        "synonym query": "; ".join(concepts.get("synonym", [])),
        "broad query": "; ".join(concepts.get("broad", [])),
        "\u63a8\u8350\u5e8f": rank if rank else "",
        "EndNote \u8bb0\u5f55\u53f7": record.get("record_number", ""),
        "DOI": record.get("doi", ""),
        "\u63a8\u8350\u6587\u732e": citation(record) if record else "",
        "\u671f\u520a": record.get("journal", ""),
        "\u5e74\u4efd": record.get("year", ""),
        "PDF \u8def\u5f84": pdf_path,
        "top passage \u9875\u7801": pages,
        "top passage \u6587\u672c": passage_text,
        "passage \u6240\u5c5e\u90e8\u5206": sections,
        "\u81ea\u52a8\u652f\u6301\u7b49\u7ea7": grade,
        "\u652f\u6301\u7406\u7531": reason,
        "\u4e0d\u5339\u914d\u98ce\u9669": "; ".join(risks),
        "\u5143\u6570\u636e\u547d\u4e2d\u8bcd": "; ".join(meta_hits),
        "\u5339\u914d\u5206\u6570": score,
        "\u5019\u9009\u6587\u732e\u89d2\u8272\u547d\u4e2d": role_hits_text,
        "\u7f3a\u5931\u8bc1\u636e\u89d2\u8272": missing_role_text,
        "\u662f\u5426\u53ea\u662f\u4e3b\u9898\u76f8\u5173": "\u662f" if role_eval.get("topic_only") else "\u5426",
        "\u662f\u5426\u7ec4\u4ef6\u7ea7\u8bc1\u636e": "\u662f" if "method_component" in role_eval.get("role_hits", {}) else "\u5426",
        "\u662f\u5426\u6a21\u578b\u7ed3\u6784\u8bc1\u636e": "\u662f" if "model_structure" in role_eval.get("role_hits", {}) else "\u5426",
        "\u662f\u5426\u5c3a\u5ea6/\u5de5\u4f5c\u6d41\u8bc1\u636e": "\u662f" if "scale_workflow" in role_eval.get("role_hits", {}) else "\u5426",
        "\u662f\u5426\u53c2\u6570/\u7269\u6027\u8bc1\u636e": "\u662f" if "parameter_source" in role_eval.get("role_hits", {}) else "\u5426",
        "\u964d\u7ea7\u539f\u56e0": role_downgrade_text,
        "\u662f\u5426\u5b8c\u6210\u8bed\u4e49\u9605\u8bfb": "\u662f" if completed_semantic else "\u5426",
        "\u8bed\u4e49\u9605\u8bfb\u7248\u672c": semantic.get("reading_version", ""),
        "\u89d2\u8272\u5b9a\u5411\u9605\u8bfb\u662f\u5426\u5b8c\u6210": "\u662f" if reading.get("role_directed_reading_completed") else "\u5426",
        "\u76ee\u6807\u8bc1\u636e\u89d2\u8272": roles_to_text(role_eval.get("target_roles", [])),
        "\u6bcf\u4e2a\u8bc1\u636e\u89d2\u8272\u7684\u547d\u4e2d\u60c5\u51b5": role_hits_text,
        "\u6bcf\u4e2a\u8bc1\u636e\u89d2\u8272\u5bf9\u5e94\u7684 top passage": role_passage_text,
        "\u56e0\u89d2\u8272\u7f3a\u5931\u5bfc\u81f4\u7684\u964d\u7ea7\u539f\u56e0": role_downgrade_text,
        "\u4e8c\u6b21\u5224\u7ea7\u662f\u5426\u7531\u89d2\u8272\u8bc1\u636e\u51b3\u5b9a": "\u662f" if (role_eval.get("missing_roles") or role_eval.get("topic_only")) else "\u5426",
        "\u8bed\u4e49\u9605\u8bfb\u6458\u8981": semantic_summary.strip(),
        "\u7814\u7a76\u5bf9\u8c61\u4e00\u81f4\u6027": semantic.get("supports_object", ""),
        "\u673a\u5236\u65b9\u5411\u4e00\u81f4\u6027": semantic.get("supports_mechanism", ""),
        "\u5c3a\u5ea6/\u5de5\u51b5\u4e00\u81f4\u6027": "; ".join(x for x in [semantic.get("supports_boundary", ""), semantic.get("supports_context", "")] if x),
        "\u5b9a\u91cf\u503c\u652f\u6301\u60c5\u51b5": semantic.get("supports_quantitative_value", ""),
        "\u8bed\u4e49\u4e0d\u5339\u914d\u98ce\u9669": semantic_risks,
        "\u4e8c\u6b21\u5224\u7ea7\u7ed3\u679c": semantic.get("final_auto_support_grade", "\u672a\u542f\u7528" if not semantic else ""),
        "\u4e8c\u6b21\u5224\u7ea7\u7406\u7531": semantic.get("support_reason", ""),
        "semantic assessment cache key": semantic.get("assessment_id", ""),
        "\u4eba\u5de5\u6838\u67e5\u8981\u70b9": "\u6838\u67e5\u7814\u7a76\u5bf9\u8c61\u3001\u673a\u5236\u65b9\u5411\u3001\u5c3a\u5ea6/\u8fb9\u754c\u6761\u4ef6\u3001\u5b9e\u9a8c\u6216\u6a21\u62df\u5de5\u51b5\u3001\u5b9a\u91cf\u5355\u4f4d\uff1b\u91cd\u70b9\u6838\u5bf9\u5019\u9009\u6587\u732e\u662f\u5426\u8986\u76d6\u6240\u9700\u8bc1\u636e\u89d2\u8272\uff0c\u4e0d\u8981\u4ec5\u51ed\u9898\u540d\u6216\u9996\u9875\u6458\u8981\u6279\u51c6\u3002",
        "\u4eba\u5de5\u786e\u8ba4\u7b49\u7ea7": "\u5f85\u786e\u8ba4",
        "\u5efa\u8bae\u63d2\u5165\u4f4d\u7f6e": suggested_insert_position(claim, semantic.get("final_auto_support_grade") or grade),
        "\u662f\u5426\u5efa\u8bae\u8865\u5145\u65b0\u6587\u732e": should_supplement(semantic.get("final_auto_support_grade") or grade, claim),
    }


def build_rows(claims: list[dict[str, Any]], records: list[dict[str, Any]], conn: sqlite3.Connection, max_candidates: int, top_passage_count: int, fetch_limit: int, semantic_read_top_n: int = 0) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    matches: list[dict[str, Any]] = []
    semantic_stats: dict[str, Any] = {
        "semantic_read_top_n": semantic_read_top_n,
        "paper_reading_cache_hits": 0,
        "paper_reading_cache_misses": 0,
        "claim_paper_assessment_hits": 0,
        "claim_paper_assessment_misses": 0,
        "paper_reading_cache_keys_seen": set(),
        "assessment_ids_seen": set(),
    }
    for claim in claims:
        terms = claim_query_terms(claim)
        passage_map = top_passages_for_claim_db(conn, claim, top_passage_count, fetch_limit)
        candidates: list[dict[str, Any]] = []
        for record in records:
            meta, meta_hits = metadata_score(record, terms)
            rec_no = str(record.get("record_number", ""))
            rec_passages = passage_map.get(rec_no, [])
            best_passage_score = rec_passages[0]["passage_score"] if rec_passages else 0.0
            role_bonus = role_score_adjustment(claim, record, rec_passages)
            combined = best_passage_score + meta * 0.35 + len(set(meta_hits)) * 0.25 + role_bonus
            if combined <= 0:
                continue
            grade, reason, risks = support_grade(claim, record, rec_passages, meta)
            candidates.append({"record": record, "meta_score": meta, "meta_hits": meta_hits, "passages": rec_passages, "combined_score": round(combined, 2), "role_bonus": round(role_bonus, 2), "grade": grade, "support_reason": reason, "risks": risks})
        candidates.sort(key=lambda c: (c["combined_score"], grade_priority(c["grade"]), c.get("role_bonus", 0.0), c["record"].get("year", "")), reverse=True)
        selected = candidates[:max_candidates]
        if claim["claim_type"] in {"\u672c\u7814\u7a76\u63cf\u8ff0", "\u4e0d\u5b9c\u5916\u90e8\u5f15\u7528\u7684\u6570\u636e/\u6a21\u578b\u8bf4\u660e"} and (not selected or selected[0]["combined_score"] < 18):
            selected = []
        if semantic_read_top_n > 0:
            for cand in selected[:semantic_read_top_n]:
                cand["semantic"] = semantic_assess_claim_paper(conn, claim, cand["record"], cand["passages"], cand["risks"], semantic_stats)
            selected.sort(key=lambda c: (grade_priority(c.get("semantic", {}).get("final_auto_support_grade") or c["grade"]), c["combined_score"], c.get("role_bonus", 0.0), c["record"].get("year", "")), reverse=True)
        if not selected:
            grade, reason, risks = support_grade(claim, None, [], 0.0)
            rows.append(row_from_candidate(claim, None, [], 0, grade, reason, risks, [], 0.0, None))
            matches.append({**claim, "candidates": []})
            continue
        match_candidates = []
        for pos, cand in enumerate(selected, 1):
            record = cand["record"]
            semantic = cand.get("semantic")
            rows.append(row_from_candidate(claim, record, cand["passages"], pos, cand["grade"], cand["support_reason"], cand["risks"], cand["meta_hits"], cand["combined_score"], semantic))
            match_candidates.append({
                "rank": pos,
                "record_number": record["record_number"],
                "reference": citation(record),
                "doi": record.get("doi", ""),
                "journal": record.get("journal", ""),
                "year": record.get("year", ""),
                "pdf_path": cand["passages"][0].get("pdf_path", "") if cand["passages"] else "",
                "top_passages": cand["passages"],
                "auto_grade": cand["grade"],
                "support_reason": cand["support_reason"],
                "risks": cand["risks"],
                "score": cand["combined_score"],
                "semantic_assessment": semantic or {},
            })
        matches.append({**claim, "candidates": match_candidates})
    semantic_stats["completed_semantic_reading_papers"] = len(semantic_stats.get("paper_reading_cache_keys_seen", set()))
    semantic_stats["claim_paper_assessments"] = len(semantic_stats.get("assessment_ids_seen", set()))
    semantic_stats.pop("paper_reading_cache_keys_seen", None)
    semantic_stats.pop("assessment_ids_seen", None)
    return rows, matches, semantic_stats


def count_returned_passages(matches: list[dict[str, Any]]) -> int:
    return sum(len(candidate.get("top_passages", [])) for claim in matches for candidate in claim.get("candidates", []))


def add_paragraph(body: ET.Element, text: str, style: str | None = None, bold: bool = False, page_break: bool = False) -> None:
    p = ET.Element(W + "p")
    if style:
        ppr = ET.SubElement(p, W + "pPr"); ET.SubElement(ppr, W + "pStyle").set(W + "val", style)
    if page_break:
        r_break = ET.SubElement(p, W + "r"); ET.SubElement(r_break, W + "br").set(W + "type", "page")
    r = ET.SubElement(p, W + "r")
    if bold: ET.SubElement(ET.SubElement(r, W + "rPr"), W + "b")
    t = ET.SubElement(r, W + "t"); t.set(XML_SPACE, "preserve"); t.text = text
    sect = body.find(W + "sectPr")
    if sect is not None: body.insert(list(body).index(sect), p)
    else: body.append(p)


def review_docx(source_path: Path, target_path: Path, matches: list[dict[str, Any]]) -> None:
    with zipfile.ZipFile(source_path) as src:
        root = ET.fromstring(src.read("word/document.xml")); body = root.find(W + "body")
        if body is None: raise RuntimeError("Cannot find DOCX body.")
        add_paragraph(body, "引用核查审查附录（v2）", "Heading1", True, True)
        add_paragraph(body, "自动生成：本附录只列出 EndNote 分组内的候选文献和 PDF passage 证据；未修改原稿正文或 EndNote 引用字段。所有支持等级均需人工确认。")
        for claim in matches:
            warning = f" | {claim['internal_data_warning']}" if claim.get("internal_data_warning") else ""
            add_paragraph(body, f"{claim['claim_id']} [{claim['claim_type']}] {claim['claim_core']}{warning}", "Heading2", True)
            if not claim.get("candidates"):
                add_paragraph(body, "未建议外部候选：该句可能属于本研究数据/模型设定，或库内未找到可核查证据。")
                continue
            for item in claim["candidates"]:
                add_paragraph(body, f"候选 {item['rank']} | EndNote #{item['record_number']} | {item['auto_grade']} | score {item['score']}", None, True)
                add_paragraph(body, item["reference"]); add_paragraph(body, f"支持理由：{item['support_reason']}")
                if item.get("risks"): add_paragraph(body, f"不匹配风险：{'; '.join(item['risks'])}")
                for passage in item.get("top_passages", [])[:2]: add_paragraph(body, f"Passage：{passage.get('section','未知')}，第 {passage.get('page')} 页，score {passage.get('passage_score')}：{passage.get('text','')[:700]}")
        xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist(): dst.writestr(item, xml if item.filename == "word/document.xml" else src.read(item.filename))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str] | None = None) -> None:
    if not fields: fields = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore"); writer.writeheader()
        for row in rows:
            out = row.copy()
            for key, value in out.items():
                if isinstance(value, (list, dict)): out[key] = json.dumps(value, ensure_ascii=False)
            writer.writerow(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only EndNote chapter citation audit v3.4 domain-gated role-aware")
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--endnote", required=True)
    parser.add_argument("--pdf-dir")
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--mode", choices=["direct", "match-approved"], default="direct", help="direct keeps legacy behavior; match-approved reads v3.4 claim-review rows and matches only approved claims")
    parser.add_argument("--claim-review-table", help="v3.4 claim_review_table.xlsx reviewed by the author")
    parser.add_argument("--claim-review-rows", help="v3.4 claim_review_rows.json reviewed by the author or simulated for testing")
    parser.add_argument("--domain-profile", help="Optional v3.4 chapter_domain_profile.json; defaults to the claim-review directory or output directory")
    parser.add_argument("--cache-dir", help="Project-level SQLite passage cache directory; defaults to <project>/04_cache/endnote_passage_index/<EndNote export stem>")
    parser.add_argument("--rebuild-pdf-cache", action="store_true", help="Delete and rebuild index.sqlite in --cache-dir")
    parser.add_argument("--max-candidates", type=int, default=3, choices=range(1, 9), metavar="1-8")
    parser.add_argument("--top-passages", type=int, default=3, choices=range(1, 6), metavar="1-5")
    parser.add_argument("--semantic-read-top-n", type=int, default=5, choices=range(0, 9), metavar="0-8", help="Rule-based local semantic reading for top N candidates per approved claim; 0 disables")
    parser.add_argument("--segment-chars", type=int, default=260)
    parser.add_argument("--pdf-max-pages", type=int, default=40, help="0 means all pages")
    parser.add_argument("--passage-chars", type=int, default=650)
    parser.add_argument("--passage-fetch-limit", type=int, default=2500, help="Maximum matching indexed passages fetched per claim before reranking")
    parser.add_argument("--allow-nonempty-outdir", action="store_true")
    parser.add_argument("--semantic", action="store_true", help="Compatibility flag; v3.2 semantic reading is controlled by --semantic-read-top-n and remains local only.")
    args = parser.parse_args()
    chapter = Path(args.chapter).resolve()
    endnote = Path(args.endnote).resolve()
    outdir = Path(args.outdir).resolve()
    pdf_dir = normalise_pdf_dir(Path(args.pdf_dir).resolve()) if args.pdf_dir else None
    if not chapter.is_file() or chapter.suffix.lower() != ".docx":
        raise SystemExit("[ERROR] --chapter must be an existing .docx")
    if not endnote.is_file() or endnote.suffix.lower() not in {".xml", ".ris"}:
        raise SystemExit("[ERROR] --endnote must be an existing XML or RIS export")
    if pdf_dir and not pdf_dir.is_dir():
        raise SystemExit("[ERROR] --pdf-dir must be an existing directory or EndNote .Data folder")
    if not pdf_dir and endnote.suffix.lower() == ".xml":
        roots = database_pdf_roots(endnote)
        if roots:
            pdf_dir = roots[0]
    if outdir.exists() and any(outdir.iterdir()) and not args.allow_nonempty_outdir:
        raise SystemExit("[ERROR] --outdir is non-empty; choose a new directory or pass --allow-nonempty-outdir")
    outdir.mkdir(parents=True, exist_ok=True)

    review_path_text = args.claim_review_table or args.claim_review_rows
    domain_profile, domain_profile_source = load_or_build_domain_profile_for_audit(chapter, outdir, review_path_text or "", args.domain_profile or "")

    raw = parse_xml(endnote) if endnote.suffix.lower() == ".xml" else parse_ris(endnote)
    records = dedupe(raw)
    parsed_claims = claims_from_docx(chapter, args.segment_chars, domain_profile)
    if not records:
        raise SystemExit("[ERROR] No usable EndNote records parsed")
    if not parsed_claims:
        raise SystemExit("[ERROR] No citable chapter claims parsed")

    review_rows: list[dict[str, Any]] = []
    skipped_claims: list[dict[str, Any]] = []
    review_source = ""
    matching_mode = args.mode
    if review_path_text:
        matching_mode = "match-approved"
    if matching_mode == "match-approved":
        if not review_path_text:
            raise SystemExit("[ERROR] --mode match-approved requires --claim-review-table or --claim-review-rows")
        review_path = Path(review_path_text).resolve()
        if not review_path.is_file():
            raise SystemExit("[ERROR] claim review file does not exist")
        review_source = str(review_path)
        review_rows = read_claim_review_rows(review_path)
        claims, skipped_claims = approved_claims_from_review(review_rows, parsed_claims, domain_profile)
        if not claims:
            raise SystemExit("[ERROR] No claims were approved for Stage B matching")
    else:
        claims = parsed_claims
        for claim in claims:
            claim.setdefault("claim_source", "未经审阅表")
            claim.setdefault("claim_review_status", "direct")
            claim.setdefault("manual_citation_need", "")
            claim.setdefault("original_claim", claim.get("claim", ""))
            claim.setdefault("matching_claim", claim.get("claim", ""))

    pdfs = sorted(pdf_dir.rglob("*.pdf")) if pdf_dir else []
    cache_dir = default_cache_dir_for_endnote(endnote, args.cache_dir)
    if pdfs:
        conn, index_meta = build_or_update_sqlite_index(records, pdfs, cache_dir, args.pdf_max_pages, args.passage_chars, args.rebuild_pdf_cache)
    else:
        conn = connect_passage_db(cache_dir)
        init_passage_db(conn)
        upsert_records(conn, records)
        index_meta = {"cache_dir": str(cache_dir), "index_db": str(cache_dir / "index.sqlite"), "passages": 0, "records_with_located_pdf": 0, "pdf_errors": {}, "pdf_files_available": 0}

    semantic_top_n = max(0, int(args.semantic_read_top_n))
    effective_max_candidates = max(args.max_candidates, semantic_top_n if semantic_top_n > 0 else args.max_candidates)
    rows, matches, semantic_stats = build_rows(claims, records, conn, effective_max_candidates, args.top_passages, args.passage_fetch_limit, semantic_top_n)
    semantic_unique_records = len({str(candidate.get("record_number", "")) for match in matches for candidate in match.get("candidates", []) if candidate.get("semantic_assessment") and candidate.get("record_number")})
    conn.close()

    review_suffix = "citation_audit_v3_4_review" if matching_mode == "match-approved" else "citation_audit_v3_4_direct_review"
    review = outdir / f"{chapter.stem}_{review_suffix}.docx"
    review_docx(chapter, review, matches)
    claim_fields = ["claim_id", "paragraph_index", "section", "claim", "claim_core", "claim_type", "citation_intent", "auto_citation_intent", "manual_citation_intent", "final_citation_intent", "evidence_role_needs", "next_matching_suggestion", "needs_external_citation", "internal_data_warning", "claim_source", "claim_review_status", "manual_citation_need", "original_claim", "matching_claim", "concepts"]
    write_csv(outdir / "claim_segments.csv", claims, claim_fields)
    (outdir / "claim_segments.json").write_text(json.dumps(claims, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "citation_matching_rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    if skipped_claims:
        (outdir / "skipped_claims.json").write_text(json.dumps(skipped_claims, ensure_ascii=False, indent=2), encoding="utf-8")

    audit = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "tool": f"endnote-citation-audit v3.4 {matching_mode}",
        "readonly_guarantee": "No .enl, .Data, source DOCX or existing Word citation field was modified. PDF passage text and semantic-reading cache are stored only in the project cache index.sqlite.",
        "source_files": {
            "chapter": {"path": str(chapter), "sha256": digest(chapter)},
            "endnote_export": {"path": str(endnote), "sha256": digest(endnote)},
            "pdf_dir": str(pdf_dir) if pdf_dir else "",
            "claim_review": review_source,
            "domain_profile": domain_profile_source,
        },
        "counts": {
            "parsed_records": len(raw),
            "unique_records": len(records),
            "chapter_claims_parsed": len(parsed_claims),
            "claim_review_rows": len(review_rows),
            "claims": len(claims),
            "approved_claims_matched": len(claims),
            "skipped_claims": len(skipped_claims),
            "pdf_files": len(pdfs),
            "pdf_records_located": index_meta.get("records_with_located_pdf", 0),
            "pdf_records_indexed_with_passages": index_meta.get("records_indexed_with_passages", 0),
            "pdf_passages": index_meta.get("passages", 0),
            "candidate_rows": len(rows),
            "top_passages_returned": count_returned_passages(matches),
            "internal_or_no_external_claims": sum(1 for c in parsed_claims if not c.get("needs_external_citation")),
            "completed_semantic_unique_records": semantic_unique_records,
            "completed_semantic_reading_papers": semantic_stats.get("completed_semantic_reading_papers", 0),
            "claim_paper_assessments": semantic_stats.get("claim_paper_assessments", 0),
            "paper_reading_cache_hits": semantic_stats.get("paper_reading_cache_hits", 0),
            "paper_reading_cache_misses": semantic_stats.get("paper_reading_cache_misses", 0),
            "claim_paper_assessment_hits": semantic_stats.get("claim_paper_assessment_hits", 0),
            "claim_paper_assessment_misses": semantic_stats.get("claim_paper_assessment_misses", 0),
        },
        "domain_profile": {
            "profile_version": domain_profile.get("profile_version", ""),
            "query_schema_version": QUERY_SCHEMA_VERSION,
            "source": domain_profile_source,
            "detected_primary_domains": domain_profile.get("detected_primary_domains", []),
            "detected_secondary_domains": domain_profile.get("detected_secondary_domains", []),
            "allowed_broad_terms": domain_profile.get("allowed_broad_terms", []),
            "suppressed_broad_terms": domain_profile.get("suppressed_broad_terms", []),
        },
        "claim_review_gate": {
            "mode": matching_mode,
            "source": review_source,
            "rule": "Only rows whose manual action is not delete and whose manual citation need is yes or background-only are matched. Stage-B status is recomputed and does not need manual editing.",
            "skipped_claims": skipped_claims,
        },
        "pdf_index": index_meta,
        "semantic_reading": {
            "enabled": semantic_top_n > 0,
            "reading_version": READING_VERSION,
            "assessment_version": ASSESSMENT_VERSION,
            **semantic_stats,
            "external_api_used": False,
            "method": "Local role-directed rule-based reading from SQLite top passages plus relevant same-paper passages only; no full PDFs are loaded into model context.",
            "role_schema_version": ROLE_SCHEMA_VERSION,
            "query_schema_version": QUERY_SCHEMA_VERSION,
        },
        "warnings": [
            "所有自动支持等级和二次判级均为需人工确认的审查标签，不等同于论文结论已经证实该 claim。",
            "强支持只在语义阅读显示研究对象、机制方向和边界条件均对齐时才允许出现；默认保守。",
            "PDF passage 全文索引和语义阅读缓存仅写入项目级 index.sqlite，不写入 EndNote .enl 或 .Data。",
        ] + (["未找到 PDF 目录；证据仅来自题录/摘要，不能进行 passage 核查。"] if not pdfs else []),
        "claims": matches,
    }
    (outdir / "audit_data.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Citation-audit v3.4 package created ({matching_mode}):")
    for path in [outdir / "audit_data.json", outdir / "claim_segments.csv", outdir / "claim_segments.json", outdir / "citation_matching_rows.json", outdir / "skipped_claims.json", review]:
        if path.exists():
            print(f"  {path}")
    print(f"[OK] Project PDF passage and semantic cache: {cache_dir / 'index.sqlite'}")
    print("[NEXT] Build citation_matching_table.xlsx with build_workbook.py match, then review candidates manually.")


if __name__ == "__main__":
    main()
