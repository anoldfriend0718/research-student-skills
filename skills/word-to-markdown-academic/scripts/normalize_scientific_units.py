#!/usr/bin/env python3
"""Render verified scientific-number/unit typography as complete inline math.

This is a bounded typographic normalizer, not a unit converter. It preserves
all existing math/code, citation superscripts, unknown units and ambiguous
baseline exponents. No source file is overwritten; dry-run is the default.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re

PROTECTED = re.compile(
    r'(?m)^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^ {0,3}(?P=fence)[ \t]*(?:\n|$)'
    r'|(?m:^(?: {4}|\t)[^\n]*(?:\n|$))'
    r'|(?P<tick>`+)[^\n]*?(?P=tick)'
    r'|(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$'
    r'|(?<![\\$])\$(?!\$)[^\n$]*?(?<!\\)\$'
    r'|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]'
)
SUPERSCRIPTS = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻','0123456789+-')
SCI = re.compile(
    r'(?<![\w.])(?P<m>[+−-]?\d+(?:\.\d+)?)(?:\s*[×x]\s*10\s*'
    r'(?:<sup>\s*(?P<html>[+−-]?\d+)\s*</sup>|\^\{?(?P<caret>[+−-]?\d+)\}?|(?P<unicode>[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+))'
    r'|[Ee](?P<e>[+−-]\d+))(?![\w])',re.I)
EXP = r'(?:<sup>\s*(?:−|-)?\d+\s*</sup>|[²³]|[⁰¹⁴⁵⁶⁷⁸⁹⁺⁻]+|\^\{?[+−-]?\d+\}?)'
UNIT_PATTERNS = [
    # Longest compound first; do not match only the numerator of a known unit.
    (rf'kcal[·∙⋅]mol{EXP}[·∙⋅]Å{EXP}', 'energy_bond'),
    (rf'W[·∙⋅]m{EXP}[·∙⋅]K{EXP}', 'conductivity_product'),
    (rf'\(m{EXP}[·∙⋅]K\)/W', 'resistance'),
    (rf'W/\(m{EXP}[·∙⋅]K\)', 'conductance'),
    (r'W/\(m[·∙⋅]K\)', 'conductivity'),
    (rf'W/m{EXP}', 'flux'),
    (rf'g/cm{EXP}', 'density'),
    (r'kcal/mol', 'energy_mol'),
    (rf'Å{EXP}', 'angstrom_power'),
    (rf'm{EXP}', 'metre_power'),
]
UNIT = re.compile(r'(?<![A-Za-z])(?:'+'|'.join(f'(?P<u{i}>{p})' for i,(p,_) in enumerate(UNIT_PATTERNS))+r')(?![A-Za-z0-9])')

def exponents(s: str) -> list[str]:
    matches = re.findall(r'<sup>\s*([+−-]?\d+)\s*</sup>|\^\{?([+−-]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)',s)
    return [next(v for v in item if v).translate(SUPERSCRIPTS).replace('−','-') for item in matches]

def unit_latex(match: re.Match[str]) -> str | None:
    index=next(i for i in range(len(UNIT_PATTERNS)) if match.group(f'u{i}') is not None)
    kind=UNIT_PATTERNS[index][1]; values=exponents(match.group())
    if kind=='conductivity': return r'\mathrm{W\,m^{-1}\,K^{-1}}'
    if kind=='energy_mol': return r'\mathrm{kcal\,mol^{-1}}'
    if kind=='resistance' and values==['2']: return r'\mathrm{m^2\,K\,W^{-1}}'
    if kind=='conductance' and values==['2']: return r'\mathrm{W\,m^{-2}\,K^{-1}}'
    if kind=='conductivity_product' and values==['-1','-1']: return r'\mathrm{W\,m^{-1}\,K^{-1}}'
    if kind=='energy_bond' and len(values)==2 and values[0]=='-1':
        return r'\mathrm{kcal\,mol^{-1}}\,\text{Å}^{'+values[1]+'}'
    if kind=='density' and values==['3']: return r'\mathrm{g\,cm^{-3}}'
    if kind=='flux' and len(values)==1: return r'\mathrm{W\,m^{'+str(-int(values[0]))+'}}'
    if kind=='angstrom_power' and len(values)==1: return r'\text{Å}^{'+values[0]+'}'
    if kind=='metre_power' and len(values)==1: return r'\mathrm{m^{'+values[0]+'}}'
    return None  # An unfamiliar compound/exponent needs review, not a guess.

def normalize_text(text: str) -> tuple[str,list[dict]]:
    """Return a derived string plus reversible original/replacement spans."""
    ranges=[(m.start(),m.end()) for m in PROTECTED.finditer(text)]
    # CommonMark permits a longer closing fence and an unclosed final fence.
    offset=0; opened=None
    for line in text.splitlines(keepends=True):
        fence=re.match(r'^ {0,3}(`{3,}|~{3,})([^\n]*)',line)
        if fence:
            marker=fence[1]
            if opened is None:opened=(marker[0],len(marker),offset)
            elif marker[0]==opened[0] and len(marker)>=opened[1] and not fence[2].strip():
                ranges.append((opened[2],offset+len(line)));opened=None
        offset+=len(line)
    if opened:ranges.append((opened[2],len(text)))
    protected=[]
    for start,end in sorted(ranges):
        if protected and start<=protected[-1][1]:protected[-1]=(protected[-1][0],max(end,protected[-1][1]))
        else:protected.append((start,end))
    changes=[]; intervals=[]
    cursor=0
    for p in protected+[None]:
        end=p[0] if p else len(text)
        chunk=text[cursor:end]
        candidates=[]
        for m in SCI.finditer(chunk):
            exponent=next(m[k] for k in ('html','caret','unicode','e') if m[k] is not None)
            latex=m['m'].replace('−','-')+r'\times10^{'+exponent.translate(SUPERSCRIPTS).replace('−','-')+'}'
            candidates.append((m.start(),m.end(),latex,'scientific_number'))
        for m in UNIT.finditer(chunk):
            latex=unit_latex(m)
            if latex:candidates.append((m.start(),m.end(),latex,'unit'))
        candidates.sort()
        combined=[]
        for item in candidates:
            if combined and item[0]<combined[-1][1]: continue
            if combined and combined[-1][3]=='scientific_number' and item[3]=='unit' and chunk[combined[-1][1]:item[0]].isspace():
                previous=combined.pop()
                combined.append((previous[0],item[1],previous[2]+r'\ '+item[2],'number_and_unit'))
            else:combined.append(item)
        for start,stop,latex,kind in combined:
            absolute_start=cursor+start;absolute_stop=cursor+stop
            intervals.append((absolute_start,absolute_stop,'$'+latex+'$'))
            changes.append({'start':absolute_start,'end':absolute_stop,'line':text.count('\n',0,absolute_start)+1,
                            'kind':kind,'original':text[absolute_start:absolute_stop],'replacement':'$'+latex+'$'})
        if p:cursor=p[1]
    result=[];cursor=0
    for start,end,replacement in intervals:
        result.extend([text[cursor:start],replacement]);cursor=end
    result.append(text[cursor:])
    return ''.join(result),changes

def audit_html_typography(text: str) -> list[dict]:
    """Flag explicit HTML scientific/unit powers without changing valid prose."""
    _,changes=normalize_text(text)
    return [{'line':c['line'],'code':'html_scientific_unit_fragment',
             'message':'Scientific number/unit uses split HTML superscripts; verify a complete inline-math rendering.'}
            for c in changes if '<sup>' in c['original'].lower()]

def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('markdown',type=Path)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('-o','--output',type=Path)
    parser.add_argument('--json-report',type=Path)
    args=parser.parse_args()
    if args.apply and args.output is None:parser.error('--apply requires a new --output')
    for path in (args.output,args.json_report):
        if path and (path.exists() or path.resolve()==args.markdown.resolve()):parser.error('Refusing existing output or source overwrite')
    if args.output and args.json_report and args.output.resolve()==args.json_report.resolve():parser.error('Output and report must differ')
    data=args.markdown.read_bytes();text=data.decode('utf-8-sig')
    result,changes=normalize_text(text)
    if args.apply:
        args.output.parent.mkdir(exist_ok=True,parents=True)
        with args.output.open('x',encoding='utf-8',newline='') as stream:stream.write(result)
    report={'source':str(args.markdown.resolve()),'source_sha256':hashlib.sha256(data).hexdigest(),
            'mode':'apply' if args.apply else 'dry-run','changes':changes,
            'limitations':['Known unit inventory only; no scale conversion, inferred baseline exponent or citation repair.',
                           'Rendering must be inspected in the target preview; parse success alone is insufficient.']}
    if args.json_report:
        args.json_report.parent.mkdir(exist_ok=True,parents=True)
        with args.json_report.open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2,ensure_ascii=False)
    print(f"mode={report['mode']}; typographic_spans={len(changes)}")

if __name__=='__main__':main()
