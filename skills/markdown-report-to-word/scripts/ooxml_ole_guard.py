"""Inspect Word OLE, audit package links, and copy verified TOC page caches.

This file is a byte-identical mirror in markdown-report-to-word and
word-native-edit. It runs from either skill with no cross-skill dependencies.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from shutil import copyfileobj
from tempfile import TemporaryFile
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from xml.parsers import expat
from zipfile import BadZipFile, ZipFile


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
O = "{urn:schemas-microsoft-com:office:office}"
V = "{urn:schemas-microsoft-com:vml}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DOCUMENT = "word/document.xml"
STORY = re.compile(r"word/(?:document|header[^/]*|footer[^/]*|footnotes|endnotes|comments|glossary/document)\.xml")


def _xml(data: bytes) -> ET.Element:
    if b"<!DOCTYPE" in data.replace(b"\x00", b""):
        raise ValueError("OOXML parts must not contain a document type declaration")
    return ET.fromstring(data)


def _members(package: ZipFile) -> set[str]:
    counts = Counter(package.namelist())
    duplicates = sorted(name for name, count in counts.items() if count > 1)
    if duplicates:
        raise ValueError(f"Ambiguous duplicate ZIP members: {duplicates}")
    return {item.filename for item in package.infolist() if not item.is_dir()}


def _rels_path(source: str) -> str:
    if not source:
        return "_rels/.rels"
    path = PurePosixPath(source)
    return str(path.parent / "_rels" / (path.name + ".rels"))


def _rels_source(path: str) -> str:
    if path == "_rels/.rels":
        return ""
    member = PurePosixPath(path)
    if member.parent.name != "_rels" or not member.name.endswith(".rels") or member.name == ".rels":
        raise ValueError("Relationship part is outside the OPC _rels layout")
    return str(member.parent.parent / member.name[:-5])


def _target_part(source: str, target: str) -> str:
    uri = urlsplit(target)
    if not target or uri.scheme or uri.netloc or uri.query or target.startswith("//"):
        raise ValueError("Expected an internal OPC part URI")
    path = unquote(uri.path, errors="strict")
    if "\\" in path or any(ord(char) < 32 for char in path):
        raise ValueError("Invalid character in OPC part URI")
    if not path:
        if source and uri.fragment:
            return source
        raise ValueError("Missing internal part path")
    parts = source.split("/")[:-1] if not path.startswith("/") else []
    for segment in path.lstrip("/").split("/"):
        if segment == "..":
            if not parts:
                raise ValueError("Relationship target escapes the package")
            parts.pop()
        elif not segment:
            raise ValueError("Empty segment in OPC part URI")
        elif segment != ".":
            parts.append(segment)
    if not parts:
        raise ValueError("Relationship target resolves to the package root")
    return "/".join(parts)


def _relations(package: ZipFile, path: str) -> list[ET.Element]:
    root = _xml(package.read(path))
    if root.tag != REL + "Relationships":
        raise ValueError("Invalid OPC relationship root")
    return root.findall(REL + "Relationship")


def audit_rels(path: Path) -> dict:
    """Check CRCs, internal relationships and media reachability. Never delete parts."""
    with ZipFile(path) as package:
        members = _members(package)
        bad_crc = package.testzip()
        if bad_crc is not None:
            return {"ok": False, "bad_crc": bad_crc}
        graph = defaultdict(set)
        errors = []
        external_count = 0
        internal_count = 0
        if _rels_path("") not in members:
            errors.append({"part": "_rels/.rels", "error": "Missing root relationship part"})
        for rels in sorted(name for name in members if name.endswith(".rels")):
            try:
                source = _rels_source(rels)
                relations = _relations(package, rels)
            except (ValueError, ET.ParseError) as exc:
                errors.append({"part": rels, "error": str(exc)})
                continue
            if source and source not in members:
                errors.append({"part": rels, "error": f"Missing source part: {source}"})
            ids = Counter(rel.get("Id") for rel in relations)
            for rel in relations:
                rid = rel.get("Id")
                target = rel.get("Target", "")
                try:
                    if not rid or ids[rid] != 1:
                        raise ValueError("Missing or duplicate relationship ID")
                    mode = rel.get("TargetMode", "Internal")
                    if mode == "External":
                        if not target:
                            raise ValueError("Missing external relationship target")
                        external_count += 1
                        continue
                    if mode != "Internal":
                        raise ValueError(f"Unsupported TargetMode: {mode}")
                    internal_count += 1
                    resolved = _target_part(source, target)
                    if resolved not in members:
                        raise ValueError(f"Missing target part: {resolved}")
                    graph[source].add(resolved)
                except ValueError as exc:
                    errors.append({"part": rels, "id": rid, "target": target, "error": str(exc)})
        reachable = {""}
        queue = [""]
        while queue:
            for part in graph[queue.pop()] - reachable:
                reachable.add(part)
                queue.append(part)
        orphan_parts = sorted(name for name in members - reachable
                              if name.startswith(("word/media/", "word/embeddings/")))
        return {
            "ok": not errors and not orphan_parts,
            "bad_crc": None,
            "internal_relationships": internal_count,
            "external_relationships": external_count,
            "relationship_errors": errors,
            "orphan_parts": orphan_parts,
        }


def _ancestor(node: ET.Element | None, tag: str, parents: dict[ET.Element, ET.Element]) -> ET.Element | None:
    while node is not None and node.tag != tag:
        node = parents.get(node)
    return node


def _inspect_ole(package: ZipFile) -> list[dict]:
    members = _members(package)
    if DOCUMENT not in members:
        raise ValueError(f"Missing {DOCUMENT}")
    story_parts = sorted((name for name in members if STORY.fullmatch(name)),
                         key=lambda name: (name != DOCUMENT, name))

    @lru_cache(maxsize=None)
    def fingerprint(part: str) -> str:
        digest = sha256()
        with package.open(part) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def linked_part(story: str, rels: dict, rid: str | None) -> dict:
        rel = rels.get(rid)
        if rel is None:
            return {"status": "missing_relationship", "sha256": None}
        if rel.get("TargetMode") == "External":
            return {"status": "external", "sha256": None}
        part = _target_part(story, rel.get("Target", ""))
        return {"status": "embedded" if part in members else "missing_part", "part": part,
                "sha256": fingerprint(part) if part in members else None}

    result = []
    for story in story_parts:
        root = _xml(package.read(story))
        objects = list(root.iter(O + "OLEObject"))
        if not objects:
            continue
        parents = {child: parent for parent in root.iter() for child in parent}
        paragraphs = {node: index for index, node in enumerate(root.iter(W + "p"), 1)}
        rels_path = _rels_path(story)
        entries = _relations(package, rels_path) if rels_path in members else []
        rels = {rel.get("Id"): rel for rel in entries}
        if None in rels or len(rels) != len(entries):
            raise ValueError(f"Missing or duplicate relationship ID in {rels_path}")
        for obj in objects:
            container = _ancestor(obj, W + "object", parents)
            shapes = list(container.iter(V + "shape")) if container is not None else []
            shape_id = obj.get("ShapeID")
            matching = [shape for shape in shapes if shape_id and shape_id in (shape.get("id"), shape.get(O + "spid"))]
            shapes = matching or shapes
            previews = []
            dimensions = []
            for shape in shapes:
                style = shape.get("style", "")
                properties = dict((name.strip().lower(), value.strip()) for name, value in
                                  (item.split(":", 1) for item in style.split(";") if ":" in item))
                dimensions.append({"width": properties.get("width", shape.get("width")),
                                   "height": properties.get("height", shape.get("height")), "style": style})
                for image in shape.iter(V + "imagedata"):
                    previews.append(linked_part(story, rels, image.get(R + "id") or image.get(O + "relid")))
            if container is not None and not previews:
                for image in container.iter(A + "blip"):
                    previews.append(linked_part(story, rels, image.get(R + "embed") or image.get(R + "link")))
            run = _ancestor(obj, W + "r", parents)
            position = run.find(f"{W}rPr/{W}position") if run is not None else None
            paragraph = _ancestor(obj, W + "p", parents)
            context = ("".join(text.text or "" for text in paragraph.iter(W + "t"))
                       if paragraph is not None else "")
            result.append({
                "index": len(result) + 1,
                "story": story,
                "paragraph": paragraphs.get(paragraph),
                "context": " ".join(context.split())[:160],
                "prog_id": obj.get("ProgID"),
                "type": obj.get("Type"),
                "payload": linked_part(story, rels, obj.get(R + "id") or obj.get(O + "relid")),
                "previews": previews,
                "shapes": dimensions,
                "position_half_points": position.get(W + "val") if position is not None else None,
            })
    return result


def inspect_ole(path: Path) -> list[dict]:
    """Return ordered OLE records, with content fingerprints independent of rId."""
    with ZipFile(path) as package:
        return _inspect_ole(package)


TOC_COMMAND = re.compile(r"\s*TOC(?=\s|$)", re.IGNORECASE)
PAGE_REF = re.compile(r'\s*PAGEREF\s+(?:"([^"]+)"|([^\s\\]+))', re.IGNORECASE)
PAGE_NUMBER = re.compile(r"(?:[0-9]+|[ivxlcdmIVXLCDM]+)")
OMIT_PAGE_SWITCH = re.compile(r"(?:^|\s)\\n(?=\s|$)", re.IGNORECASE)
PROTECTED = {W + name for name in ("object", "drawing", "pict", "del", "ins", "moveFrom", "moveTo")}


@dataclass(eq=False)
class Field:
    instruction: str = ""
    result: bool = False
    toc: dict[ET.Element, list[Token]] | None = None
    bookmark: str | None = None


@dataclass
class Token:
    node: ET.Element
    reference: Field
    protected: bool


@dataclass
class TocRow:
    title: str
    bookmark: str | None
    cache: list[ET.Element]

    @property
    def page(self) -> str:
        return "".join(node.text or "" for node in self.cache)


def _toc_tables(root: ET.Element) -> list[list[TocRow]]:
    stack: list[Field] = []
    tables = []

    def begin_result(current: Field) -> None:
        current.result = True
        if TOC_COMMAND.match(current.instruction):
            if any(item.toc is not None for item in stack[:-1]):
                raise ValueError("Nested TOC fields are unsupported")
            current.toc = {}
            tables.append(current.toc)
        match = PAGE_REF.match(current.instruction)
        if match:
            current.bookmark = match.group(1) or match.group(2)

    def walk(node: ET.Element, paragraph: ET.Element | None = None, protected: bool = False) -> None:
        if node.tag == W + "p":
            paragraph = node
        protected = protected or node.tag in PROTECTED
        if node.tag == W + "fldSimple":
            simple = Field(node.get(W + "instr", ""))
            stack.append(simple)
            begin_result(simple)
        elif node.tag == W + "fldChar":
            kind = node.get(W + "fldCharType")
            if kind == "begin":
                stack.append(Field())
            elif kind == "separate":
                if not stack or stack[-1].result:
                    raise ValueError("Invalid complex field separator")
                begin_result(stack[-1])
            elif kind == "end":
                if not stack:
                    raise ValueError("Unmatched complex field end")
                stack.pop()
        elif stack and node.tag == W + "instrText" and not stack[-1].result:
            stack[-1].instruction += node.text or ""
        elif stack and paragraph is not None and node.tag in (W + "t", W + "tab") and all(f.result for f in stack):
            toc = next((item.toc for item in reversed(stack) if item.toc is not None), None)
            if toc is not None:
                toc.setdefault(paragraph, []).append(Token(node, stack[-1], protected))
        for child in node:
            walk(child, paragraph, protected)
        if node.tag == W + "fldSimple":
            if not stack or stack.pop() is not simple:
                raise ValueError("Ambiguous field inside fldSimple")

    body = root.find(W + "body")
    if body is None:
        raise ValueError("Word document body is missing")
    walk(body)
    if stack:
        raise ValueError("Unclosed complex fields")
    bookmarks = Counter(node.get(W + "name") for node in body.iter(W + "bookmarkStart"))
    return [[_toc_row(tokens, bookmarks) for tokens in table.values()
             if any(token.node.tag == W + "tab" or (token.node.text or "").strip() for token in tokens)]
            for table in tables]


def _toc_row(tokens: list[Token], bookmarks: Counter) -> TocRow:
    refs = {token.reference for token in tokens if token.reference.bookmark is not None}
    if len(refs) > 1:
        raise ValueError("TOC entry has more than one PAGEREF result")
    bookmark = None
    if refs:
        ref = refs.pop()
        boundary = next(i for i, token in enumerate(tokens) if token.reference is ref)
        cache = tokens[boundary:]
        while cache and cache[-1].reference is not ref and cache[-1].node.tag == W + "t" and not cache[-1].node.text:
            cache.pop()
        bookmark = ref.bookmark
        if bookmarks[bookmark] != 1 or any(token.reference is not ref for token in cache):
            raise ValueError(f"Ambiguous bookmark or non-terminal PAGEREF cache: {bookmark}")
    else:
        boundary = max((i + 1 for i, token in enumerate(tokens) if token.node.tag == W + "tab"), default=0)
        cache = tokens[boundary:]
        if not boundary or any(not TOC_COMMAND.match(token.reference.instruction)
                               or OMIT_PAGE_SWITCH.search(token.reference.instruction) for token in cache):
            raise ValueError("TOC entry has no unambiguous terminal page cache")
    title_text = "".join((token.node.text or "") if token.node.tag == W + "t" else " "
                         for token in tokens[:boundary])
    title = " ".join(title_text.split())
    row = TocRow(title, bookmark, [token.node for token in cache])
    if (not title or any(token.protected or token.node.tag != W + "t" for token in cache)
            or not PAGE_NUMBER.fullmatch(row.page)):
        raise ValueError(f"Unsupported or protected TOC page cache for {title!r}")
    return row


OPEN_TAG = re.compile(rb"""<(?:[^>'"]|'[^']*'|"[^"]*")*>""")


def _patch_text_nodes(xml: bytes, root: ET.Element, replacements: dict[ET.Element, str]) -> bytes:
    """Patch only original UTF-8 character-data spans. Do not serialize the XML tree."""
    if xml.startswith((b"\xff\xfe", b"\xfe\xff", b"<\x00", b"\x00<")):
        raise ValueError("TOC cache patching requires UTF-8 document.xml")
    parser = expat.ParserCreate(namespace_separator="}")
    spans = {}
    nodes = iter(root.iter(W + "t"))
    active = None

    def declaration(version: str, encoding: str | None, standalone: int) -> None:
        if encoding and encoding.lower() not in ("utf-8", "utf8"):
            raise ValueError("TOC cache patching requires UTF-8 document.xml")

    def start(name: str, attrs: dict) -> None:
        nonlocal active
        if name == W_NS + "}t":
            node = next(nodes)
            if node in replacements:
                opening = OPEN_TAG.match(xml, parser.CurrentByteIndex)
                if opening is None or opening[0].endswith(b"/>"):
                    raise ValueError("Cannot patch a self-closing or ambiguous TOC text element")
                active = (node, opening.end())

    def end(name: str) -> None:
        nonlocal active
        if name == W_NS + "}t" and active is not None:
            node, offset = active
            limit = parser.CurrentByteIndex
            if xml[offset:limit] != (node.text or "").encode("ascii"):
                raise ValueError("TOC cache uses non-literal text encoding or contains markup")
            spans[offset] = (limit, replacements[node].encode("ascii"))
            active = None

    parser.XmlDeclHandler = declaration
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(xml, True)
    if len(spans) != len(replacements):
        raise ValueError("Not all page cache spans could be verified")
    cursor = 0
    chunks = []
    for offset, (limit, value) in sorted(spans.items()):
        chunks.extend((xml[cursor:offset], value))
        cursor = limit
    chunks.append(xml[cursor:])
    return b"".join(chunks)


def _plan_cache_patch(original: bytes, refreshed: bytes) -> tuple[bytes, list[dict]]:
    root = _xml(original)
    target_tables = _toc_tables(root)
    donor_tables = _toc_tables(_xml(refreshed))
    if not target_tables or not any(target_tables) or len(target_tables) != len(donor_tables):
        raise ValueError("No matching TOC field groups")
    replacements = {}
    report = []
    for table_index, (target, donor) in enumerate(zip(target_tables, donor_tables), 1):
        if len(target) != len(donor):
            raise ValueError(f"TOC {table_index} entry counts differ")
        counts = Counter(row.title for row in target)
        anchors = Counter(row.bookmark for row in target if row.bookmark)
        donor_anchors = Counter(row.bookmark for row in donor if row.bookmark)
        for row_index, (old, fresh) in enumerate(zip(target, donor), 1):
            stable = (old.bookmark and old.bookmark == fresh.bookmark
                      and anchors[old.bookmark] == donor_anchors[fresh.bookmark] == 1)
            if old.title != fresh.title:
                raise ValueError(f"TOC {table_index} entry {row_index} heading or order changed")
            if not stable and (counts[old.title] != 1 or
                               (old.bookmark and old.bookmark in donor_anchors) or
                               (fresh.bookmark and fresh.bookmark in anchors)):
                raise ValueError(f"TOC {table_index} entry {row_index} has conflicting anchors or a repeated title")
            if old.page != fresh.page:
                remaining = fresh.page
                for index, node in enumerate(old.cache):
                    length = len(remaining) if index == len(old.cache) - 1 else len(node.text or "")
                    replacement, remaining = remaining[:length], remaining[length:]
                    if replacement != (node.text or ""):
                        replacements[node] = replacement
            report.append({"toc": table_index, "entry": row_index, "title": old.title,
                           "anchor": old.bookmark, "matched_by": "PAGEREF" if stable else "title_and_ordinal",
                           "old_page": old.page, "new_page": fresh.page})
    patched = _patch_text_nodes(original, root, replacements) if replacements else original
    expected = [row["new_page"] for row in report]
    if [row.page for table in _toc_tables(_xml(patched)) for row in table] != expected:
        raise ValueError("Reparsed TOC caches differ from the validated donor values")
    return patched, report


def transplant_toc(target: Path, refreshed: Path, output: Path) -> dict:
    """Create a new package, preserving all bytes except verified TOC cache text."""
    with ZipFile(target) as source, ZipFile(refreshed) as donor, TemporaryFile(dir=output.parent) as staging:
        source_members = _members(source)
        _members(donor)
        if any(name.lower().startswith("_xmlsignatures/") for name in source_members):
            raise ValueError("Changing a digitally signed package would invalidate its signature")
        for package in (source, donor):
            bad_crc = package.testzip()
            if bad_crc is not None:
                raise ValueError(f"{package.filename}: bad ZIP CRC in {bad_crc}")
        patched, rows = _plan_cache_patch(source.read(DOCUMENT), donor.read(DOCUMENT))
        before = _inspect_ole(source)
        with ZipFile(staging, "w") as archive:
            archive.comment = source.comment
            for member in source.infolist():
                if member.filename == DOCUMENT:
                    archive.writestr(copy(member), patched)
                else:
                    with source.open(member) as src, archive.open(copy(member), "w") as dst:
                        copyfileobj(src, dst)
        with ZipFile(staging) as archive:
            if (archive.namelist() != source.namelist() or archive.testzip() is not None or
                    any(member.CRC != archive.getinfo(member.filename).CRC
                        for member in source.infolist() if member.filename != DOCUMENT)):
                raise ValueError("ZIP member order, integrity or non-document CRC changed")
            if archive.read(DOCUMENT) != patched or _inspect_ole(archive) != before:
                raise ValueError("Verified document bytes or OLE signatures changed")
        staging.seek(0)
        # Exclusive creation protects existing outputs and either input path.
        with output.open("xb") as stream:
            try:
                copyfileobj(staging, stream)
                stream.flush()
            except BaseException:
                stream.close()
                output.unlink()
                raise
    return {"output": str(output), "entries": len(rows), "ole_objects": len(before),
            "changed_entries": sum(row["old_page"] != row["new_page"] for row in rows), "rows": rows}


def scan_blank_pages(path: Path, *, header: float = 0.08, footer: float = 0.08,
                     dpi: int = 120, white_threshold: int = 250, max_ink_pixels: int = 0) -> dict:
    """Rasterize body clips so vector paths, graphics and formulas count as ink."""
    if not (0 <= header < 1 and 0 <= footer < 1 and header + footer < 1):
        raise ValueError("Header and footer crop fractions must be nonnegative and sum to less than 1")
    if dpi < 1 or not 1 <= white_threshold <= 255 or max_ink_pixels < 0:
        raise ValueError("Expected positive DPI, a white threshold in 1..255 and a nonnegative pixel budget")
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError as exc:
            raise ValueError("scan-blank-pages needs PyMuPDF. Use a Python environment with PyMuPDF installed.") from exc
    if not hasattr(fitz, "csGRAY"):
        raise ValueError("scan-blank-pages needs PyMuPDF. The installed fitz module is a different package.")
    ink = re.compile(rb"\x00+" if white_threshold == 1 else rb"[\x00-\x%02x]+" % (white_threshold - 1))
    pages = []
    with fitz.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass:
            raise ValueError("Expected a readable, unencrypted PDF")
        for number, page in enumerate(pdf, 1):
            bounds = page.rect
            region = fitz.Rect(bounds.x0, bounds.y0 + bounds.height * header,
                               bounds.x1, bounds.y1 - bounds.height * footer)
            pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, clip=region, alpha=False)
            area = pixmap.width * pixmap.height
            if area == 0:
                raise ValueError(f"Body clip leaves no pixels on PDF page {number}")
            pixels = sum(match.end() - match.start() for match in ink.finditer(pixmap.samples))
            pages.append({"page": number, "ink_pixels": pixels, "body_pixels": area, "ink_ratio": pixels / area,
                          "blank_candidate": pixels <= max_ink_pixels})
    return {"blank_pages": [page["page"] for page in pages if page["blank_candidate"]], "pages": pages,
            "header": header, "footer": footer, "dpi": dpi, "white_threshold": white_threshold,
            "max_ink_pixels": max_ink_pixels}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect-ole", help="List OLE signatures in story and object order")
    inspect.add_argument("docx", type=Path)
    audit = commands.add_parser("audit-rels", help="Check ZIP CRC and internal OPC relationship reachability")
    audit.add_argument("docx", type=Path)
    toc = commands.add_parser("transplant-toc", help="Create a new DOCX with verified refreshed TOC caches")
    toc.add_argument("target", type=Path)
    toc.add_argument("refreshed", type=Path)
    toc.add_argument("output", type=Path)
    scan = commands.add_parser("scan-blank-pages", help="Report visually blank PDF body candidates")
    scan.add_argument("pdf", type=Path)
    scan.add_argument("--header", type=float, default=0.08, help="fraction cropped from the top of each physical page")
    scan.add_argument("--footer", type=float, default=0.08, help="fraction cropped from the bottom of each physical page")
    scan.add_argument("--dpi", type=int, default=120)
    scan.add_argument("--white-threshold", type=int, default=250)
    scan.add_argument("--max-ink-pixels", type=int, default=0)
    args = parser.parse_args()
    try:
        if args.command == "inspect-ole":
            report = {"objects": inspect_ole(args.docx)}
        elif args.command == "audit-rels":
            report = audit_rels(args.docx)
        elif args.command == "transplant-toc":
            report = transplant_toc(args.target, args.refreshed, args.output)
        else:
            report = scan_blank_pages(args.pdf, header=args.header, footer=args.footer, dpi=args.dpi,
                                      white_threshold=args.white_threshold, max_ink_pixels=args.max_ink_pixels)
        # ASCII-escaped JSON works on terminals with legacy Windows code pages.
        print(json.dumps(report, indent=2))
        return 1 if report.get("ok") is False else 0
    except (OSError, RuntimeError, ValueError, KeyError, BadZipFile, ET.ParseError, expat.ExpatError) as exc:
        parser.exit(2, f"{args.command}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
