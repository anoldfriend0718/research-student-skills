#!/usr/bin/env python3
"""Read-only structural math preflight; not a TeX renderer or physics validator.

Keep the identical standalone copy in markdown-report-to-word when distributing
these two independently usable skills. No input file is rewritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


DESCRIPTIVE = frozenset({
    'eff', 'in', 'out', 'ref', 'cal', 'lim', 'buf', 'on', 'peak', 'end',
    'max', 'min', 'mid', 'avg', 'ave', 'mean', 'total', 'PCM', 'GF', 'CPGF',
    'foam', 'film', 'rxn', 'eq', 'th', 'melt', 'rec', 'input',
})
DELIMITERS = re.compile(r'(?<!\\)(?:\$\$|\$)|\\\[|\\\]|\\\(|\\\)')
CLOSER = {'$': '$', '$$': '$$', r'\[': r'\]', r'\(': r'\)'}


def mask_examples(text: str) -> str:
    """Ignore fenced examples and inline code while preserving source offsets."""
    lines = text.splitlines(keepends=True)
    fence: str | None = None
    size = 0
    for i, line in enumerate(lines):
        match = re.match(r'^\s*(`{3,}|~{3,})', line)
        if fence is not None:
            lines[i] = re.sub(r'[^\r\n]', ' ', line)
            if match and match[1][0] == fence and len(match[1]) >= size:
                fence = None
        elif match:
            fence, size = match[1][0], len(match[1])
            lines[i] = re.sub(r'[^\r\n]', ' ', line)
    return re.sub(r'(`+)([^`\r\n]*?)\1', lambda m: ' ' * len(m[0]), ''.join(lines))


def audit_text(text: str) -> dict[str, object]:
    """Report definite delimiter/group defects and context-dependent style warnings."""
    clean = mask_examples(text)
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    spans: list[tuple[int, str, str]] = []

    def issue(bucket: list, code: str, position: int, message: str) -> None:
        bucket.append({'code': code, 'line': clean.count('\n', 0, position) + 1, 'message': message})

    active: str | None = None
    start = 0
    for match in DELIMITERS.finditer(clean):
        token = match[0]
        if active is None:
            if token == '$':
                line_end = clean.find('\n', match.end())
                line_end = len(clean) if line_end < 0 else line_end
                tail = clean[match.start():line_end]
                # A standalone price is legal prose, not an unclosed equation.
                if '$' not in clean[match.end():line_end] and re.fullmatch(
                    r'\$\d[\d,]*(?:\.\d+)?(?:\s+[A-Za-z]{2,}[A-Za-z\s.,;:!?-]*)?[.,;:!?)]?\s*', tail
                ):
                    continue
            if token in CLOSER:
                active, start = token, match.end()
            else:
                issue(errors, 'orphan_math_closer', match.start(), 'Math closer has no opening delimiter.')
        elif token == CLOSER[active]:
            spans.append((start, clean[start:match.start()], active))
            active = None
        else:
            issue(errors, 'nested_math_delimiter', match.start(), 'Do not nest dollar math inside bracket math or mix inline/display delimiters.')
    if active is not None:
        issue(errors, 'unclosed_math', start - len(active), f'Unclosed {active!r} math delimiter.')

    for position, math, delimiter in spans:
        depth = 0
        for brace in re.finditer(r'(?<!\\)[{}]', math):
            depth += 1 if brace[0] == '{' else -1
            if depth < 0:
                issue(errors, 'unbalanced_math_braces', position + brace.start(), 'Closing TeX group has no opening brace.')
                depth = 0
        if depth:
            issue(errors, 'unbalanced_math_braces', position, 'Unclosed TeX grouping brace.')
        if len(re.findall(r'\\left\b', math)) != len(re.findall(r'\\right\b', math)):
            issue(errors, 'unbalanced_left_right', position, 'The number of left/right delimiters differs.')
        if re.search(r'\\right\s*\]\s*\\(?:bigr|biggr|Bigr|Biggr|big|Big)\s*\]', math):
            issue(errors, 'duplicate_right_bracket', position, 'A right bracket is immediately repeated after a completed left/right group; verify against source.')
        environments: list[str] = []
        for item in re.finditer(r'\\(begin|end)\{([^{}]+)\}', math):
            if item[1] == 'begin':
                environments.append(item[2])
            elif not environments or environments.pop() != item[2]:
                issue(errors, 'unbalanced_math_environment', position + item.start(), 'Mismatched begin/end environment.')
        if environments:
            issue(errors, 'unbalanced_math_environment', position, 'Unclosed TeX environment.')
        for sub in re.finditer(r'_\{([A-Za-z]+(?:\s*,\s*[A-Za-z]+)*)\}', math):
            parts = [x.strip() for x in sub[1].split(',')]
            if all(part in DESCRIPTIVE for part in parts):
                issue(warnings, 'descriptive_subscript_candidate', position + sub.start(), 'Likely descriptive label; verify its meaning and use upright type if confirmed. No automatic edit was made.')
        if delimiter in (r'\[', r'\('):
            issue(warnings, 'legacy_tex_delimiter', position, 'Confirm support in the target Markdown reader; local working manuscripts normally use dollar math.')

    for pattern, code, message in [
        (r'\$[^$\n]+\$\s*\(\$[^$\n]+\$\)', 'fragmented_function', 'Place a variable and its mathematical argument in one math span.'),
        (r'\$[^$\n]+\$\s*<(?:sub|sup)>', 'hybrid_math_html', 'Merge mathematical subscripts/superscripts into the same math span.'),
        (r'\b[A-Za-z]+\$\^\{[+-]?\d+\}\$', 'fragmented_unit_power', 'Keep a unit and its power together; preserve scale and exponent.'),
    ]:
        for match in re.finditer(pattern, clean, re.I):
            if code=='fragmented_function' and re.search(r'\(\$\s*\\(?:mathrm|text)\b',match.group()):
                # A table's variable (upright unit) is not f(argument).
                continue
            issue(warnings, code, match.start(), message)
    tags: dict[str, int] = {}
    for position, math, _ in spans:
        for tag in re.finditer(r'\\tag\{([^{}]+)\}', math):
            if tag[1] in tags:
                issue(warnings, 'duplicate_equation_tag', position + tag.start(), 'Repeated equation number; check source numbering and bilingual layout.')
            tags[tag[1]] = position
    return {
        'text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
        'math_spans': len(spans),
        'display_math': sum(d in ('$$', r'\[') for _, _, d in spans),
        'errors': errors, 'warnings': warnings,
        'engine_validation': 'not_run',
        'scope': 'Structural preflight only. Render with the actual TeX/Markdown engine and review symbol meanings and units separately.',
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('markdown', type=Path)
    parser.add_argument('--json-report', type=Path)
    parser.add_argument('--strict', action='store_true', help='Also fail on review warnings.')
    args = parser.parse_args()
    result = audit_text(args.markdown.read_text(encoding='utf-8-sig'))
    result['source_sha256'] = hashlib.sha256(args.markdown.read_bytes()).hexdigest()
    if args.json_report:
        if args.json_report.resolve() == args.markdown.resolve() or args.json_report.exists():
            parser.error('Report must be a new path distinct from the input manuscript')
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result['errors'] or (args.strict and result['warnings']) else 0)


if __name__ == '__main__':
    main()
