"""Read-only DOCX style/section evidence; use a rendered PDF to resolve roles."""
from __future__ import annotations
import argparse,hashlib,json,platform
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from lxml import etree

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--reference',required=True);ap.add_argument('--out',required=True)
    a=ap.parse_args();p=Path(a.reference).resolve();out=Path(a.out).resolve()
    if out==p:raise ValueError('Evidence output must differ from reference')
    d=Document(p);evidence={'reference':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'python':platform.python_version(),'sections':[],'styles':{},'fields':[],'package':[]}
    for s in d.sections:
        info={k:getattr(s,k).pt if getattr(s,k) is not None else None for k in ['page_width','page_height','top_margin','bottom_margin','left_margin','right_margin','header_distance','footer_distance']}
        info['xml']=s._sectPr.xml;evidence['sections'].append(info)
    for s in d.styles:
        if s.name.lower() in ['normal','body text','list paragraph','caption','footer','header'] or s.name.lower().startswith('heading'):
            evidence['styles'][s.name]=s.element.xml
    with ZipFile(p) as z:
        for name in z.namelist():
            data=z.read(name);evidence['package'].append({'part':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            if name.startswith('word/') and name.endswith('.xml'):
                root=etree.fromstring(data)
                evidence['fields'].extend(root.xpath('//*[local-name()="instrText"]/text()'))
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'{len(d.sections)} sections; evidence: {out}')
if __name__=='__main__':main()
