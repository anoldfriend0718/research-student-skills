"""Read-only DOCX font declarations and optional Word-exported PDF font audit.

DOCX font slots are candidates, not proof of Word's glyph fallback. PDF spans
give observed rendered fonts; fonts inside raster figures are outside this audit.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
SLOTS = ('ascii', 'hAnsi', 'eastAsia', 'cs')
THEMES = {'ascii':'asciiTheme', 'hAnsi':'hAnsiTheme', 'eastAsia':'eastAsiaTheme', 'cs':'cstheme'}

def font_audit(path: Path, pdf: Path | None = None) -> dict:
    with ZipFile(path) as z:
        styles = ET.fromstring(z.read('word/styles.xml'))
        smap = {s.get(W+'styleId'): s for s in styles.findall(W+'style')}
        defaults = styles.find(W+'docDefaults/'+W+'rPrDefault/'+W+'rPr/'+W+'rFonts')
        theme = {}
        if 'word/theme/theme1.xml' in z.namelist():
            tr = ET.fromstring(z.read('word/theme/theme1.xml'))
            for family in ('major', 'minor'):
                block = tr.find('.//'+A+family+'Font')
                if block is not None:
                    theme[family] = {n.tag.split('}')[-1]: n.get('typeface') for n in block if n.tag != A+'font'}
        parts = [n for n in z.namelist() if n == 'word/document.xml' or re.fullmatch(r'word/(?:header\d+|footer\d+|footnotes|endnotes)\.xml', n)]
        rows = []
        for part in parts:
            tree = ET.fromstring(z.read(part))
            parents = {child: parent for parent in tree.iter() for child in parent}
            for pi, p in enumerate(tree.iter(W+'p')):
                ps = p.find(W+'pPr/'+W+'pStyle')
                psid = ps.get(W+'val') if ps is not None else 'Normal'
                for r in p.iter(W+'r'):
                    ancestors = []
                    n = r
                    while n in parents:
                        n = parents[n]; ancestors.append(n)
                    if any(n.tag in (W+'del', W+'moveFrom', W+'rPrChange') for n in ancestors):
                        continue
                    if next((n for n in ancestors if n.tag == W+'p'), None) is not p:
                        continue
                    text = ''.join(t.text or '' for t in r.findall(W+'t'))
                    if not text:
                        continue
                    rp = r.find(W+'rPr'); rs = rp.find(W+'rStyle') if rp is not None else None
                    attrs = dict(defaults.attrib) if defaults is not None else {}
                    def overlay_style(sid: str | None):
                        chain = []; seen = set()
                        while sid and sid not in seen and sid in smap:
                            seen.add(sid); s = smap[sid]; chain.append(s)
                            based = s.find(W+'basedOn'); sid = based.get(W+'val') if based is not None else None
                        for s in reversed(chain):
                            f = s.find(W+'rPr/'+W+'rFonts')
                            if f is not None:
                                apply_fonts(f.attrib)
                    def apply_fonts(values: dict):
                        for slot in SLOTS:
                            if W+slot in values:
                                attrs.pop(W+THEMES[slot], None)
                            if W+THEMES[slot] in values:
                                attrs.pop(W+slot, None)
                        attrs.update(values)
                    overlay_style(psid)
                    overlay_style(rs.get(W+'val') if rs is not None else None)
                    direct = rp.find(W+'rFonts') if rp is not None else None
                    if direct is not None:
                        apply_fonts(direct.attrib)
                    resolved = {}
                    for slot in SLOTS:
                        name = attrs.get(W+slot); t = attrs.get(W+THEMES[slot])
                        if t:
                            fam = 'major' if t.startswith('major') else 'minor'
                            kind = 'latin' if t.endswith(('Ascii','HAnsi')) else 'ea' if t.endswith('EastAsia') else 'cs'
                            name = theme.get(fam, {}).get(kind) or 'theme:'+t
                        resolved[slot] = name or 'unspecified'
                    rows.append({'part': part, 'paragraph': pi, 'text': text,
                                 'font_candidates': resolved, 'hint': attrs.get(W+'hint'),
                                 'font_source': {k.split('}')[-1]: v for k,v in attrs.items()}})
        stats = Counter()
        for row in rows:
            stats[row['font_candidates']['ascii']] += len(row['text'])
        result = {'path': str(path), 'scope': 'active text; deleted revisions excluded; font slots are not renderer verification',
                  'ascii_candidate_character_counts': dict(stats), 'runs': rows}
    if pdf is not None:
        import fitz
        fonts = Counter(); non_latin = []; errors = []
        with fitz.open(pdf) as rendered:
            for pi,page in enumerate(rendered):
                for block in page.get_text('dict')['blocks']:
                    for line in block.get('lines', []):
                        for span in line['spans']:
                            text = span['text']; visible = len(text.strip())
                            fonts[span['font']] += visible
                            if visible and not span['font'].startswith(('TimesNewRoman', 'Symbol', 'MTExtra')):
                                non_latin.append({'page':pi+1,'text':text,'font':span['font'],'size':span['size']})
                            if 'translation failed' in text.lower():
                                errors.append({'page':pi+1,'text':text})
        result['rendered_pdf'] = {'path':str(pdf),'visible_character_counts_by_font':dict(fonts),
                                  'non_times_or_symbol_spans':non_latin,'translation_error_spans':errors,
                                  'scope':'PDF text spans; raster figures excluded'}
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('docx',type=Path);parser.add_argument('--pdf',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f'Audit output exists: {args.output}')
    result = font_audit(args.docx,args.pdf)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('runs', 'rendered_pdf')},ensure_ascii=False))
    if 'rendered_pdf' in result:
        print(json.dumps({k:v for k,v in result['rendered_pdf'].items() if k.endswith('counts_by_font') or k=='translation_error_spans'},ensure_ascii=False))

if __name__ == '__main__':
    main()
