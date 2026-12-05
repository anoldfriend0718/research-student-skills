"""Read-only DOCX field/bookmark/object inventory and binary preservation audit.

Requires only Python's standard library. XML analysis covers word/document.xml
only; other story parts are listed but not inspected. Binary hashes cover all
word/media and word/embeddings parts, without proving relationship reachability.
This does not refresh Word fields or validate pagination, mathematical
correctness, citation support, or preservation of revision semantics.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from zipfile import ZipFile
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
O = '{urn:schemas-microsoft-com:office:office}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
REVISION_ELEMENTS = {
    'ins', 'del', 'moveFrom', 'moveTo', 'cellIns', 'cellDel', 'cellMerge',
    'numberingChange', 'tblGridChange',
    'moveFromRangeStart', 'moveFromRangeEnd', 'moveToRangeStart', 'moveToRangeEnd',
    'customXmlInsRangeStart', 'customXmlInsRangeEnd',
    'customXmlDelRangeStart', 'customXmlDelRangeEnd',
    'customXmlMoveFromRangeStart', 'customXmlMoveFromRangeEnd',
    'customXmlMoveToRangeStart', 'customXmlMoveToRangeEnd',
}


def revision_inventory(root: ET.Element) -> list[dict[str, str]]:
    """List revision markers, including those inside deleted/current subtrees.

    XML hashes are diagnostic only: Word may normalize XML on save. Marker
    counts and hashes alone cannot prove that tracked changes were preserved.
    """
    records = []
    for node in root.iter():
        if not node.tag.startswith(W):
            continue
        kind = node.tag[len(W):]
        if kind not in REVISION_ELEMENTS and not kind.endswith('PrChange'):
            continue
        records.append({
            'type': kind,
            'id': node.get(W+'id', ''),
            'author': node.get(W+'author', ''),
            'date': node.get(W+'date', ''),
            'text': ''.join(n.text or '' for n in node.iter()
                            if n.tag in (W+'t', W+'delText')),
            'subtree_sha256': hashlib.sha256(ET.tostring(node)).hexdigest(),
        })
    return records


def inventory(path: Path) -> dict[str, Any]:
    """Inspect visible/current fields; deleted-revision subtrees are counted separately."""
    result: dict[str, Any] = {'path': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'fields': [], 'structural_errors': [], 'bookmarks': {}, 'binary_hashes': {}}
    texts: list[str] = []
    starts: list[tuple[str, str]] = []
    ends: list[str] = []
    deleted: list[str] = []
    with ZipFile(path) as package:
        result['zip_crc_error'] = package.testzip()
        for name in package.namelist():
            if name.startswith(('word/media/', 'word/embeddings/')):
                result['binary_hashes'][name] = hashlib.sha256(package.read(name)).hexdigest()
        root = ET.fromstring(package.read('word/document.xml'))
        result['audit_scope'] = {
            'parsed_xml_parts': ['word/document.xml'],
            'uninspected_story_parts': sorted(n for n in package.namelist()
                if re.fullmatch(r'word/(?:header[^/]*|footer[^/]*|footnotes|endnotes|comments)\.xml', n)
                or n == 'word/glossary/document.xml'),
            'fields_and_bookmarks': 'main document, excluding del/moveFrom subtrees',
            'object_counts': 'all main-document XML, including deleted revisions',
            'revision_counts': 'main-document revision elements and range markers, not logical edit count',
            'binary_hashes': 'all word/media and word/embeddings parts; relationships not checked',
        }
        result['revisions'] = revision_inventory(root)
        result['revision_counts'] = dict(sorted(Counter(r['type'] for r in result['revisions']).items()))
        result['ole_objects'] = len(list(root.iter(O+'OLEObject')))
        result['omml_objects'] = len(list(root.iter(M+'oMath')))
        result['word_sections'] = len(list(root.iter(W+'sectPr')))
        stack: list[dict[str, Any]] = []

        def visit(node: ET.Element) -> None:
            if node.tag in (W+'del', W+'moveFrom'):
                deleted.append(hashlib.sha256(ET.tostring(node)).hexdigest())
                return
            if node.tag == W+'bookmarkStart':
                starts.append((node.get(W+'id', ''), node.get(W+'name', '')))
            elif node.tag == W+'bookmarkEnd':
                ends.append(node.get(W+'id', ''))
            elif node.tag == W+'fldSimple':
                result['fields'].append({'code': node.get(W+'instr', ''), 'result': ''.join(n.text or '' for n in node.iter(W+'t')), 'simple': True})
            elif node.tag == W+'fldChar':
                kind = node.get(W+'fldCharType')
                if kind == 'begin':
                    stack.append({'code': '', 'result': '', 'separate': False})
                elif kind == 'separate':
                    if stack:
                        stack[-1]['separate'] = True
                    else:
                        result['structural_errors'].append('orphan field separator')
                elif kind == 'end':
                    if stack:
                        result['fields'].append(stack.pop())
                    else:
                        result['structural_errors'].append('orphan field end')
            elif node.tag == W+'instrText' and stack:
                stack[-1]['code'] += node.text or ''
            elif node.tag == W+'t':
                value = node.text or ''
                texts.append(value)
                for field in stack:
                    if field['separate']:
                        field['result'] += value
            for child in node:
                visit(child)
        visit(root)
        if stack:
            result['structural_errors'].append(f'{len(stack)} unclosed complex fields')
    ids = Counter(i for i, _ in starts)
    end_ids = Counter(ends)
    result['bookmark_pair_mismatches'] = {i: [ids[i], end_ids[i]] for i in ids.keys() | end_ids.keys() if ids[i] != end_ids[i]}
    result['duplicate_bookmark_ids'] = sorted(i for i in ids.keys() | end_ids.keys()
                                              if ids[i] > 1 or end_ids[i] > 1)
    names = Counter(n for _, n in starts)
    result['duplicate_bookmark_names'] = [n for n, c in names.items() if c > 1]
    result['bookmarks'] = dict(starts)
    # Preserve all starts even when the legacy ID-to-name map has duplicate IDs.
    result['bookmark_starts'] = [{'id': i, 'name': n} for i, n in starts]
    fields = result['fields']
    codes = [f['code'].strip() for f in fields]
    result['counts'] = {'complex_and_simple_fields': len(fields), 'bookmarks': len(starts), 'native_endnote_citation_fields': sum(bool(re.match(r'ADDIN\s+EN\.CITE\s', c+' ')) for c in codes), 'native_endnote_data_fields': sum(c.startswith('ADDIN EN.CITE.DATA') for c in codes), 'whole_document_bibliographies': sum(c.startswith('ADDIN EN.REFLIST') for c in codes), 'section_bibliographies': sum(c.startswith('ADDIN EN.SECTION.REFLIST') for c in codes), 'seq': sum(c.startswith('SEQ ') for c in codes), 'ref': sum(c.startswith('REF ') for c in codes), 'deleted_subtrees': len(deleted)}
    result['missing_ref_targets'] = []
    for code in codes:
        match = re.match(r'(?:REF|PAGEREF)\s+"?([^\s"]+)', code)
        if match and match[1] not in names:
            result['missing_ref_targets'].append(match[1])
    visible = ''.join(texts)
    result['missing_reference_error_count'] = sum(visible.count(s) for s in ('错误!未找到引用源', '错误！未找到引用源', 'Error! Reference source not found'))
    result['temporary_citations'] = re.findall(r'\{[^{}]*#\d+[^{}]*\}', visible)
    result['deleted_subtree_hashes'] = deleted
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('document', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Audit output already exists: {args.output}')
    audit = inventory(args.document)
    if args.baseline:
        baseline = inventory(args.baseline)
        before = Counter(baseline['binary_hashes'].values())
        after = Counter(audit['binary_hashes'].values())
        audit['preservation'] = {'baseline': baseline['path'], 'baseline_sha256': baseline['sha256'], 'missing_original_binary_hashes': list((before-after).elements()), 'added_binary_hashes': list((after-before).elements()), 'baseline_counts': baseline['counts'], 'baseline_ole_objects': baseline['ole_objects']}
        before_revisions = baseline['revision_counts']
        after_revisions = audit['revision_counts']
        audit['preservation']['baseline_revision_counts'] = before_revisions
        audit['preservation']['revision_count_delta'] = {
            kind: after_revisions.get(kind, 0) - before_revisions.get(kind, 0)
            for kind in sorted(before_revisions.keys() | after_revisions.keys())
            if after_revisions.get(kind, 0) != before_revisions.get(kind, 0)
        }
        audit['preservation']['baseline_revisions'] = baseline['revisions']
        audit['preservation']['revision_comparison_limit'] = (
            'Counts and XML hashes are not semantic preservation checks; inspect '
            'revision text/properties and Word tracked-change rendering separately.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: audit[k] for k in ('counts', 'structural_errors', 'duplicate_bookmark_ids', 'revision_counts', 'missing_reference_error_count', 'missing_ref_targets')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
