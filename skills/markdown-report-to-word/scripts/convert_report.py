"""Convert mixed Markdown/HTML reports to editable Word; never edit the inputs.

Pandoc's HTML reader resolves raw HTML tables, spans and MathML before DOCX
generation. Word (word_render.ps1) remains the pagination authority.
"""
from __future__ import annotations
import argparse,copy,hashlib,json,math,re,subprocess,platform,io
from pathlib import Path
from collections import Counter
from lxml import etree,html
from PIL import Image
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH,WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.table import Table,_Cell
from audit_scientific_notation import audit_text as audit_scientific_notation

def dump(path:Path,obj:object)->None:
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def walk(x):
    if isinstance(x,dict):
        yield x
        for v in x.values():yield from walk(v)
    elif isinstance(x,list):
        for v in x:yield from walk(v)
def plain(x)->str:
    if isinstance(x,list):return ''.join(plain(a) for a in x)
    if not isinstance(x,dict):return ''
    if x.get('t')=='Str':return x['c']
    if x.get('t') in ['Space','SoftBreak','LineBreak']:return ' '
    if x.get('t') in ['Link','Span','Image']:return plain(x['c'][1]) if x['t']!='Image' else ''
    if x.get('t')=='Math':return x['c'][1]
    return plain(x.get('c',[]))
def attr_id(s:str)->str:return re.sub(r'[^A-Za-z0-9_]','_',s)
def el(tag,**attrs):
    x=OxmlElement(tag)
    for k,v in attrs.items():x.set(qn('w:'+k),str(v))
    return x
def set_font(style,size,east='宋体',bold=False):
    style.font.name='Times New Roman';style.font.size=Pt(size);style.font.bold=bold
    rf=style.element.get_or_add_rPr().get_or_add_rFonts()
    rf.set(qn('w:eastAsia'),east);rf.set(qn('w:ascii'),'Times New Roman');rf.set(qn('w:hAnsi'),'Times New Roman')
    for k in ['asciiTheme','hAnsiTheme','eastAsiaTheme']:rf.attrib.pop(qn('w:'+k),None)
def pformat(p,size=14,line=22,indent=28,after=0):
    f=p.paragraph_format;f.first_line_indent=Pt(indent);f.space_before=Pt(0);f.space_after=Pt(after)
    f.line_spacing=Pt(line);f.widow_control=True;f.keep_with_next=False;f.keep_together=False
    pp=p._p.get_or_add_pPr()
    ind=pp.find(qn('w:ind'))
    if ind is None:ind=el('w:ind');pp.append(ind)
    # Character indents inherited from a Chinese reference override twip-based
    # firstLine=0 unless explicitly cancelled at the paragraph level.
    ind.set(qn('w:firstLineChars'),str(round(indent/size*100)))
    ind.set(qn('w:leftChars'),'0');ind.set(qn('w:rightChars'),'0')
    for k in ['hanging','hangingChars']:ind.attrib.pop(qn('w:'+k),None)
    f.left_indent=Pt(0);f.right_indent=Pt(0)
    for r in p.runs:
        if not r._r.xpath('.//w:drawing'):
            r.font.size=Pt(size)
def field(p,instruction):
    r=el('w:r');f=el('w:fldSimple',instr=instruction);f.append(r);p._p.append(f)
def bookmark(parent,name,idx):
    parent.insert(0,el('w:bookmarkStart',id=idx,name=name))
    parent.append(el('w:bookmarkEnd',id=idx))
