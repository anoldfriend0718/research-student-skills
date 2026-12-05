"""Audit the actual Word PDF, full-source text coverage, assets and figure pages."""
from __future__ import annotations
import argparse,json,re,hashlib,difflib
from pathlib import Path
from collections import Counter
from zipfile import ZipFile
from lxml import etree
import fitz
from convert_report import typography_text,validate_panel_parts

NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','m':'http://schemas.openxmlformats.org/officeDocument/2006/math'}
def norm(s):return re.sub(r'\s+','',s).replace('\u00ad','')
def strings(x):
    if isinstance(x,list):return ''.join(strings(i) for i in x)
    if not isinstance(x,dict):return ''
    if x.get('t')=='Str':return x['c']
    if x.get('t') in ['Space','SoftBreak','LineBreak']:return ' '
    if x.get('t') in ['Math','Image','Code']:return ''
    return strings(x.get('c',[]))

def audit_typography(doc, styles, pdf, cfg, run_dir):
    """Check visible TOC digit positions as well as saved Word properties."""
    paragraphs=doc.xpath('.//w:body//w:p',namespaces=NS)
    contents=[p for p in paragraphs if p.xpath('./w:pPr/w:pStyle[@w:val="ReportContents"]',namespaces=NS)]
    stops=[];invalid=[];pending=[];auto_spacing=[]
    expected=round(cfg['content_width']*20)
    style_map={s.get('{'+NS['w']+'}styleId'):s for s in styles.findall('w:style',NS)}
    defaults=styles.xpath('./w:style[@w:type="paragraph"][@w:default="1"]',namespaces=NS)
    default_id=defaults[0].get('{'+NS['w']+'}styleId') if defaults else None
    def is_off(paragraph,key):
        node=paragraph.find('w:pPr/w:'+key,NS)
        style_node=paragraph.find('w:pPr/w:pStyle',NS)
        style_id=style_node.get('{'+NS['w']+'}val') if style_node is not None else default_id
        seen=set()
        while node is None and style_id and style_id not in seen:
            seen.add(style_id);style=style_map.get(style_id)
            if style is None:break
            node=style.find('w:pPr/w:'+key,NS)
            parent=style.find('w:basedOn',NS)
            style_id=parent.get('{'+NS['w']+'}val') if parent is not None else None
        return node is not None and node.get('{'+NS['w']+'}val') in ['0','false','off']
    for p in paragraphs:
        value=''.join(p.xpath('.//w:t/text()',namespaces=NS))
        if p.xpath('./w:pPr/w:pStyle[@w:val="ReferenceCoverNormal"]',namespaces=NS):continue
        if typography_text(value,cfg.get('unit_space','nbsp'))!=value:pending.append(value[:120])
        for key in ['autoSpaceDE','autoSpaceDN','snapToGrid']:
            if not is_off(p,key):
                # Word drops direct properties identical to the base style.
                if value.strip():auto_spacing.append({'text':value[:60],'property':key})
    for p in contents:
        tabs=p.xpath('./w:pPr/w:tabs/w:tab[@w:val="right"]',namespaces=NS)
        values=[int(t.get('{'+NS['w']+'}pos')) for t in tabs]
        stops.extend(values)
        if values!=[expected]:invalid.append(values)
    digit_edges=[]
    word_audit=json.loads((run_dir/'word_audit.json').read_text(encoding='utf-8-sig'))
    body_pages=[b['page_start'] for b in word_audit['bookmarks'] if b['name']=='sec_1']
    front_end=min(body_pages)-1 if body_pages else 0
    for index,page in enumerate(list(pdf)[:front_end]):
        for block in page.get_text('rawdict')['blocks']:
            for line in block.get('lines',[]):
                chars=[c for span in line['spans'] for c in span['chars']]
                text=''.join(c['c'] for c in chars)
                # A long title may leave room for just one leader dot.
                match=re.search(r'\.+\s*(\d+)\s*$',text)
                if match:
                    digit_edges.append({'page':index+1,'right':chars[match.end(1)-1]['bbox'][2]})
    spread=max(e['right'] for e in digit_edges)-min(e['right'] for e in digit_edges) if digit_edges else None
    changes_path=run_dir/'typography_changes.json'
    changes=json.loads(changes_path.read_text(encoding='utf-8')) if changes_path.exists() else []
    whitespace_only=all(norm(c['before'])==norm(c['after']) for c in changes)
    findings={'contents_entries':len(contents),'right_tab_positions_twips':sorted(set(stops)),
              'invalid_tab_positions':invalid,'pdf_page_number_edges':digit_edges,
              'pdf_right_edge_spread_pt':spread,'remaining_spacing_edits':pending,
              'automatic_spacing_failures':auto_spacing,'changed_paragraphs':len(changes),
              'changes_are_whitespace_only':whitespace_only,
              'ideographic_spaces_remaining':sum((n.text or '').count('\u3000') for n in doc.xpath('.//w:t',namespaces=NS))}
    findings['passed']=(bool(contents) and not invalid and len(digit_edges)==len(contents)
                        and spread is not None and spread<=0.2 and not pending
                        and not auto_spacing and whitespace_only and not findings['ideographic_spaces_remaining'])
    return findings
