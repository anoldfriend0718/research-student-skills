#!/usr/bin/env python3
"""Offline validator for literature-fulltext-fetcher."""
from __future__ import annotations

import json
import os
import pathlib
import py_compile
import re
import subprocess
import sys
import tempfile

REQUIRED_FILES = [
    "SKILL.md",
    "agents/openai.yaml",
    "manifest.yaml",
    "references/workflow.zh-CN.md",
    "references/workflow.md",
    "references/routing-matrix.md",
    "references/troubleshooting.md",
    "references/testing.md",
    "scripts/route_literature_request.py",
    "scripts/validate_unified_skill.py",
]

EXPECTED_DELEGATES = {
    "cnki-live-session": "cnki-live-session-pdf-downloader",
    "publisher-live-session": "sciencedirect-live-session-fetcher",
    "academic-metadata-fulltext": "nature-downloader",
    "reader-postprocess": None,
    "manual-clarification": None,
}

ROUTE_CASES = [
    (["--url", "https://kns.cnki.net/kcms2/article/abstract?v=example"], "cnki-live-session"),
    (["--url", "https://www.sciencedirect.com/science/article/pii/example"], "publisher-live-session"),
    (["--url", "https://ieeexplore.ieee.org/document/example"], "publisher-live-session"),
    (["--query", "10.1038/example"], "academic-metadata-fulltext"),
    (["--query", "10.1126/science.example"], "academic-metadata-fulltext"),
    (["--query", "10.1016/j.cell.example"], "academic-metadata-fulltext"),
    (["--url", "https://arxiv.org/abs/example"], "academic-metadata-fulltext"),
    (["--url", "https://www.nature.com/articles/example", "--query", "download PDF"], "academic-metadata-fulltext"),
    (["--url", "https://doi.org/10.1038/example", "--query", "翻译全文"], "academic-metadata-fulltext"),
    (["--url", "https://www.sciencedirect.com/science/article/pii/example", "--query", "verify metadata"], "academic-metadata-fulltext"),
    (["--query", "download the IEEE article"], "publisher-live-session"),
    (["--query", "download IEEE 10.1109/example via my live browser"], "publisher-live-session"),
    (["--query", "paper title: Example Heat Transfer Study"], "academic-metadata-fulltext"),
    (["--query", "关键词检索：多孔介质传热"], "academic-metadata-fulltext"),
    (["--query", "精读并翻译 papers/paper.pdf"], "reader-postprocess"),
    (["--query", "translate the pasted text"], "reader-postprocess"),
    (["--query", "prepare a download"], "manual-clarification"),
    (["--url", "https://ieee.org.example.test/article"], "manual-clarification"),
    (["--url", "https://example.test/?ref=cnki.net"], "manual-clarification"),
]


def parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not match:
        raise ValueError("SKILL.md missing valid frontmatter")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


def run_route(script: pathlib.Path, args: list[str]) -> dict:
    proc = subprocess.run([sys.executable, str(script), *args], text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"route script failed for {args}: {proc.stderr}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"route script did not emit JSON for {args}: {proc.stdout}") from exc


def validate(skill_dir: pathlib.Path) -> list[str]:
    errors: list[str] = []
    for rel in REQUIRED_FILES:
        p = skill_dir / rel
        if not p.exists():
            errors.append(f"missing {rel}")
        elif p.stat().st_size == 0:
            errors.append(f"empty {rel}")

    skill_md = skill_dir / "SKILL.md"
    if skill_md.exists():
        try:
            text = skill_md.read_text(encoding="utf-8-sig")
            fm = parse_frontmatter(text)
            if fm.get("name") != "literature-fulltext-fetcher":
                errors.append(f"bad skill name: {fm.get('name')}")
            desc = fm.get("description", "")
            if not desc or "TODO" in desc:
                errors.append("bad description")
            if len(desc) > 1024:
                errors.append(f"description too long: {len(desc)}")
            if "TODO" in text or "[TODO" in text:
                errors.append("TODO remains in SKILL.md")
        except Exception as exc:
            errors.append(str(exc))

    manifest = skill_dir / "manifest.yaml"
    if manifest.exists():
        data = manifest.read_text(encoding="utf-8-sig")
        entries = re.findall(r"^  ([a-z-]+):\n    delegate_skill: ([a-z-]+)\n    reference: ([^\n]+)", data, re.M)
        manifest_delegates = {workflow: None if delegate == "null" else delegate for workflow, delegate, _ in entries}
        if len(entries) != len(EXPECTED_DELEGATES) or manifest_delegates != EXPECTED_DELEGATES:
            errors.append(f"unexpected manifest workflows or delegates: {manifest_delegates}")
        for workflow, _, ref in entries:
            if not (skill_dir / ref).is_file():
                errors.append(f"manifest reference missing for {workflow}: {ref}")

    for delegate in sorted({name for name in EXPECTED_DELEGATES.values() if name}):
        entry = skill_dir.parent / delegate / "SKILL.md"
        if not entry.is_file() or parse_frontmatter(entry.read_text(encoding="utf-8-sig")).get("name") != delegate:
            errors.append(f"delegate is missing or its frontmatter name differs: {delegate}")

    with tempfile.TemporaryDirectory() as compile_tmp:
        compile_dir = pathlib.Path(compile_tmp)
        for rel in ["scripts/route_literature_request.py", "scripts/validate_unified_skill.py"]:
            try:
                cfile = compile_dir / (pathlib.Path(rel).name + ".pyc")
                py_compile.compile(str(skill_dir / rel), cfile=str(cfile), doraise=True)
            except Exception as exc:
                errors.append(f"compile failed {rel}: {exc}")

    route_script = skill_dir / "scripts/route_literature_request.py"
    if route_script.is_file():
        def check_route(args: list[str], workflow: str) -> None:
            try:
                payload = run_route(route_script, args)
                if payload.get("workflow") != workflow or payload.get("delegate_skill") != EXPECTED_DELEGATES[workflow]:
                    errors.append(f"route {args} expected {workflow}/{EXPECTED_DELEGATES[workflow]}, got {payload}")
                ref = payload.get("next_reference")
                if not isinstance(ref, str) or not (skill_dir / ref).is_file():
                    errors.append(f"route {args} has invalid reference: {ref}")
                if not isinstance(payload.get("confidence"), (int, float)) or not payload.get("reason"):
                    errors.append(f"route {args} missing confidence or reason")
            except (AssertionError, OSError) as exc:
                errors.append(str(exc))

        for args, expected in ROUTE_CASES:
            check_route(args, expected)
        with tempfile.TemporaryDirectory() as tmp:
            queue = pathlib.Path(tmp)
            (queue / "download_queue.tsv").write_text("index\ttitle\n1\tExample\n", encoding="utf-8")
            (queue / "example.PDF").write_bytes(b"%PDF-1.4")
            check_route(["--input-dir", str(queue)], "reader-postprocess")
            (queue / "cnki_link_audit.tsv").write_text("index\tfinal_url\n1\texample\n", encoding="utf-8")
            check_route(["--input-dir", str(queue), "--url", "https://arxiv.org/abs/example"], "cnki-live-session")

    return errors


def main() -> int:
    skill_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    errors = validate(skill_dir)
    print(json.dumps({"skill_dir": str(skill_dir), "ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