def borderless(t):
    pr=t._tbl.tblPr
    borders=pr.find(qn('w:tblBorders'))
    if borders is not None:pr.remove(borders)
    borders=el('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:borders.append(el('w:'+edge,val='nil'))
    pr.append(borders)
def no_split(t):
    for row in t.rows:
        pr=row._tr.get_or_add_trPr()
        if pr.find(qn('w:cantSplit')) is None:pr.append(el('w:cantSplit'))
def image_count(node):return len(node.xpath('.//wp:inline'))
def node_text(node):return ''.join(t.text or '' for t in node.iter(qn('w:t')))

# Only recognize explicit engineering units beside a number. Do not rewrite
# identifiers, bibliographic strings, percentages, equations or scientific values.
UNIT_ATOM = r'(?:kW|mW|MW|W|kPa|MPa|Pa|kJ|MJ|J|kg|mg|g|mol|mm|cm|nm|[μµ]m|m|[μµ]s|ms|min|s|h|K|°C|℃|Hz|N|V|A|wt\.?%|vol\.?%)'
UNIT_POWER = r'(?:[²³⁰¹⁴⁵⁶⁷⁸⁹⁻⁺]+|\^[-+]?\d+)?'
UNIT_TERM = UNIT_ATOM + UNIT_POWER
UNIT_EXPR = UNIT_TERM + r'(?:\s*[·⋅/]\s*\(?\s*' + UNIT_TERM + r'(?:\s*[·⋅/]\s*' + UNIT_TERM + r')*\s*\)?)*'
QUANTITY = re.compile(r'(?P<number>\d(?:[\d.,×+−⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]|[eE][-+]?\d)*)(?P<gap>[ \u00a0\u202f]*)(?P<unit>' + UNIT_EXPR + r')(?![A-Za-z])')

def typography_text(text: str, unit_space: str = 'nbsp') -> str:
    """Whitespace-only changes; retain unit spellings, exponents and values."""
    if unit_space not in ('nbsp', 'ordinary'):
        raise ValueError('unit_space must be "nbsp" or "ordinary"')
    text = text.replace('\u3000', ' ')
    if unit_space == 'ordinary':
        text = text.replace('\u00a0', ' ').replace('\u202f', ' ')
    gap = ' ' if unit_space == 'ordinary' else '\u00a0'
    def quantity(match):
        unit = re.sub(r'\s*([·⋅/()])\s*', r'\1', match['unit'])
        return match['number'] + gap + unit
    return QUANTITY.sub(quantity, text)

def normalize_typography(document, out: Path, unit_space: str = 'nbsp') -> None:
    """Edit w:t across run boundaries without flattening fields or formatting."""
    import difflib
    changes = []
    for p in document._element.body.xpath('.//w:p'):
        pp = p.get_or_add_pPr()
        style=pp.find(qn('w:pStyle'))
        if style is not None and style.get(qn('w:val'))=='ReferenceCoverNormal':
            continue  # Retained cover typography is the design authority.
        for key in ['autoSpaceDE', 'autoSpaceDN', 'snapToGrid']:
            n = pp.find(qn('w:' + key))
            if n is None:n = el('w:' + key);pp.append(n)
            n.set(qn('w:val'), '0')
        nodes = p.xpath('.//w:t')
        before = ''.join(n.text or '' for n in nodes)
        after = typography_text(before, unit_space)
        if before != after:
            # Map original character offsets to text nodes. Reversed edits leave
            # all earlier offsets valid and preserve bold/superscript run props.
            spans=[];offset=0
            for n in nodes:
                size=len(n.text or '');spans.append((offset,offset+size,n));offset+=size
            for op,i,j,k,l in reversed(difflib.SequenceMatcher(None,before,after,autojunk=False).get_opcodes()):
                if op=='equal':continue
                replacement=after[k:l]
                if i==j:
                    candidates=[s for s in spans if s[0]<=i<s[1]]
                    if not candidates:candidates=[s for s in spans if s[1]==i]
                    lo,hi,n=candidates[-1];t=n.text or '';n.text=t[:i-lo]+replacement+t[i-lo:]
                else:
                    affected=[s for s in spans if s[0]<j and s[1]>i]
                    for index,(lo,hi,n) in enumerate(affected):
                        t=n.text or '';start=max(i,lo)-lo;end=min(j,hi)-lo
                        n.text=t[:start]+(replacement if index==0 else '')+t[end:]
            changes.append({'before':before,'after':after})
        for n in nodes:
            n.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
        for run in p.xpath('.//w:r'):
            # East-Asian hint makes Latin punctuation/superscripts take the
            # Chinese font, creating apparent spaces within m²·K/W.
            rp=run.get_or_add_rPr();rf=rp.get_or_add_rFonts()
            rf.set(qn('w:hint'),'default')
            rf.set(qn('w:ascii'),'Times New Roman');rf.set(qn('w:hAnsi'),'Times New Roman')
            for k in ['asciiTheme','hAnsiTheme']:rf.attrib.pop(qn('w:'+k),None)
            snap=rp.find(qn('w:snapToGrid'))
            if snap is None:snap=el('w:snapToGrid');rp.append(snap)
            snap.set(qn('w:val'),'0')
    dump(out/'typography_changes.json',changes)

def replace_reference_cover(document, reference: Path, config: dict, out: Path) -> None:
    """Reuse a text-only reference cover, preserving runs and its section end.

    Content changes are explicit project configuration and logged for the audit;
    the original source manuscript and reference remain immutable.
    """
    cover=config.get('cover_from_reference')
    if not cover:return
    body=document._element.body
    stop=cover.get('stop_heading','目录')
    target=next((n for n in body if n.tag==qn('w:p') and re.sub(r'\s+','',node_text(n))==stop),None)
    if target is None:raise ValueError('Generated cover boundary not found')
    before_nodes=list(body)[:body.index(target)]
    boundary=[copy.deepcopy(n) for b in before_nodes for n in b.findall('.//'+qn('w:sectPr'))]
    if len(boundary)!=1:raise ValueError('Cover must end at one existing section boundary')
    rd=Document(reference);reference_nodes=[]
    for n in rd._element.body:
        if n.tag==qn('w:p') and re.sub(r'\s+','',node_text(n))==stop:break
        if n.tag!=qn('w:p') or n.xpath('.//w:drawing|.//w:pict|.//w:hyperlink|.//w:fldChar'):
            raise ValueError('Reference cover requires a text-only paragraph layout')
        reference_nodes.append(copy.deepcopy(n))
    else:raise ValueError('Reference cover boundary not found')
    # Preserve the original base style rather than inheriting modified body style.
    if 'Reference Cover Normal' not in document.styles:
        st=copy.deepcopy(rd.styles['Normal'].element)
        st.set(qn('w:styleId'),'ReferenceCoverNormal');st.attrib.pop(qn('w:default'),None)
        st.find(qn('w:name')).set(qn('w:val'),'Reference Cover Normal')
        document.styles.element.append(st)
    for n in reference_nodes:
        p=Paragraph(n,document)
        if p.style.name not in ['Normal','Reference Cover Normal']:
            raise ValueError('Reference cover uses a custom style; adapt style mapping first')
        p.style=document.styles['Reference Cover Normal']
        for sp in n.xpath('.//w:sectPr'):sp.getparent().remove(sp)
        for br in n.xpath('.//w:br[@w:type="page"]'):br.getparent().remove(br)
        p.paragraph_format.page_break_before=False
    for old,new in cover.get('replacements',{}).items():
        matches=[n for n in reference_nodes if node_text(n).strip()==old]
        if len(matches)!=1:raise ValueError('Reference cover replacement not unique: '+old)
        texts=matches[0].xpath('.//w:t')
        texts[0].text=new
        for t in texts[1:]:t.text=''
    before=''.join(node_text(n) for n in before_nodes)
    after=''.join(node_text(n) for n in reference_nodes)
    for n in before_nodes:body.remove(n)
    for n in reference_nodes:body.insert(body.index(target),n)
    reference_nodes[-1].get_or_add_pPr().append(boundary[0])
    dump(out/'cover_changes.json',{'reference':str(reference),'reference_sha256':sha(reference),
                                  'before':before,'after':after,'replacements':cover.get('replacements',{})})

def make_reference(reference:Path,out:Path,cfg:dict)->None:
    d=Document(reference)
    for x in list(d._element.body):
        if x.tag!=qn('w:sectPr'):d._element.body.remove(x)
    # Use source-derived styles but remove inherited automatic heading numbers:
    # the manuscript already supplies its authoritative numbers.
    for st in d.styles:
        if st.type==WD_STYLE_TYPE.PARAGRAPH:
            pp=st.element.find(qn('w:pPr'))
            if pp is not None:
                for key in ['numPr','pageBreakBefore','sectPr']:
                    for n in pp.findall(qn('w:'+key)):pp.remove(n)
    normal=d.styles['Normal'];set_font(normal,cfg['body_size'])
    normal.paragraph_format.line_spacing=Pt(cfg['body_line'])
    normal.paragraph_format.first_line_indent=Pt(cfg['body_size']*2)
    for name in ['Body Text','First Paragraph','Compact','ReportNote','ReportCaption','ReportTableCaption','ReportContents','ReportCover','ReportCoverSubtitle']:
        if name not in d.styles:d.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
        d.styles[name].base_style=normal
        set_font(d.styles[name],cfg['body_size'])
    for name,size in [('ReportCaption',cfg['caption_size']),('ReportTableCaption',cfg['caption_size']),('ReportContents',12),('ReportNote',11),('Footer',9)]:set_font(d.styles[name],size)
    set_font(d.styles['ReportCover'],24,'黑体',True)
    for i in range(1,7):
        hs=heading_options(cfg,i)
        st=d.styles[f'Heading {i}'];set_font(st,hs['size'],hs['font'],hs['bold'])
        st.paragraph_format.first_line_indent=Pt(0);st.paragraph_format.keep_with_next=True
        st.paragraph_format.space_before=Pt(6);st.paragraph_format.space_after=Pt(6)
    for name in ['Hyperlink','FollowedHyperlink']:
        if name in d.styles:
            d.styles[name].font.underline=False
    sec=d.sections[0]
    for name,value in cfg['page'].items():setattr(sec,name,Pt(value))
    sec.different_first_page_header_footer=True
    for hf in [sec.header,sec.footer,sec.first_page_header,sec.first_page_footer]:
        for child in list(hf._element):hf._element.remove(child)
        hf.add_paragraph()
    p=sec.footer.paragraphs[0];p.style=d.styles['Footer'];p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    pformat(p,9,12,0);field(p,' PAGE ')
    d.save(out)

def prepare_ast(pandoc:str,source:Path,out:Path,cfg:dict,source_base:Path|None=None):
    raw=source.read_bytes()
    (out/'input_source.md').write_bytes(raw)
    resource_base=source_base or source.parent
    h=subprocess.check_output([pandoc,str(source),'-f','markdown-implicit_figures+raw_html+tex_math_dollars','-t','html5','--mathml','--wrap=none'],cwd=resource_base).decode('utf-8')
    tree=html.fragment_fromstring(h,create_parent='div')
    manifest=[]
    for im in tree.xpath('.//img'):
        path=(resource_base/im.get('src')).resolve()
        if not path.is_file():raise FileNotFoundError(path)
        with Image.open(path) as v:w,hp=v.size
        manifest.append({'path':str(path),'sha256':sha(path),'pixels':[w,hp]})
        im.set('src',str(path).replace('\\','/'))
        # Initial dimensions are conservative; table columns and complete groups
        # are resized in the DOCX pass using their actual available width.
        width=min(cfg['content_width'],cfg['figure_max_height']*w/hp)
        im.set('width',str(round(width*96/72)));im.set('height',str(round(width*hp/w*96/72)))
    h=(tree.text or '')+''.join(etree.tostring(child,encoding='unicode',method='html') for child in tree)
    (out/'resolved.html').write_text(h,encoding='utf-8')
    ast=json.loads(subprocess.check_output([pandoc,'-f','html','-t','json'],input=h.encode('utf-8')))
    # Normalize all internal link names to Word-safe ASCII identifiers.
    for n in walk(ast):
        if n.get('t')=='Span' and n['c'][0][0]:n['c'][0][0]=attr_id(n['c'][0][0])
        if n.get('t')=='Link' and n['c'][2][0].startswith('#'):n['c'][2][0]='#'+attr_id(n['c'][2][0][1:])
    original=copy.deepcopy(ast)
    blocks=[];pending=[];in_body=False
    def styled(b,name):return {'t':'Div','c':[['',[],[['custom-style',name]]],[b]]}
    def contents(items,depth=0):
        for item in items:
            for b in item:
                if b['t']=='BulletList':yield from contents(b['c'],depth+1)
                else:
                    b['t']='Para'
                    # Keep explicit list levels as metadata in a neutral span.
                    yield styled(b,'ReportContents')
    for b in ast['blocks']:
        if b['t']=='Para' and not plain(b) and not any(n.get('t') in ['Image','Math'] for n in walk(b)):
            pending.extend(b['c']);continue
        if pending:
            if b['t']=='Header':b['c'][2]=pending+b['c'][2]
            elif b['t'] in ['Para','Plain']:b['c']=pending+b['c']
            else:blocks.append({'t':'Para','c':pending})
            pending=[]
        text=plain(b)
        if b['t']=='Header':
            if b['c'][0]==1:blocks.append(styled({'t':'Para','c':b['c'][2]},'ReportCover'));continue
            b['c'][0]-=1
            if re.match(r'^1\s',text):in_body=True
        if b['t']=='BulletList' and not in_body:blocks.extend(contents(b['c']));continue
        if b['t']=='BlockQuote':
            blocks.append({'t':'Div','c':[['',[],[['custom-style','ReportNote']]],b['c']]});continue
        if b['t'] in ['Para','Plain'] and re.match(r'^图\d',text):b=styled(b,'ReportCaption')
        elif b['t'] in ['Para','Plain'] and re.match(r'^表\d',text):b=styled(b,'ReportTableCaption')
        elif not in_body and b['t']=='Para' and text and not any(n.get('t')=='Link' for n in walk(b)):b=styled(b,'ReportCoverSubtitle')
        blocks.append(b)
    ast['blocks']=blocks
    move_log=[];break_log=[]
    for rule in cfg.get('paragraph_breaks',[]):
        matches=[b for b in blocks if b['t'] in ['Para','Plain'] and plain(b).startswith(rule['paragraph_prefix'])]
        if len(matches)!=1:raise ValueError('Paragraph split target must be unique')
        item=matches[0];marker=rule['after_text']
        hits=[(i,n) for i,n in enumerate(item['c']) if n.get('t')=='Str' and marker in n['c']]
        if len(hits)!=1 or hits[0][1]['c'].count(marker)!=1:raise ValueError('Paragraph break must match one literal inline string')
        i,n=hits[0];cut=n['c'].index(marker)+len(marker)
        left=copy.deepcopy(item);right=copy.deepcopy(item)
        left['c']=item['c'][:i]+[{'t':'Str','c':n['c'][:cut]}]
        right['c']=([{'t':'Str','c':n['c'][cut:]}] if n['c'][cut:] else [])+item['c'][i+1:]
        if not plain(right).strip():raise ValueError('Paragraph break has no following text')
        at=blocks.index(item);blocks[at:at+1]=[left,right]
        break_log.append({'before':plain(item),'after':[plain(left),plain(right)],'reason':rule['reason']})
    for move in cfg.get('moves',[]):
        matches=[b for b in blocks if plain(b).startswith(move['paragraph_prefix'])]
        if len(matches)!=1:raise ValueError('Move must identify exactly one paragraph: '+move['paragraph_prefix'])
        item=matches[0]
        if item['t'] not in ['Para','Plain']:raise ValueError('Only complete prose paragraphs may be moved')
        target=[b for b in blocks if b['t']=='Div' and ['custom-style','ReportCaption'] in b['c'][0][2] and plain(b).startswith('图'+move['before_figure']+'\u3000')]
        if len(target)!=1:raise ValueError('Move target figure not unique')
        ci=blocks.index(target[0]);si=ci-1
        while si>=0 and any(n.get('t')=='Image' for n in walk(blocks[si])):si-=1
        si+=1;old=blocks.index(item)
        if any(b['t']=='Header' for b in blocks[min(old,si):max(old,si)]):raise ValueError('Move crosses a section heading')
        blocks.remove(item)
        ci=blocks.index(target[0]);si=ci-1
        while si>=0 and any(n.get('t')=='Image' for n in walk(blocks[si])):si-=1
        blocks.insert(si+1,item)
        move_log.append({'source_block':old,'destination_block':si+1,'before_figure':move['before_figure'],'paragraph':plain(item),'reason':move['reason']})
    for placement in cfg.get('figure_positions',[]):
        number=placement['figure']
        matches=[b for b in blocks if b['t'] in ['Para','Plain'] and plain(b).startswith(placement['after_paragraph_prefix'])]
        if len(matches)!=1:raise ValueError('Figure-placement paragraph must be unique')
        target=matches[0]
        captions=[b for b in blocks if b['t']=='Div' and ['custom-style','ReportCaption'] in b['c'][0][2] and plain(b).startswith('图'+number+'\u3000')]
        if len(captions)!=1:raise ValueError('Figure-placement caption must be unique')
        cap=captions[0];ci=blocks.index(cap);start=ci-1
        while start>=0 and any(n.get('t')=='Image' for n in walk(blocks[start])):start-=1
        start+=1;ti=blocks.index(target)
        segment=blocks[min(start,ti):max(ci,ti)+1]
        if any(b['t']=='Header' or re.match(r'^\d+[）)]',plain(b)) for b in segment):
            raise ValueError('Figure placement crosses a logical subsection')
        ref=placement['first_reference_prefix']
        first_refs=[b for b in blocks if b['t'] in ['Para','Plain'] and plain(b).startswith(ref)]
        if len(first_refs)!=1 or blocks.index(first_refs[0])>ti:raise ValueError('First panel explanation must precede figure')
        unit=blocks[start:ci+1]
        for item in unit:blocks.remove(item)
        insertion=blocks.index(target)+1
        blocks[insertion:insertion]=unit
        move_log.append({'kind':'figure_position','figure':number,'paragraph':''.join(plain(b) for b in unit),'after_paragraph':plain(target),'reason':placement['reason']})
    dump(out/'paragraph_moves.json',move_log)
    dump(out/'paragraph_breaks.json',break_log)
    dump(out/'parsed_source.json',original);dump(out/'converted_ast.json',ast)
    dump(out/'input_manifest.json',{'source':str(source),'source_base':str(resource_base),'sha256':hashlib.sha256(raw).hexdigest(),'images':manifest})
    return ast

def fit_drawing(inline,width,max_height):
    ex=inline.find(qn('wp:extent'));cx=int(ex.get('cx'));cy=int(ex.get('cy'))
    ratio=cy/cx;w=min(width,max_height/ratio);h=w*ratio
    ex.set('cx',str(int(Pt(w))));ex.set('cy',str(int(Pt(h))))
    for a in inline.xpath('.//a:xfrm/a:ext'):a.set('cx',str(int(Pt(w))));a.set('cy',str(int(Pt(h))))
    return h

def validate_panel_parts(parts):
    """Require a complete, non-overlapping partition of the original image.

    Bounds are integer DrawingML units (0..100000), not resampled pixels.
    Manual review must additionally establish that boundaries fall between panels.
    """
    boxes=[p['box'] for p in parts]
    if len(boxes)<2:raise ValueError('Use max_width for an unsplit figure')
    for box in boxes:
        if len(box)!=4 or any(type(v) is not int for v in box):raise ValueError('Panel boxes require four integers')
        l,t,r,b=box
        if not (0<=l<r<=100000 and 0<=t<b<=100000):raise ValueError('Invalid panel box')
    area=0
    for i,(l,t,r,b) in enumerate(boxes):
        area+=(r-l)*(b-t)
        for ll,tt,rr,bb in boxes[:i]:
            if min(r,rr)>max(l,ll) and min(b,bb)>max(t,tt):raise ValueError('Panel boxes overlap')
    if area!=100000**2:raise ValueError('Panel boxes must preserve the entire original image')

def split_figure(d, body, objects, caption, number, override, cfg, idx):
    """Display original embedded bytes through crop windows, one atomic part each.

    Source images and scientific captions remain intact; only explicit part labels
    are added. Separate tables allow Word to break at a reviewed panel boundary.
    """
    parts=override['parts'];validate_panel_parts(parts)
    if len(objects)!=1 or objects[0].tag!=qn('w:p') or image_count(objects[0])!=1:
        raise ValueError('parts requires one standalone composite image: '+number)
    original=objects[0]
    if node_text(original).strip():raise ValueError('Image paragraph also contains prose')
    inline0=original.xpath('.//wp:inline')[0]
    rid=inline0.xpath('.//a:blip')[0].get(qn('r:embed'))
    blob=d.part.related_parts[rid].blob
    with Image.open(io.BytesIO(blob)) as im:pixel_w,pixel_h=im.size
    log=[];labels=[];first_para=None
    for k,part in enumerate(parts):
        panel=copy.deepcopy(original)
        if k:
            for mark in panel.xpath('.//w:bookmarkStart|.//w:bookmarkEnd'):mark.getparent().remove(mark)
        inline=panel.xpath('.//wp:inline')[0]
        l,t,r,b=part['box'];ratio=pixel_h*(b-t)/(pixel_w*(r-l))
        width=float(part.get('width',cfg['content_width']))
        if not 0<width<=cfg['content_width']:raise ValueError('Panel width exceeds page text area')
        height=width*ratio
        if height>cfg['content_height']-70:raise ValueError('Panel is too tall; split at another panel boundary')
        fill=inline.xpath('.//pic:blipFill')[0]
        for old in fill.findall(qn('a:srcRect')):fill.remove(old)
        crop=el('a:srcRect',l=l,t=t,r=100000-r,b=100000-b)
        # DrawingML attributes are unqualified, unlike WordprocessingML.
        for key,value in [('l',l),('t',t),('r',100000-r),('b',100000-b)]:
            crop.attrib.pop(qn('a:'+key),None);crop.set(key,str(value))
        fill.insert(1,crop)
        for ext in [inline.find(qn('wp:extent'))]+inline.xpath('.//a:xfrm/a:ext'):
            ext.set('cx',str(int(Pt(width))));ext.set('cy',str(int(Pt(height))))
        docpr=inline.find(qn('wp:docPr'));docpr.set('id',str(20000+idx));docpr.set('name',f'Figure {number} part {k+1}')
        outer=d.add_table(rows=1,cols=1);outer.autofit=False
        outer.alignment=WD_TABLE_ALIGNMENT.CENTER
        outer.columns[0].width=Pt(cfg['content_width']);outer.cell(0,0).width=Pt(cfg['content_width'])
        borderless(outer);no_split(outer)
        margins=el('w:tblCellMar')
        for edge in ['top','left','bottom','right']:margins.append(el('w:'+edge,w=0,type='dxa'))
        outer._tbl.tblPr.append(margins)
        placement=part.get('after_paragraph_prefix')
        if placement:
            if k!=0:raise ValueError('Only the first part supports an earlier prose anchor')
            candidates=[p for p in d.paragraphs if p.text.startswith(placement)]
            if len(candidates)!=1:raise ValueError('First-panel prose anchor must be unique')
            anchor=candidates[0]._p;children=list(body);ai=children.index(anchor);oi=children.index(original)
            if ai>=oi:raise ValueError('First-panel anchor must precede the original figure')
            for child in children[ai+1:oi]:
                if child.tag==qn('w:p'):
                    pp=Paragraph(child,d)
                    if pp.style.name.startswith('Heading') or re.match(r'^\d+[）)]',pp.text):
                        raise ValueError('First-panel move crosses a logical subsection')
            anchor.addnext(outer._tbl)
        else:original.addprevious(outer._tbl)
        cell=outer.cell(0,0);cell._tc.remove(cell.paragraphs[0]._p);cell._tc.append(panel)
        pp=Paragraph(panel,d);pformat(pp,10,12,0,2);pp.paragraph_format.line_spacing=1.0
        pp.paragraph_format.keep_with_next=False;pp.alignment=WD_ALIGN_PARAGRAPH.CENTER
        label=None
        if override.get('add_part_labels',False):
            label=f'图{number}（'+part['label']+'）'
            lp=cell.add_paragraph(label,style='ReportPartLabel');pformat(lp,10,14,0,3);lp.alignment=WD_ALIGN_PARAGRAPH.CENTER
            labels.append(label)
        if k==len(parts)-1:cell._tc.append(caption)
        name='group_'+attr_id(number)+f'_part{k+1:02}'
        first=cell._tc.xpath('.//w:p')[0];last=cell._tc.xpath('.//w:p')[-1]
        first.insert(0,el('w:bookmarkStart',id=idx,name=name));last.append(el('w:bookmarkEnd',id=idx));idx+=1
        if first_para is None:first_para=first
        log.append({'bookmark':name,'box':part['box'],'width_pt':width,'height_pt':height,'label':label,'after_paragraph_prefix':placement})
    # The figure-list link should lead to the first part, not the final caption.
    for start in list(caption.xpath('.//w:bookmarkStart')):
        mark_id=start.get(qn('w:id'));name=start.get(qn('w:name'),'')
        if name.startswith('fig_'):
            end=caption.xpath('.//w:bookmarkEnd[@w:id="'+mark_id+'"]')
            first_para.insert(0,start)
            for e in end:first_para.append(e)
    body.remove(original)
    return {'number':number,'source_sha256':hashlib.sha256(blob).hexdigest(),'parts':log,'generated_labels':labels},idx

def three_line_borders(table):
    """Apply academic rules without changing cell content or merged geometry."""
    if len(table.rows) < 2:
        raise ValueError('A three-line table needs a header and at least one data row')
    pr=table._tbl.tblPr
    # Table styles can restore conditional fills or grid borders after saving.
    for old in list(pr.findall(qn('w:tblStyle'))):pr.remove(old)
    for old in list(pr.findall(qn('w:tblBorders'))):pr.remove(old)
    borders=el('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:
        borders.append(el('w:'+edge,val='single' if edge in ('top','bottom') else 'nil',sz=12,color='000000'))
    pr.append(borders)
    for i,row in enumerate(table.rows):
        for tc in row._tr.tc_lst:
            cp=tc.get_or_add_tcPr()
            for name in ['tcBorders','shd']:
                for old in list(cp.findall(qn('w:'+name))):cp.remove(old)
            cb=el('w:tcBorders')
            for edge in ['top','left','bottom','right','insideH','insideV']:
                outer=(i==0 and edge=='top') or (i==len(table.rows)-1 and edge=='bottom')
                header=i==0 and edge=='bottom'
                cb.append(el('w:'+edge,val='single' if outer or header else 'nil',sz=12 if outer else 6,color='000000'))
            cp.append(cb)

def heading_options(cfg, level):
    """Allow source/user-derived heading formatting; retain legacy defaults."""
    value={'font':'黑体','size':16 if level<=2 else 14,'line':24,'bold':True}
    value.update(cfg.get('heading_styles',{}).get(str(level),{}))
    if not value['font'] or value['size']<=0 or value['line']<=0:
        raise ValueError('Heading font must be nonempty and size/line must be positive')
    return value

def format_table(t,d,cfg,figure=False):
    table_style=cfg.get('table_border_style','grid')
    if not figure and table_style not in ('grid','three_line'):
        raise ValueError('table_border_style must be "grid" or "three_line"')
    width=cfg['content_width'];t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    grid=[int(x.get(qn('w:w'))) for x in t._tbl.tblGrid]
    total=sum(grid) or 1
    widths=[width*v/total for v in grid]
    for col,w in zip(t.columns,widths):col.width=Pt(w)
    tw=t._tbl.tblPr.find(qn('w:tblW'))
    tw.set(qn('w:type'),'dxa');tw.set(qn('w:w'),str(int(width*20)))
    ind=t._tbl.tblPr.find(qn('w:tblInd'))
    if ind is not None:t._tbl.tblPr.remove(ind)
    for row in t.rows:
        offset=0
        for tc in row._tr.tc_lst:
            cell=_Cell(tc,t)
            cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            span=cell._tc.grid_span
            cw=sum(widths[offset:offset+span]);offset+=span
            if cw<=0:cw=width/max(1,len(row.cells))
            cell.width=Pt(cw)
            for p in cell.paragraphs:
                pformat(p,cfg['table_size'],cfg['table_line'],0,2)
                p.alignment=WD_ALIGN_PARAGRAPH.CENTER if figure or len(p.text)<10 else WD_ALIGN_PARAGRAPH.LEFT
                drawings=p._p.xpath('.//wp:inline')
                for inline in drawings:
                    fit_drawing(inline,max(20,cw-10)/max(1,len(drawings)),cfg['figure_max_height'])
                if drawings:p.paragraph_format.line_spacing=1.0
    no_split(t)
    if figure:borderless(t)
    else:
        header=t.rows[0]._tr.get_or_add_trPr()
        if header.find(qn('w:tblHeader')) is None:header.append(el('w:tblHeader'))
        if table_style=='three_line':
            three_line_borders(t)
            for cell in t.rows[0].cells:
                for p in cell.paragraphs:
                    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
                    for r in p.runs:r.bold=True
        else:
            for old in list(t._tbl.tblPr.findall(qn('w:tblBorders'))):t._tbl.tblPr.remove(old)
            borders=el('w:tblBorders')
            for edge in ['top','left','bottom','right','insideH','insideV']:borders.append(el('w:'+edge,val='single',sz=4,color='A6A6A6'))
            t._tbl.tblPr.append(borders)

def postprocess(path:Path,cfg:dict,out:Path,reference:Path):
    d=Document(path);body=d._element.body
    for key in ['evenAndOddHeaders','mirrorMargins']:
        for n in d.settings.element.findall(qn('w:'+key)):d.settings.element.remove(n)
    if d.settings.element.find(qn('w:doNotAutoCompressPictures')) is None:d.settings.element.append(el('w:doNotAutoCompressPictures'))
    for t in d.tables:
        previous=t._tbl.getprevious()
        while previous is not None and not node_text(previous):previous=previous.getprevious()
        captioned=previous is not None and previous.tag==qn('w:p') and Paragraph(previous,d).style.name=='ReportTableCaption'
        kind='FigurePanels' if image_count(t._tbl) and not captioned else 'DataTable'
        t._tbl.tblPr.append(el('w:tblCaption',val=kind))
        format_table(t,d,cfg,figure=kind=='FigurePanels')
    cover=d.tables[0]
    if len(cover.columns)==2:
        widths=[100,cfg['content_width']-100]
        borderless(cover)
        for col,width in zip(cover.columns,widths):col.width=Pt(width)
        for ri,row in enumerate(cover.rows):
            for ci,cell in enumerate(row.cells):
                cell.width=Pt(widths[ci])
                for p in cell.paragraphs:
                    pformat(p,10.5 if ri==0 else 14,16 if ri==0 else 24,0,2)
                    p.alignment=WD_ALIGN_PARAGRAPH.LEFT
    in_body=False;cover_done=False
    for p in d.paragraphs:
        text=p.text.strip();style=p.style.name
        if re.match(r'^1\s',text) and style.startswith('Heading'):in_body=True
        if style.startswith('Heading'):
            hs=heading_options(cfg,int(style.split()[-1]))
            pformat(p,hs['size'],hs['line'],0,6)
            for r in p.runs:
                r.font.bold=hs['bold']
                rf=r._r.get_or_add_rPr().get_or_add_rFonts()
                rf.set(qn('w:eastAsia'),hs['font']);rf.attrib.pop(qn('w:eastAsiaTheme'),None)
            p.paragraph_format.space_before=Pt(6);p.paragraph_format.keep_with_next=True;p.paragraph_format.keep_together=True
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT
            if text in ['目录','图清单','表清单'] or re.match(r'^1\s',text):p.paragraph_format.page_break_before=True
        elif style=='ReportContents':
            pformat(p,12,18,0)
            p.paragraph_format.right_indent=Pt(0)
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT
            links=p._p.xpath('./w:hyperlink')
            if links:
                target=links[0].get(qn('w:anchor'))
                if target:
                    depth=max(0,len(target[4:].split('_'))-1) if target.startswith('sec_') else 0
                    left=depth*6
                    p.paragraph_format.left_indent=Pt(left)
                    ind=p._p.get_or_add_pPr().find(qn('w:ind'))
                    ind.attrib.pop(qn('w:leftChars'),None);ind.attrib.pop(qn('w:rightChars'),None)
                    p.add_run('\t');field(p,f' PAGEREF {target} \\h ')
                    tabs=p._p.get_or_add_pPr().find(qn('w:tabs'))
                    if tabs is None:tabs=el('w:tabs');p._p.get_or_add_pPr().append(tabs)
                    # Word tab positions are relative to the page text margin,
                    # not this paragraph's left indent. All levels share x.
                    for old_tab in list(tabs):tabs.remove(old_tab)
                    tabs.append(el('w:tab',val='right',leader='dot',pos=round(cfg['content_width']*20)))
        elif style in ['ReportCaption','ReportTableCaption']:
            pformat(p,cfg['caption_size'],cfg['caption_line'],0,6)
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER if len(text)<60 or style=='ReportTableCaption' else WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.keep_together=True;p.paragraph_format.keep_with_next=style=='ReportTableCaption'
        elif style=='ReportNote':
            pformat(p,11,16,0,4)
        elif style=='ReportCover':
            pformat(p,24,32,0,12);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(70)
            for r in p.runs:r.bold=True
        elif style=='ReportCoverSubtitle':
            pformat(p,22 if not cover_done else 16,30,0,18);p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            if '年度）' in text:cover_done=True;p.paragraph_format.space_after=Pt(70)
        else:
            pformat(p,cfg['body_size'],cfg['body_line'],cfg['body_size']*2)
            if text and all(r.bold or not r.text.strip() for r in p.runs):
                p.paragraph_format.keep_with_next=True;p.paragraph_format.keep_together=True
        if image_count(p._p):
            pformat(p,12,16,0,4);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.line_spacing=1.0
    # Match the reference's front-matter/body pagination without copying its
    # legacy blank pages or automatic heading numbering.
    end_section=body.find(qn('w:sectPr'))
    original_section=copy.deepcopy(end_section)
    for p in d.paragraphs:
        if p.text=='目录' or (re.match(r'^1\s',p.text) and p.style.name.startswith('Heading')):
            prior=p._p.getprevious()
            while prior is not None and prior.tag not in [qn('w:p'),qn('w:tbl')]:prior=prior.getprevious()
            if prior is not None and prior.tag==qn('w:p'):
                sp=copy.deepcopy(original_section)
                for key in ['type','pgNumType']:
                    for x in sp.findall(qn('w:'+key)):sp.remove(x)
                sp.append(el('w:type',val='nextPage'))
                if p.text=='目录':
                    if sp.find(qn('w:titlePg')) is None:sp.append(el('w:titlePg'))
                else:
                    for x in sp.findall(qn('w:titlePg')):sp.remove(x)
                    sp.append(el('w:pgNumType',fmt='upperRoman',start=1))
                prior.get_or_add_pPr().append(sp)
                p.paragraph_format.page_break_before=False
    for x in end_section.findall(qn('w:titlePg')):end_section.remove(x)
    for x in end_section.findall(qn('w:pgNumType')):end_section.remove(x)
    end_section.append(el('w:pgNumType',fmt='decimal',start=1))
    # Pandoc does not preserve all reference footer direct formatting. Rebuild
    # only this generated document's footer, using a clean dedicated style.
    if 'ReportFooter' not in d.styles:d.styles.add_style('ReportFooter',WD_STYLE_TYPE.PARAGRAPH)
    fs=d.styles['ReportFooter'];fs.base_style=d.styles['Normal'];set_font(fs,9)
    for sec in d.sections:
        for h in [sec.header,sec.first_page_header,sec.first_page_footer]:
            for child in list(h._element):h._element.remove(child)
            h.add_paragraph()
        f=sec.footer
        for child in list(f._element):f._element.remove(child)
        p=f.add_paragraph();p.style=fs;pformat(p,9,12,0);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;field(p,' PAGE ')
    if len(d.sections)!=3:raise ValueError('Expected cover, front matter and body sections')
    for rule in cfg.get('page_break_before',[]):
        matches=[p for p in d.paragraphs if p.text.startswith(rule)]
        if len(matches)!=1:raise ValueError('Page-break target not unique: '+rule)
        matches[0].paragraph_format.page_break_before=True
    for setting,attribute in [('keep_paragraphs_together','keep_together'),('keep_labels_with_next','keep_with_next')]:
        for rule in cfg.get(setting,[]):
            matches=[p for p in d.paragraphs if p.text.startswith(rule)]
            if len(matches)!=1:raise ValueError('Paragraph target not unique: '+rule)
            setattr(matches[0].paragraph_format,attribute,True)
    for t in d.tables:
        previous=t._tbl.getprevious()
        while previous is not None and not node_text(previous):previous=previous.getprevious()
        title=node_text(previous) if previous is not None else ''
        if any(title.startswith('表'+number+'\u3000') for number in cfg.get('allow_row_split_tables',[])):
            for row in t.rows[1:]:
                for n in row._tr.xpath('./w:trPr/w:cantSplit'):n.getparent().remove(n)
    # Wrap each figure's source objects and caption in a single unsplittable row.
    groups=[];part_log=[];idx=10000
    if 'ReportPartLabel' not in d.styles:
        style=d.styles.add_style('ReportPartLabel',WD_STYLE_TYPE.PARAGRAPH)
        style.base_style=d.styles['Normal'];set_font(style,10)
    for node in list(body):
        if node.tag!=qn('w:p'):continue
        p=Paragraph(node,d)
        if p.style.name!='ReportCaption':continue
        number=re.match(r'^图([\d.]+-\d+)',p.text)
        if not number:raise ValueError('Unrecognized figure caption: '+p.text)
        number=number[1];objects=[];prev=node.getprevious()
        while prev is not None:
            is_data_table=bool(prev.xpath('./w:tblPr/w:tblCaption[@w:val="DataTable"]'))
            is_finished_group=bool(prev.xpath('.//w:bookmarkStart[starts-with(@w:name,"group_")]'))
            if image_count(prev) and not is_data_table and not is_finished_group:objects.insert(0,prev);prev=prev.getprevious()
            elif prev.tag==qn('w:p') and not node_text(prev):
                before=prev.getprevious();body.remove(prev);prev=before
            else:break
        if not objects:raise ValueError('Figure without images: '+number)
        caption_lines=math.ceil(len(p.text)*cfg['caption_size']/cfg['content_width'])
        height_limit=min(cfg['figure_max_height'],cfg['content_height']-caption_lines*cfg['caption_line']-35)
        override=cfg.get('figures',{}).get(number,{})
        height_limit=override.get('max_height',height_limit)
        if override.get('parts'):
            entry,idx=split_figure(d,body,objects,node,number,override,cfg,idx)
            part_log.append(entry)
            groups.append({'number':number,'parts':entry['parts'],'caption':p.text,'pictures':len(entry['parts'])})
            continue
        if override.get('image_table_columns'):
            if len(objects)!=1 or objects[0].tag!=qn('w:tbl'):raise ValueError('Image-grid override requires one source table')
            original_table=Table(objects[0],d);image_cells=[];label_cells=[]
            for row in original_table.rows:
                for tc in row._tr.tc_lst:
                    if image_count(tc):image_cells.append(tc)
                    elif node_text(tc).strip():label_cells.append(tc)
            if len(image_cells)!=len(label_cells):raise ValueError('Image-grid override requires one label per image cell')
            cols=override['image_table_columns'];nr=math.ceil(len(image_cells)/cols)
            replacement=d.add_table(rows=nr*2,cols=cols);replacement.autofit=False;borderless(replacement)
            before_text=node_text(original_table._tbl)
            for k,(im,lab) in enumerate(zip(image_cells,label_cells)):
                ri=(k//cols)*2;ci=k%cols
                for tc,target in [(im,replacement.cell(ri,ci)),(lab,replacement.cell(ri+1,ci))]:
                    for p0 in list(target._tc.findall(qn('w:p'))):target._tc.remove(p0)
                    for child in list(tc):
                        if child.tag!=qn('w:tcPr'):target._tc.append(child)
            if before_text!=node_text(replacement._tbl):raise ValueError('Image-grid reflow changed label order')
            original_table._tbl.addprevious(replacement._tbl);body.remove(original_table._tbl);objects=[replacement._tbl]
        # Multiple standalone panels use a declared row layout (default one row).
        if len(objects)>1 and all(x.tag==qn('w:p') for x in objects):
            layout=override.get('rows',[list(range(len(objects)))])
            inner=d.add_table(rows=len(layout),cols=max(len(r) for r in layout));borderless(inner)
            inner.autofit=False
            for ri,row in enumerate(layout):
                if len(row)==1 and len(inner.columns)>1:inner.cell(ri,0).merge(inner.cell(ri,len(inner.columns)-1))
                for ci,panel in enumerate(row):
                    cell=inner.cell(ri,ci);cell._tc.remove(cell.paragraphs[0]._p);cell._tc.append(objects[panel])
                    for inline in objects[panel].xpath('.//wp:inline'):fit_drawing(inline,cfg['content_width']/len(row)-10,height_limit/len(layout))
                    cell.width=Pt(cfg['content_width']/len(row))
            body.insert(body.index(node),inner._tbl);objects=[inner._tbl]
        for obj in objects:
            if obj.tag==qn('w:tbl'):
                t=Table(obj,d);format_table(t,d,cfg,figure=True)
                # Constrain row-wise image heights without splitting the group.
                rows_with_images=sum(bool(image_count(r._tr)) for r in t.rows)
                for inline in obj.xpath('.//wp:inline'):
                    ex=inline.find(qn('wp:extent'))
                    fit_drawing(inline,int(ex.get('cx'))/12700,max(30,height_limit/max(1,rows_with_images)-22))
            else:
                for inline in obj.xpath('.//wp:inline'):fit_drawing(inline,override.get('max_width',cfg['content_width']),height_limit)
        outer=d.add_table(rows=1,cols=1);outer.autofit=False;outer.columns[0].width=Pt(cfg['content_width']);outer.cell(0,0).width=Pt(cfg['content_width'])
        borderless(outer);no_split(outer)
        # Zero wrapper margins; margins otherwise reduce the usable width twice.
        margins=el('w:tblCellMar')
        for edge in ['top','left','bottom','right']:margins.append(el('w:'+edge,w=0,type='dxa'))
        outer._tbl.tblPr.append(margins)
        body.insert(body.index(objects[0]),outer._tbl)
        cell=outer.cell(0,0);cell._tc.remove(cell.paragraphs[0]._p)
        for obj in objects:cell._tc.append(obj)
        cell._tc.append(node)
        name='group_'+attr_id(number)
        first=cell._tc.xpath('.//w:p')[0];last=cell._tc.xpath('.//w:p')[-1]
        first.insert(0,el('w:bookmarkStart',id=idx,name=name));last.append(el('w:bookmarkEnd',id=idx));idx+=1
        groups.append({'number':number,'bookmark':name,'pictures':image_count(outer._tbl),'caption':p.text,'max_image_height':height_limit})
    # Word merges adjacent tables when opening/saving them. This can propagate a
    # data-table header into a following figure. A minimal separate paragraph
    # preserves both tables' identities without adding a visible blank line.
    for node in list(body):
        following=node.getnext()
        if node.tag==qn('w:tbl') and following is not None and following.tag==qn('w:tbl'):
            separator=el('w:p');node.addnext(separator)
            p=Paragraph(separator,d);pformat(p,1,1,0)
            p.paragraph_format.keep_with_next=True
    replace_reference_cover(d,reference,cfg,out)
    normalize_typography(d,out,cfg.get('unit_space','nbsp'))
    # Record paragraph positions and exact package-level text for repeat checks.
    d.save(path)
    dump(out/'figure_groups.json',groups)
    dump(out/'figure_parts.json',part_log)
    dump(out/'structure.json',{'groups':len(groups),'images':image_count(body),'tables_including_layout':len(body.xpath('.//w:tbl')),'math':len(body.xpath('.//m:oMath')),'paragraphs':len(body.xpath('.//w:p'))})

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for arg in ['source','reference','config','out','pandoc']:ap.add_argument('--'+arg,required=True)
    ap.add_argument('--source-base',help='Original relative-asset directory when rerunning a frozen source snapshot')
    ap.add_argument('--name',default='report');ap.add_argument('--overwrite',action='store_true')
    a=ap.parse_args();source=Path(a.source).resolve();reference=Path(a.reference).resolve();out=Path(a.out).resolve()
    out.mkdir(parents=True,exist_ok=True);dest=out/(a.name+'.docx')
    if dest in [source,reference]:raise ValueError('Output must not overwrite an input')
    if dest.exists() and not a.overwrite:raise FileExistsError(dest)
    cfg=json.loads(Path(a.config).read_text(encoding='utf-8-sig'))
    before=(sha(source),sha(reference))
    scientific=audit_scientific_notation(source.read_text(encoding='utf-8-sig'))
    scientific['source_sha256']=before[0]
    dump(out/'math_preflight.json',scientific)
    if scientific['errors']:
        details='; '.join(f"L{x['line']} {x['code']}" for x in scientific['errors'][:5])
        raise ValueError('Source math preflight failed before Word generation: '+details)
    make_reference(reference,out/'reference_styles.docx',cfg)
    ast=prepare_ast(a.pandoc,source,out,cfg,Path(a.source_base).resolve() if a.source_base else None)
    subprocess.run([a.pandoc,'-f','json','-t','docx','--reference-doc='+str(out/'reference_styles.docx'),'-o',str(dest)],input=json.dumps(ast).encode('utf-8'),check=True)
    postprocess(dest,cfg,out,reference)
    structure=json.loads((out/'structure.json').read_text(encoding='utf-8'))
    expected_captions=sum(n.get('t')=='Div' and ['custom-style','ReportCaption'] in n['c'][0][2] for n in walk(ast))
    source_ast=json.loads((out/'parsed_source.json').read_text(encoding='utf-8'))
    source_captions=sum(b['t'] in ['Para','Plain'] and bool(re.match(r'^图\d',plain(b))) for b in source_ast['blocks'])
    assert structure['groups']==expected_captions==source_captions, 'Figure grouping was not applied'
    assert before==(sha(source),sha(reference)),'Input changed during generation'
    dump(out/'run.json',{'source':str(source),'reference':str(reference),'source_sha256':before[0],'reference_sha256':before[1],'output':str(dest),'config':cfg,'python':platform.python_version(),'pandoc':subprocess.check_output([a.pandoc,'--version']).decode('utf-8').splitlines()[0]})
    print(dest)
if __name__=='__main__':main()