def main():
    ap=argparse.ArgumentParser();ap.add_argument('run');ap.add_argument('--render',action='store_true');ap.add_argument('--scale',type=float,default=1.5)
    a=ap.parse_args();q=Path(a.run);run=json.loads((q/'run.json').read_text(encoding='utf-8'));cfg=run['config']
    docx_path=Path(run['output']);pdf_path=docx_path.with_suffix('.pdf')
    source=json.loads((q/'parsed_source.json').read_text(encoding='utf-8'))
    source_text=norm(strings(source['blocks']))
    converted=json.loads((q/'converted_ast.json').read_text(encoding='utf-8'))
    expected=norm(strings(converted['blocks']))
    original_without_moves=source_text;converted_without_moves=expected
    for move in json.loads((q/'paragraph_moves.json').read_text(encoding='utf-8')):
        moved=norm(move['paragraph'])
        original_without_moves=original_without_moves.replace(moved,'',1)
        converted_without_moves=converted_without_moves.replace(moved,'',1)
    approved_reordering_only=original_without_moves==converted_without_moves
    cover_path=q/'cover_changes.json';cover_change=None
    if cover_path.exists():
        cover_change=json.loads(cover_path.read_text(encoding='utf-8'))
        before_cover=norm(cover_change['before'])
        if not expected.startswith(before_cover):raise ValueError('Cover replacement does not match source prefix')
        expected=norm(cover_change['after'])+expected[len(before_cover):]
    manifest=json.loads((q/'input_manifest.json').read_text(encoding='utf-8'))
    parts_path=q/'figure_parts.json'
    parts=json.loads(parts_path.read_text(encoding='utf-8')) if parts_path.exists() else []
    expected_hashes=Counter(im['sha256'] for im in manifest['images'])
    for entry in parts:
        validate_panel_parts(entry['parts'])
        expected_hashes[entry['source_sha256']]+=len(entry['parts'])-1
    with ZipFile(docx_path) as z:
        doc=etree.fromstring(z.read('word/document.xml'))
        styles=etree.fromstring(z.read('word/styles.xml'))
        rels=etree.fromstring(z.read('word/_rels/document.xml.rels'))
        relmap={r.get('Id'):r.get('Target') for r in rels}
        embeds=doc.xpath('//*[local-name()="blip"]/@*[local-name()="embed"]')
        asset_hashes=[hashlib.sha256(z.read('word/'+relmap[e])).hexdigest() for e in embeds]
        images_equal=Counter(asset_hashes)==expected_hashes
        part_checks=[]
        for entry in parts:
            for part in entry['parts']:
                tables=doc.xpath('.//w:tbl[w:tr/w:tc//w:bookmarkStart[@w:name="'+part['bookmark']+'"]]',namespaces=NS)
                if len(tables)!=1:raise ValueError('Part bookmark not uniquely found')
                table=tables[0];blips=table.xpath('.//*[local-name()="blip"]')
                if len(blips)!=1:raise ValueError('Part must contain one image')
                embed=blips[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                digest=hashlib.sha256(z.read('word/'+relmap[embed])).hexdigest()
                crops=table.xpath('.//*[local-name()="srcRect"]')
                l,t,r,b=part['box'];want={'l':l,'t':t,'r':100000-r,'b':100000-b}
                actual_crop={k:int(crops[0].get(k,0)) for k in want} if len(crops)==1 else {}
                ext=table.xpath('.//*[local-name()="inline"]/*[local-name()="extent"]')[0]
                geometry_ok=all(abs(int(ext.get(axis))/12700-part[key])<0.1 for axis,key in [('cx','width_pt'),('cy','height_pt')])
                part_checks.append({'bookmark':part['bookmark'],'passed':digest==entry['source_sha256'] and want==actual_crop and geometry_ok})
        label_paragraphs=doc.xpath('.//w:p[w:pPr/w:pStyle[@w:val="ReportPartLabel"]]',namespaces=NS)
        labels=[''.join(p.xpath('.//w:t/text()',namespaces=NS)) for p in label_paragraphs]
        if labels!=[label for e in parts for label in e['generated_labels']]:raise ValueError('Generated part labels mismatch')
        math_count=len(doc.xpath('.//m:oMath',namespaces=NS))
        # PAGE/PAGEREF values are regenerated metadata, not source prose.
        text=[];field_depth=0
        for node in doc.find('w:body',NS).iter():
            if node.tag=='{'+NS['w']+'}fldChar':
                typ=node.get('{'+NS['w']+'}fldCharType')
                if typ=='begin':field_depth+=1
                elif typ=='end':field_depth=max(0,field_depth-1)
            elif node.tag=='{'+NS['w']+'}t' and not field_depth and not node.xpath('ancestor::w:fldSimple',namespaces=NS):
                if not node.xpath('ancestor::w:p[w:pPr/w:pStyle[@w:val="ReportPartLabel"]]',namespaces=NS):text.append(node.text or '')
        actual=norm(''.join(text))
    mismatch=[]
    if expected!=actual:
        for op,i,j,k,l in difflib.SequenceMatcher(None,expected,actual,autojunk=False).get_opcodes():
            if op!='equal':mismatch.append({'operation':op,'source':expected[i:j][:300],'word':actual[k:l][:300],'source_offset':i})
    pdf=fitz.open(pdf_path);pages=[]
    for i,p in enumerate(pdf):
        objects=[]
        for b in p.get_text('dict')['blocks']:
            if b['type']==0:
                for line in b['lines']:
                    if any(s['text'].strip() for s in line['spans']):objects.append(tuple(line['bbox']))
            else:objects.append(tuple(b['bbox']))
        top=cfg['page']['top_margin'];bottom=p.rect.height-cfg['page']['bottom_margin']
        intervals=sorted((max(top,b[1]),min(bottom,b[3])) for b in objects if b[3]>top and b[1]<bottom)
        cursor=top;gaps=[]
        for lo,hi in intervals:
            if lo>cursor:gaps.append([round(cursor,1),round(lo,1),round(lo-cursor,1)])
            cursor=max(cursor,hi)
        if bottom>cursor:gaps.append([round(cursor,1),round(bottom,1),round(bottom-cursor,1)])
        significant=[g for g in gaps if g[2]>cfg['content_height']/3]
        text=p.get_text()
        pages.append({'page':i+1,'text_start':text[:90],'text_end':text[-90:],'large_gaps':significant,'images':len(p.get_image_info()),'blank':len(norm(text))<3})
        if a.render:
            dest=q/'pages';dest.mkdir(exist_ok=True);p.get_pixmap(matrix=fitz.Matrix(a.scale,a.scale)).save(dest/f'page-{i+1:03}.png')
    wa=q/'word_audit.json';groups=[]
    if wa.exists():
        audit=json.loads(wa.read_text(encoding='utf-8-sig'))
        for b in audit['bookmarks']:
            if b['name'].startswith('group_'):groups.append(b)
    findings={'pages':len(pdf),'source_text_length':len(source_text),'word_text_length':len(actual),'source_text_equal':expected==actual,'approved_reordering_only':approved_reordering_only,'images_byte_identical':images_equal,'image_count':len(embeds),'native_math_count':math_count,'text_differences':mismatch,'figure_groups':groups,'split_groups':[g for g in groups if g['page_start']!=g['page_end']],'page_checks':pages}
    findings['typography']=audit_typography(doc,styles,pdf,cfg,q)
    findings['explicit_cover_replacement']=cover_change
    findings['panel_parts']={'source_figures':len(parts),'parts':len(part_checks),'checks':part_checks,'passed':all(c['passed'] for c in part_checks)}
    (q/'audit.json').write_text(json.dumps(findings,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:findings[k] for k in ['pages','source_text_equal','text_differences','split_groups']},ensure_ascii=False)[:4500])
    print('large gaps',[(p['page'],p['large_gaps']) for p in pages if p['large_gaps']])
    if not findings['typography']['passed']:
        raise SystemExit('Typography/TOC checks failed; inspect audit.json typography section')
    if not findings['panel_parts']['passed']:
        raise SystemExit('Panel crop/geometry preservation failed')
if __name__=='__main__':main()
