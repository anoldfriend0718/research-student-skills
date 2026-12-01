"""Read-only DOCX portability inventory; does not convert or certify equations."""
import argparse
from collections import Counter
import hashlib,json,posixpath,struct
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','m':'http://schemas.openxmlformats.org/officeDocument/2006/math','o':'urn:schemas-microsoft-com:office:office','v':'urn:schemas-microsoft-com:vml','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

def wmf_records(data):
    offset=22 if data[:4]==b'\xd7\xcd\xc6\x9a' else 0
    if len(data)<offset+18:return [],'short header'
    offset+=18;records=[]
    while offset+6<=len(data):
        words,fn=struct.unpack_from('<IH',data,offset);size=words*2
        if size<6 or offset+size>len(data):return records,'invalid/truncated record'
        records.append((offset,fn,data[offset+6:offset+size]))
        offset+=size
        if fn==0:break
    return records,None

def inspect(path):
    data=path.read_bytes();report={'source_name':path.name,'source_bytes':len(data),'source_sha256':hashlib.sha256(data).hexdigest(),'limitations':['Inventory only; markers do not prove a complete MTEF payload or mathematical equivalence.','Source fonts listed by name; licensing, availability and rendering require separate checks.'],'media':[]}
    with zipfile.ZipFile(path) as z:
        doc=ET.fromstring(z.read('word/document.xml'))
        rels={r.attrib['Id']:posixpath.normpath('word/'+r.attrib['Target']) for r in ET.fromstring(z.read('word/_rels/document.xml.rels')) if r.attrib.get('TargetMode')!='External'}
        objects=doc.findall('.//o:OLEObject',NS);classes=Counter(o.get('ProgID','') for o in objects)
        preview=set()
        for obj in doc.findall('.//w:object',NS):
            if any('equation' in o.get('ProgID','').lower() for o in obj.findall('.//o:OLEObject',NS)):
                for im in obj.findall('.//v:imagedata',NS):
                    if im.get('{'+NS['r']+'}id') in rels:preview.add(rels[im.get('{'+NS['r']+'}id')])
        report.update({'ole_classes':dict(classes),'ole_appearances':len(objects),'omml_appearances':len(doc.findall('.//m:oMath',NS)),'equation_ole_preview_assets':len(preview)})
        fonts=set()
        for name in z.namelist():
            if not name.startswith('word/media/') or name.endswith('/'):continue
            blob=z.read(name);suffix=Path(name).suffix.lower();row={'asset':name,'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest(),'extension':suffix}
            if suffix=='.wmf':
                records,error=wmf_records(blob);faces=set()
                for off,fn,params in records:
                    if fn==0x02fb and len(params)>=19:
                        rawface=params[18:].split(b'\0',1)[0]
                        encoding='gb18030' if params[13]==134 else 'latin1'
                        try:face=rawface.decode(encoding).strip()
                        except UnicodeDecodeError:face=rawface.decode('latin1').strip()
                        if face:faces.add(face)
                fonts.update(faces)
                comment=any(fn==0x0626 and b'AppsMFCC' in params for off,fn,params in records)
                # Only this strict setting/comment whitelist can support an empty-cache candidate.
                settings={0,0x001e,0x0102,0x0103,0x0104,0x0106,0x0107,0x0108,0x0127,0x012d,0x0201,0x0209,0x020b,0x020c,0x020d,0x020e,0x0211,0x02fb,0x02fa,0x02fc,0x0626,0x0520}
                setting_only=bool(records) and not error and all(fn in settings and (fn!=0x0626 or params[:2]==b'\x0f\x00') for off,fn,params in records)
                row.update({'wmf_parse_error':error,'fonts':sorted(faces),'mathtype_comment_marker':comment,'equation_ole_preview_mapped':name in preview,'setting_comment_only_candidate':setting_only,'record_function_counts':{hex(k):v for k,v in Counter(fn for off,fn,params in records).items()}})
            elif suffix=='.emf' and len(blob)>=88:
                kind,size=struct.unpack_from('<II',blob);bounds=struct.unpack_from('<8i',blob,8)
                row.update({'emf_header_record':kind,'emf_bounds_frame':list(bounds),'zero_geometry_candidate':all(x==0 for x in bounds)})
            report['media'].append(row)
        report['wmf_fonts']=sorted(fonts)
        report['media_extension_counts']=dict(Counter(x['extension'] for x in report['media']))
        report['unmapped_mathtype_comment_assets']=[x['asset'] for x in report['media'] if x.get('mathtype_comment_marker') and not x.get('equation_ole_preview_mapped')]
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('docx',type=Path);p.add_argument('--output',type=Path)
    args=p.parse_args();report=inspect(args.docx)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps({k:v for k,v in report.items() if k!='media'},ensure_ascii=True,indent=2))
if __name__=='__main__':main()
