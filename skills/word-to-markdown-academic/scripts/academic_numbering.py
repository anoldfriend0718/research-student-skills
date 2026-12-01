#!/usr/bin/env python3
"""Conservative author-marker and numeric bibliography repair; stdlib only.

Numbers are never reassigned. Source DOCX inspection is read-only evidence;
field payloads and manuscript prose are not copied into the report.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile


SUP_RE = re.compile(r"<sup>([^<>\n]+)</sup>", re.I)
NUMERIC_RE = re.compile(r"\d+(?:\s*[–—-]\s*\d+)?(?:\s*[,;，；]\s*\d+(?:\s*[–—-]\s*\d+)?)*")
HEADER_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
ENTRY_RE = re.compile(
    r"^\s{0,3}(?P<heading>#{1,6}\s+)?(?P<bold>\*\*)?"
    r"(?:\\?\[(?P<bracket>\d+)\\?\]|(?P<decimal>\d+)[.)]?)"
    r"(?P<labelbold>\*\*)?\s+(?P<body>.+?)\s*$"
)
ANCHOR_RE = re.compile(r'<a\s+id=["\'](ref-\d+)["\']\s*>\s*</a>\s*$', re.I)
MARKERS = "*\u2020\u2021"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def masked_text(text: str) -> str:
    """Mask code/math while preserving offsets and line numbers for diagnostics."""
    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group())

    # Consume fences first, including unclosed fences and longer closing fences.
    fence: tuple[str, int] | None = None
    lines = []
    for line in text.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})([^\r\n]*)", line)
        protected = fence is not None or bool(marker) or bool(re.match(r"^(?: {4}|\t)", line))
        if fence and marker and marker[1][0] == fence[0] and len(marker[1]) >= fence[1] and not marker[2].strip():
            fence = None
        elif fence is None and marker:
            fence = marker[1][0], len(marker[1])
        lines.append(re.sub(r"[^\n]", " ", line) if protected else line)
    text = "".join(lines)
    text = re.sub(r"(`+)[^\n]*?\1", blank, text)
    text = re.sub(r"(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$", blank, text)
    text = re.sub(r"(?<!\\)\$(?!\$)[^\n$]*?(?<!\\)\$", blank, text)
    text = re.sub(r"\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]", blank, text)
    return text


def section_title(line: str) -> tuple[int, str]:
    match = HEADER_RE.match(line)
    level, title = (len(match[1]), match[2]) if match else (2, line.strip())
    title = title.strip("* ")
    title = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", title)
    return level, title.rstrip(":：").casefold()


def reference_scope(text: str, references_line: int | None = None) -> tuple[int, int] | None:
    """Return zero-based heading/end indexes for an explicit reference section."""
    lines = text.splitlines()
    masked = masked_text(text).splitlines()
    starts = [references_line - 1] if references_line else range(len(lines))
    for index in starts:
        if not 0 <= index < len(lines):
            raise ValueError("--references-line must be a 1-based line inside the Markdown")
        level, title = section_title(masked[index])
        if references_line or title in {"references", "bibliography", "参考文献"}:
            for end in range(index + 1, len(lines)):
                heading = HEADER_RE.match(masked[end])
                if not heading:
                    continue
                if section_title(masked[end])[1] in {"references", "bibliography", "参考文献"}:
                    # Paired Chinese/English headings describe the same section.
                    continue
                entry = ENTRY_RE.match(masked[end])
                # Misstyled entries normally include bibliographic punctuation/year.
                plausible_entry = entry and (
                    entry["bracket"] or re.search(r"\b(?:18|19|20|21)\d{2}\b|doi\b|https?://", entry["body"], re.I)
                )
                if len(heading[1]) <= level and not plausible_entry:
                    return index, end
            return index, len(lines)
    return None


def frontmatter_end(text: str, scope: tuple[int, int] | None = None) -> int:
    for index, line in enumerate(masked_text(text).splitlines()):
        _, title = section_title(line)
        if title in {"abstract", "摘要", "introduction", "引言"}:
            return index
        if index and HEADER_RE.match(line) and re.match(r"\d+[.)]?\s+", HEADER_RE.match(line)[2]):
            return index
    return min(scope[0] if scope else 40, 40)


def parse_numbers(group: str) -> set[int]:
    """Expand only in diagnostics; reject pathological or reversed ranges."""
    if not NUMERIC_RE.fullmatch(group.strip()):
        raise ValueError("not a numeric citation group")
    numbers: set[int] = set()
    for part in re.split(r"[,;，；]", group):
        ends = [int(value) for value in re.split(r"[–—-]", part)]
        if any(value < 1 for value in ends):
            raise ValueError("citation/reference labels must be positive")
        if len(ends) == 2:
            first, last = ends
            if last < first or last - first > 10000:
                raise ValueError("reversed or excessively large citation range")
            numbers.update(range(first, last + 1))
        else:
            numbers.add(ends[0])
    return numbers


def author_marker_context(line: str, match: re.Match[str]) -> bool:
    """Require a plausible name suffix; a front-page unit is not an author."""
    if HEADER_RE.match(line) or not re.fullmatch(r"[a-zA-Z0-9,; *†‡]+", match[1].strip()):
        return False
    prefix = line[:match.start()].rstrip()
    return bool(re.search(r"(?:\b[A-Z][A-Za-z'’.,-]*\s+){1,4}[A-Z][A-Za-z'’.-]*$|[\u4e00-\u9fff]{2,5}$", prefix))


def extract_entries(text: str, scope: tuple[int, int] | None) -> list[dict]:
    if not scope:
        return []
    lines = text.splitlines()
    masked = masked_text(text).splitlines()
    entries = []
    for index in range(scope[0] + 1, scope[1]):
        if not ENTRY_RE.match(masked[index]):
            continue
        match = ENTRY_RE.match(lines[index])
        assert match is not None
        body = match["body"]
        if match["bold"] and not match["labelbold"] and body.endswith("**"):
            body = body[:-2]
        label = match["bracket"] or match["decimal"]
        entries.append({"line": index + 1, "label": label,
                        "body": body, "heading": bool(match["heading"]),
                        "ordered_list": bool(match["decimal"]) and not match["heading"]})
    return entries


def audit_text(text: str, references_line: int | None = None) -> dict:
    scope = reference_scope(text, references_line)
    entries = extract_entries(text, scope)
    front_end = frontmatter_end(text, scope)
    labels = [int(entry["label"]) for entry in entries]
    issues: list[dict] = []

    def issue(code: str, line: int, message: str, severity: str = "warning") -> None:
        issues.append({"code": code, "line": line, "message": message, "severity": severity})

    counts = Counter(labels)
    if scope and not entries:
        issue("unrecognized_reference_labels", scope[0] + 1,
              "no explicit numeric entry labels recognized; inspect source and unsupported markup")
    for label, count in sorted(counts.items()):
        if count > 1:
            issue("duplicate_reference_label", next(e["line"] for e in entries if int(e["label"]) == label),
                  f"label {label} occurs {count} times; do not renumber", "error")
    if labels:
        absent = sorted(set(range(1, max(labels) + 1)) - set(labels)) if max(labels) <= 100000 else []
        if absent:
            issue("reference_label_gap", scope[0] + 1, f"missing labels: {absent}")
        if labels != sorted(labels):
            issue("reference_label_order", scope[0] + 1, "labels descend; preserve order pending source review")
    for entry in entries:
        if int(entry["label"]) < 1:
            issue("invalid_reference_label", entry["line"], "reference labels must be positive", "error")
        if entry["heading"]:
            issue("bibliography_heading", entry["line"], "entry is incorrectly exposed as a section heading")
        elif entry["ordered_list"]:
            issue("bibliography_ordered_list", entry["line"], "ordered-list labels may render with different numbers")
    clean = masked_text(text)
    lines = clean.splitlines()
    front = "\n".join(lines[:front_end])
    note_symbols = set()
    for line in front.splitlines():
        note = re.match(r"^\s*(?:<sup>)?\\?([*†‡])(?:</sup>)?\s+(.+)", line, re.I)
        if note and re.search(r"correspond|equal|contribut|共同|通讯|通信|贡献", note[2], re.I):
            note_symbols.add(note[1])
    superscripts = []
    cited: set[int] = set()
    for index, line in enumerate(lines):
        in_refs = scope and scope[0] < index < scope[1]
        for match in SUP_RE.finditer(line):
            value = match[1].strip()
            category = "unclassified"
            if index < front_end:
                confirmed_name = author_marker_context(line, match)
                affiliation_start = not line[:match.start()].strip()
                category = "frontmatter_marker" if confirmed_name or affiliation_start else "scientific_or_ambiguous"
                missing = (set(value) & set(MARKERS) - note_symbols) if confirmed_name else set()
                if missing:
                    issue("author_marker_without_note", index + 1, f"no matching frontmatter note for {sorted(missing)}")
                trailing = re.match(r"\s*(?:\\)?([*†‡])", line[match.end():])
                if trailing:
                    if confirmed_name and trailing[1] in note_symbols:
                        issue("split_author_marker", index + 1, "source-confirmed note marker is outside author superscript")
                    elif confirmed_name:
                        issue("ambiguous_author_marker", index + 1, "split marker has no matching note; left unchanged")
            elif in_refs:
                category = "bibliographic_content"
            elif NUMERIC_RE.fullmatch(value):
                previous = line[:match.start()].rstrip()
                # Word scientific superscripts are often directly attached to a symbol/unit.
                scientific = re.search(r"(?:\bsp|\bcm|\bmm|\bm|\bs|\bK|\bmol|\be|\bx|\by|\d+)$", previous)
                if scientific:
                    category = "scientific_or_ambiguous"
                else:
                    category = "numeric_citation_candidate"
                    try:
                        cited.update(parse_numbers(value))
                    except ValueError as exc:
                        issue("invalid_citation_group", index + 1, str(exc), "error")
            else:
                category = "scientific_or_ambiguous"
            superscripts.append({"line": index + 1, "text": value, "classification": category})
        if index < front_end or in_refs:
            continue
        # Exclude images, reference definitions and footnotes; do not alter source text.
        if re.match(r'^\s{0,3}\[\d+\]:\s+\S',line):
            continue  # A reference-link definition is not an in-text citation.
        for match in re.finditer(r"(?<!!)\[(\d+(?:\s*[–—-]\s*\d+)?(?:\s*[,;，；]\s*\d+(?:\s*[–—-]\s*\d+)?)*)\]", line):
            try:
                cited.update(parse_numbers(match[1]))
            except ValueError as exc:
                issue("invalid_citation_group", index + 1, str(exc), "error")
        for match in re.finditer(r'\bRefs?\.\s*(\d+(?:(?:\s*[,;–-]\s*|\s+and\s+)\d+)*)',line,re.I):
            try:
                cited.update(parse_numbers(re.sub(r'\s+and\s+',',',match[1],flags=re.I)))
            except ValueError as exc:
                issue("invalid_citation_group",index+1,str(exc),"error")
    if cited and not scope:
        issue("missing_reference_section", 1, "numeric citation candidates exist but no explicit bibliography section was found")
    if scope:
        dangling = sorted(cited - set(labels))
        if dangling:
            issue("dangling_numeric_citation", scope[0] + 1, f"citation candidates without entries: {dangling}", "error")
        uncited = sorted(set(labels) - cited)
        if uncited:
            issue("possibly_uncited_reference", scope[0] + 1, f"not found by conservative numeric scan: {uncited}")
    anchors = re.findall(r'<(?:a|span)\b[^>]*\bid=["\']([^"\']+)["\']', clean, re.I)
    for anchor, count in Counter(anchors).items():
        if count > 1:
            issue("duplicate_anchor", 1, f"anchor {anchor} occurs {count} times", "error")
    for entry in entries:
        anchor = f"ref-{entry['label']}"
        if anchor in anchors:
            preceding = [line.strip() for line in lines[:entry['line'] - 1] if line.strip()]
            if not preceding or not re.search(r'\bid=["\']' + re.escape(anchor) + r'["\']', preceding[-1]):
                issue("reference_anchor_position", entry["line"], f"existing {anchor} is not immediately before its entry; inspect target association")
    for index, line in enumerate(lines):
        for match in re.finditer(r"\]\(#(ref-\d+)\)", line):
            if match[1] not in anchors:
                issue("dangling_reference_link", index + 1, f"missing anchor: {match[1]}", "error")
    return {"reference_scope": [scope[0] + 1, scope[1]] if scope else None,
            "entries": entries, "citation_labels": sorted(cited), "superscripts": superscripts,
            "issues": issues, "statistics": {"reference_entries": len(entries), "frontmatter_end_line": front_end,
                                             "numeric_citation_labels": len(cited), "superscripts": len(superscripts)}}


def repair_text(text: str, references_line: int | None = None) -> tuple[str, list[dict]]:
    """Repair only verified structural classes; return a reviewable change log."""
    audit = audit_text(text, references_line)
    changes: list[dict] = []
    lines = text.splitlines(keepends=True)
    entries_by_line = {entry["line"]: entry for entry in audit["entries"]}
    counts = Counter(entry["label"] for entry in audit["entries"])
    clean_lines = masked_text(text).splitlines()
    front_end = audit["statistics"]["frontmatter_end_line"]
    allowed_lines = {item["line"] for item in audit["issues"] if item["code"] == "split_author_marker"}
    note_symbols = set()
    for line in clean_lines[:front_end]:
        note = re.match(r"^\s*(?:<sup>)?\\?([*†‡])(?:</sup>)?\s+(.+)", line, re.I)
        if note and re.search(r"correspond|equal|contribut|共同|通讯|通信|贡献", note[2], re.I):
            note_symbols.add(note[1])
    # Avoid Markdown nested inside sup: literal note symbols render consistently.
    split_re = re.compile(r"(<sup>)([a-zA-Z0-9,; *†‡]+)</sup>\s*\\?([*†‡])", re.I)
    all_anchors = set(re.findall(r'\bid=["\'](ref-\d+)["\']', text, re.I))
    result = []
    for index, line in enumerate(lines):
        newline = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        original = line.rstrip("\r\n")
        repaired = original
        if index < front_end and index + 1 in allowed_lines:
            def merge(match: re.Match[str]) -> str:
                # Require the exact source span to be visible outside code/math.
                source_sup = SUP_RE.match(original, match.start())
                if (match.group() not in clean_lines[index] or match[3] not in note_symbols
                        or not source_sup or not author_marker_context(original, source_sup)):
                    return match.group()
                return f"<sup>{match[2].rstrip().rstrip(',;')},{match[3]}</sup>"
            repaired = split_re.sub(merge, repaired)
            if repaired != original:
                changes.append({"line": index + 1, "kind": "author_marker_group"})
        entry = entries_by_line.get(index + 1)
        if entry:
            label, body = entry["label"], entry["body"]
            anchor = f"ref-{label}"
            prefix = ""
            # Duplicate source labels remain duplicates; don't invent duplicate IDs.
            if counts[label] == 1 and anchor not in all_anchors:
                prefix = f'<a id="{anchor}"></a>\n\n'
                all_anchors.add(anchor)
            repaired = f"{prefix}[{label}] {body}"
            if repaired != original:
                changes.append({"line": index + 1, "kind": "bibliography_label", "label": label})
        result.append(repaired + newline)
    return "".join(result), changes


def inspect_docx(path: Path) -> dict:
    """Count source fields/styles without exporting bibliographic field payloads."""
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
        styles = {}
        if "word/styles.xml" in archive.namelist():
            for style in ET.fromstring(archive.read("word/styles.xml")).findall(f"{W}style"):
                name = style.find(f"{W}name")
                styles[style.get(f"{W}styleId")] = name.get(f"{W}val", "") if name is not None else ""
        instructions = [item.text or "" for item in root.iter(f"{W}instrText")]
        instructions.extend(item.get(f"{W}instr", "") for item in root.iter(f"{W}fldSimple"))
        counts = Counter()
        # Join split instructions but retain boundaries to avoid confusing DATA with CITE.
        all_instructions = " ".join(instructions)
        for name in ("CITE.DATA", "CITE", "REFLIST"):
            counts[f"EN.{name}"] = len(re.findall(r"\bEN\." + re.escape(name) + r"(?![\w.])", all_instructions))
        paragraphs = []
        for index, paragraph in enumerate(root.iter(f"{W}p"), 1):
            style = paragraph.find(f"{W}pPr/{W}pStyle")
            style_name = styles.get(style.get(f"{W}val"), "") if style is not None else ""
            superscripts = []
            for run in paragraph.iter(f"{W}r"):
                align = run.find(f"{W}rPr/{W}vertAlign")
                if align is not None and align.get(f"{W}val") == "superscript":
                    superscripts.append("".join(item.text or "" for item in run.iter(f"{W}t")))
            if superscripts or "endnote" in style_name.casefold():
                paragraphs.append({"paragraph": index, "style": style_name, "superscript_runs": superscripts})
        return {"field_counts": dict(counts), "paragraph_evidence": paragraphs,
                "limitations": ["Run-level direct superscripts only; inherited styles require source inspection.",
                                "Field counts/style evidence do not certify reference identity or numbering."]}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", type=Path)
    parser.add_argument("--docx", type=Path, help="Optional read-only source evidence")
    parser.add_argument("--references-line", type=int, help="Verified reference heading (1-based)")
    parser.add_argument("--dry-run", action="store_true", help="Default: audit proposed changes only")
    parser.add_argument("--apply", action="store_true", help="Write a new derived file")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--json-report", type=Path)
    parser.add_argument("--strict", action="store_true", help="Nonzero exit on any unresolved audit issue")
    args = parser.parse_args()
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run are mutually exclusive")
    if args.apply and not args.output:
        parser.error("--apply requires -o NEW.md")
    protected = {args.markdown.resolve()}
    if args.docx:
        protected.add(args.docx.resolve())
    for name in ("output", "json_report"):
        path = getattr(args, name)
        if path and (path.resolve() in protected or path.exists()):
            parser.error(f"{name}: refusing source overwrite or existing path: {path}")
    if args.output and args.json_report and args.output.resolve() == args.json_report.resolve():
        parser.error("output and report must be distinct")
    original = args.markdown.read_text(encoding="utf-8-sig")
    try:
        candidate, changes = repair_text(original, args.references_line)
        before = audit_text(original, args.references_line)
        # A verified line override shifts only if earlier repairs insert lines (they don't).
        after = audit_text(candidate, args.references_line)
    except ValueError as exc:
        parser.error(str(exc))
    report = {"input": str(args.markdown.resolve()), "input_sha256": sha256(args.markdown),
              "mode": "apply" if args.apply else "dry-run", "changes": changes,
              "before": before, "after": after}
    if args.docx:
        report["source_docx"] = {"path": str(args.docx.resolve()), "sha256": sha256(args.docx),
                                 **inspect_docx(args.docx)}
    if args.apply:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            stream.write(candidate)
        report["output"] = str(args.output.resolve())
        report["output_sha256"] = sha256(args.output)
    if args.json_report:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        with args.json_report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    print(f"mode={report['mode']}; proposed_changes={len(changes)}; remaining_issues={len(after['issues'])}")
    for item in after["issues"]:
        print(f"{item['severity']}: L{item['line']} {item['code']}: {item['message']}")
    raise SystemExit(1 if args.strict and after["issues"] else 0)


if __name__ == "__main__":
    main()
