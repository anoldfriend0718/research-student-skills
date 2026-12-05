"""Convert explicit DOCX placeholders using an installed MathType Word macro.

The source is immutable. This does not infer TeX from OMML, alter numbering,
or validate physical semantics. Windows COM imports are delayed for dry-run QA.
"""
from __future__ import annotations

import argparse
import ctypes
import gc
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import site
import struct
import tempfile
from zipfile import ZipFile

from lxml import etree

NS = {
    'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm': 'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'o': 'urn:schemas-microsoft-com:office:office',
    'v': 'urn:schemas-microsoft-com:vml',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_manifest(path: Path) -> list[dict]:
    """Accept unique, unambiguous markers and structurally bounded TeX."""
    equations = json.loads(path.read_text(encoding='utf-8-sig'))['equations']
    if not isinstance(equations, list) or not equations:
        raise ValueError('Manifest equations must be a nonempty list.')
    seen = set()
    for entry in equations:
        marker, tex = entry['marker'], entry['tex']
        if not re.fullmatch(r'\[\[MT[0-9]{4,}\]\]', marker) or marker in seen:
            raise ValueError(f'Invalid or duplicate marker: {marker}')
        seen.add(marker)
        if entry.get('kind', 'inline') not in ('inline', 'display'):
            raise ValueError(f'Unknown equation kind: {marker}')
        if not isinstance(tex, str) or not tex.strip() or any(c in tex for c in '$\r\n\ufffd'):
            raise ValueError(f'TeX must be nonempty, one line, without dollar delimiters: {marker}')
        if re.search(r'\\(?:tag|label|color|textcolor)\b', tex):
            raise ValueError(f'Keep numbering and color commands out of TeX: {marker}')
        depth = 0
        for match in re.finditer(r'\\.|[{}]', tex):
            token = match.group()
            if token == '{':
                depth += 1
            elif token == '}':
                depth -= 1
            if depth < 0:
                raise ValueError(f'Unbalanced TeX braces: {marker}')
        if depth:
            raise ValueError(f'Unbalanced TeX braces: {marker}')
    return equations


def preview_colors(data: bytes, suffix: str) -> list[int]:
    """Extract WMF/EMF text colors; reject truncated records instead of guessing."""
    colors = []
    if suffix.lower() == '.wmf':
        offset = 22 if data[:4] == b'\xd7\xcd\xc6\x9a' else 0
        if len(data) < offset + 18:
            raise ValueError('Truncated WMF header')
        offset += 18
        while offset + 6 <= len(data):
            words, func = struct.unpack_from('<IH', data, offset)
            size = words * 2
            if size < 6 or offset + size > len(data):
                raise ValueError('Invalid WMF record length')
            if func == 0x0209:
                if size < 10:
                    raise ValueError('Truncated WMF text color')
                colors.append(struct.unpack_from('<I', data, offset + 6)[0] & 0xffffff)
            offset += size
            if func == 0:
                break
    elif suffix.lower() == '.emf':
        offset = 0
        while offset + 8 <= len(data):
            kind, size = struct.unpack_from('<II', data, offset)
            if size < 8 or offset + size > len(data):
                raise ValueError('Invalid EMF record length')
            if kind == 24:
                if size < 12:
                    raise ValueError('Truncated EMF text color')
                colors.append(struct.unpack_from('<I', data, offset + 8)[0] & 0xffffff)
            offset += size
            if kind == 14:
                break
    return colors


def package_inventory(path: Path) -> dict:
    """Check native object targets, previews, visible text and OMML in main XML."""
    with ZipFile(path) as z:
        root = etree.fromstring(z.read('word/document.xml'))
        rels = etree.fromstring(z.read('word/_rels/document.xml.rels'))
        relmap = {r.get('Id'): r for r in rels}

        def target(rid: str) -> str:
            rel = relmap.get(rid)
            if rel is None or rel.get('TargetMode') == 'External':
                raise ValueError(f'Missing or external object relationship: {rid}')
            name = posixpath.normpath(posixpath.join('word', rel.get('Target', '')))
            if name.startswith('/'):
                name = name.lstrip('/')
            if name not in z.namelist():
                raise ValueError(f'Missing embedded part: {name}')
            return name

        native = root.xpath('//o:OLEObject[@ProgID="Equation.DSMT4"]', namespaces=NS)
        colors, unsupported_previews = [], []
        for obj in native:
            target(obj.get('{'+NS['r']+'}id'))
            containers = obj.xpath('ancestor::w:object[1]', namespaces=NS)
            previews = containers[0].xpath('.//v:imagedata/@r:id', namespaces=NS) if containers else []
            if len(previews) != 1:
                raise ValueError('Expected one cached preview per MathType object')
            name = target(previews[0])
            if Path(name).suffix.lower() in ('.wmf', '.emf'):
                colors.extend(preview_colors(z.read(name), Path(name).suffix))
            else:
                unsupported_previews.append(name)
        if 0x0000ff in colors:
            raise ValueError('Red MathType preview text: inspect conversion failure.')
        return {
            'mathtype': len(native),
            'omml': len(root.xpath('//m:oMath', namespaces=NS)),
            'text': ''.join(root.xpath('//w:t/text()', namespaces=NS)),
            'text_colors': sorted(set(colors)),
            'uninspected_preview_formats': unsupported_previews,
        }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('input', 'manifest', 'output', 'template', 'audit'):
        ap.add_argument('--'+name, type=Path, required=True)
    ap.add_argument('--pdf', type=Path)
    ap.add_argument('--deps', type=Path, help='Optional task-local pywin32 installation directory')
    args = ap.parse_args()
    source, manifest, template = (p.resolve(strict=True) for p in (args.input, args.manifest, args.template))
    if source.suffix.lower() != '.docx' or args.output.suffix.lower() != '.docx':
        raise ValueError('Input and output must be .docx files.')
    if args.pdf and args.pdf.suffix.lower() != '.pdf':
        raise ValueError('PDF preview must use a .pdf suffix.')
    destinations = [args.output.resolve(), args.audit.resolve()]
    if args.pdf:
        destinations.append(args.pdf.resolve())
    if len(set(destinations)) != len(destinations):
        raise ValueError('Output, audit and PDF paths must be distinct.')
    for dest in destinations:
        if dest.exists():
            raise FileExistsError(f'Refusing to overwrite: {dest}')
        dest.parent.mkdir(parents=True, exist_ok=True)
    output, audit = destinations[:2]
    pdf = args.pdf.resolve() if args.pdf else None
    report = {'passed': False, 'input': str(source), 'output': str(output), 'source_sha256': sha(source),
              'manifest': str(manifest), 'manifest_sha256': sha(manifest), 'template': str(template)}
    word = doc = None
    pythoncom = None
    owned = False
    dll_handle = None
    r = wmi = None
    try:
        equations = load_manifest(manifest)
        before = package_inventory(source)
        if before['omml']:
            raise ValueError('OMML remains; prepare explicit TeX placeholders from the authoritative source first.')
        for e in equations:
            if before['text'].count(e['marker']) != 1:
                raise ValueError(f'Marker must occur once in main document XML: {e["marker"]}')
        if set(re.findall(r'\[\[MT[0-9]{4,}\]\]', before['text'])) != {e['marker'] for e in equations}:
            raise ValueError('Unlisted MathType placeholders remain in the draft.')
        if os.name != 'nt':
            raise RuntimeError('MathType conversion requires Windows with installed Word and MathType.')
        if args.deps:
            deps = args.deps.resolve(strict=True)
            site.addsitedir(str(deps))
            for name in ('win32', 'win32/lib', 'Pythonwin'):
                site.addsitedir(str(deps/name))
            if (deps/'pywin32_system32').is_dir():
                dll_handle = os.add_dll_directory(str(deps/'pywin32_system32'))
        import pythoncom
        import win32com.client as com
        pythoncom.CoInitialize()
        # Refuse to attach to a preexisting Word process even if COM registration
        # or the local Office installation returns an unexpected shared instance.
        wmi = com.GetObject('winmgmts:')
        old_pids = {int(p.ProcessId) for p in wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='WINWORD.EXE'")}
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        foreground = user32.GetForegroundWindow()
        word = com.DispatchEx('Word.Application')
        new_pids = {int(p.ProcessId) for p in wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='WINWORD.EXE'")} - old_pids
        if len(new_pids) != 1:
            raise RuntimeError('Word COM did not yield an independent task-owned process; no changes made.')
        owned = True
        report.update(word_pid=new_pids.pop(), word_version=str(word.Version))
        audit.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        word.Visible = False
        word.DisplayAlerts = 0
        word.ScreenUpdating = False

        def count_math(document):
            return sum(1 for s in document.InlineShapes if s.Type in (1, 2) and s.OLEFormat.ProgID == 'Equation.DSMT4')

        with tempfile.TemporaryDirectory(prefix='mathtype-convert-') as staging:
            draft = Path(staging)/'draft.docx'
            shutil.copy2(source, draft)
            doc = word.Documents.Open(str(draft), ReadOnly=False, Visible=False)
            original_text = doc.Content.Text
            ranges = []
            for entry in equations:
                marker = entry['marker']
                if original_text.count(marker) != 1:
                    raise ValueError(f'Marker is outside supported main-text story: {marker}')
                r = doc.Content.Duplicate
                r.Find.ClearFormatting()
                if not r.Find.Execute(FindText=marker, MatchCase=True, MatchWildcards=False, Forward=True, Wrap=0):
                    raise ValueError(f'Cannot find marker: {marker}')
                overlaps_field = any(
                    r.Start < part.End and r.End > part.Start
                    for field in doc.Fields for part in (field.Code, field.Result)
                )
                if r.Fields.Count or overlaps_field or '\r' in r.Text:
                    raise ValueError(f'Marker crosses a field or paragraph: {marker}')
                ranges.append((r.Start, r.End, entry))
            old_count = count_math(doc)
            if old_count != before['mathtype']:
                raise ValueError('MathType objects outside supported story; use a scoped draft.')
            word.AddIns.Add(str(template), True)
            for start, end, entry in sorted(ranges, key=lambda x: x[0], reverse=True):
                r = doc.Range(start, end)
                tex = '$'+entry['tex']+'$'
                r.Text = tex
                # COM positions use UTF-16 code units, not Python character counts.
                doc.Range(start, start + len(tex.encode('utf-16-le'))//2).Select()
                previous = count_math(doc)
                word.Run('MTCommand_TeXToggle')
                if count_math(doc) != previous + 1:
                    raise RuntimeError(f'Conversion did not create one MathType object: {entry["marker"]}')
            expected_text = original_text
            for entry in equations:
                expected_text = expected_text.replace(entry['marker'], '')
            if doc.Content.Text.replace('\x01', '') != expected_text.replace('\x01', ''):
                raise RuntimeError('Text outside equation placeholders changed during conversion.')
            expected_count = old_count + len(equations)
            if doc.OMaths.Count or count_math(doc) != expected_count:
                raise RuntimeError('Final live equation inventory mismatch.')
            doc.Repaginate()
            doc.SaveAs2(str(output), 16)
            doc.Close(0)
            doc = None
            after = package_inventory(output)
            if after['omml'] or after['mathtype'] != expected_count:
                raise RuntimeError('Saved equation inventory mismatch.')
            expected_xml = before['text']
            for entry in equations:
                expected_xml = expected_xml.replace(entry['marker'], '')
            if after['text'] != expected_xml:
                raise RuntimeError('Saved DOCX prose changed outside placeholders.')
            # Word or a sync client may deny filesystem reads while the document is open.
            # Hash the closed saved file before the read-only reopening check.
            saved_output_sha256 = sha(output)
            doc = word.Documents.Open(str(output), ReadOnly=True, Visible=False)
            if count_math(doc) != expected_count or doc.OMaths.Count:
                raise RuntimeError('Reopened Word inventory mismatch.')
            doc.Repaginate()
            if pdf:
                doc.ExportAsFixedFormat(str(pdf), 17)
            if sha(source) != report['source_sha256']:
                raise RuntimeError('Source changed during conversion; preserve output as a versioned draft.')
            report.update(passed=True, converted=len(equations), mathtype_count=expected_count,
                          pages=doc.ComputeStatistics(2), output_sha256=saved_output_sha256,
                          word_reopen=True, foreground_same_at_end=foreground == user32.GetForegroundWindow(),
                          preview_colors=after['text_colors'],
                          uninspected_preview_formats=after['uninspected_preview_formats'],
                          visual_review='required; not performed by this script')
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        cleanup_error = None
        try:
            if owned and doc is not None:
                doc.Close(0)
        except Exception as exc:
            cleanup_error = exc
        finally:
            try:
                if owned and word is not None:
                    word.Quit()
            except Exception as exc:
                cleanup_error = exc
            finally:
                # Release Range/Application wrappers before tearing down COM.
                r = doc = word = wmi = None
                gc.collect()
                if pythoncom is not None:
                    pythoncom.CoUninitialize()
                if dll_handle is not None:
                    dll_handle.close()
                if cleanup_error is not None:
                    report['passed'] = False
                    report['cleanup_error'] = str(cleanup_error)
                audit.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        if cleanup_error is not None:
            raise RuntimeError('Task Word cleanup failed; inspect the recorded PID.') from cleanup_error
    print(json.dumps({k: report[k] for k in ('passed', 'converted', 'mathtype_count', 'pages')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
