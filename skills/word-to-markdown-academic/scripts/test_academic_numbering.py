#!/usr/bin/env python3
"""Behavioral regression tests using synthetic, non-manuscript examples."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from academic_numbering import audit_text, inspect_docx, repair_text
from postprocess_markdown_conversion import repair_headings


FIXTURE = r"""# Synthetic study

A. Author <sup>a,</sup> \*, B. Author <sup>b</sup>

<sup>a</sup> Example Institute

\* Corresponding author

## Abstract

Sample prose.

## 1. Introduction

Evidence <sup>1,3–4</sup> and [2]. Keep 10<sup>6</sup>, sp<sup>3</sup>, m<sup>2</sup> and m<sup>-1</sup>.
Preserve $x^{[8]}$ and `$q$ [9]`.

```markdown
## References
## 7. Must remain code, 2020.
```

## References

## 1. A. Example, First title, Example Journal, 2020, 1, 10–11.

2. B. Example, A $k^{2}$ title, Example Journal, 2021, 2, 20–21.

**3. C. Example, Third title, Example Journal, 2022, 3, 30–31.**

4. **D. Example**, Fourth title, Example Journal, 2023, 4, 40–41.

## Appendix

1. A real list outside bibliography.
"""


class NumberingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = FIXTURE.replace("\\\\*", "\\*")

    def test_repair_conserves_reference_body_and_number_order(self) -> None:
        before = audit_text(self.text)
        candidate, changes = repair_text(self.text)
        after = audit_text(candidate)
        self.assertEqual([(e["label"], e["body"]) for e in before["entries"]],
                         [(e["label"], e["body"]) for e in after["entries"]])
        self.assertEqual([e["label"] for e in after["entries"]], ["1", "2", "3", "4"])
        self.assertFalse(after["issues"], after["issues"])
        self.assertEqual(len(changes), 5)
        self.assertIn('[2] B. Example, A $k^{2}$ title', candidate)
        self.assertIn('1. A real list outside bibliography.', candidate)
        self.assertIn('<a id="ref-3"></a>\n\n[3]', candidate)

    def test_author_marker_is_grouped_only_with_matching_note(self) -> None:
        candidate, _ = repair_text(self.text)
        self.assertIn('A. Author <sup>a,*</sup>, B. Author <sup>b</sup>', candidate)
        no_note = self.text.replace(r'\* Corresponding author', 'Contact information')
        unchanged, _ = repair_text(no_note)
        self.assertIn(r'<sup>a,</sup> \*', unchanged)
        self.assertIn('ambiguous_author_marker', {i['code'] for i in audit_text(no_note)['issues']})

    def test_multiple_note_symbols_on_one_author_line(self) -> None:
        text = self.text.replace('B. Author <sup>b</sup>', r'B. Author <sup>b,</sup> \†')
        candidate, _ = repair_text(text)
        self.assertIn('<sup>a,*</sup>', candidate)
        self.assertIn(r'<sup>b,</sup> \†', candidate)

    def test_front_page_scientific_superscript_is_not_an_author_marker(self) -> None:
        text = self.text.replace('A. Author <sup>a,</sup>', 'm<sup>2</sup> *; A. Author <sup>a,</sup>')
        candidate, _ = repair_text(text)
        self.assertIn('m<sup>2</sup> *;', candidate)
        self.assertIn('A. Author <sup>a,*</sup>', candidate)

    def test_scientific_superscripts_math_code_and_citations_are_unchanged(self) -> None:
        candidate, _ = repair_text(self.text)
        before_body = self.text.split('## 1. Introduction')[1].split('## References')[0]
        after_body = candidate.split('## 1. Introduction')[1].split('## References')[0]
        self.assertEqual(before_body, after_body)
        self.assertEqual(audit_text(candidate)['citation_labels'], [1, 2, 3, 4])

    def test_repair_is_idempotent(self) -> None:
        once, _ = repair_text(self.text)
        twice, changes = repair_text(once)
        self.assertEqual(once, twice)
        self.assertEqual(changes, [])

    def test_duplicate_gap_order_and_dangling_are_audited_not_reassigned(self) -> None:
        text = self.text.replace('## 1. A.', '## 3. A.').replace('Evidence <sup>1,3–4</sup>', 'Evidence <sup>1,3–5</sup>')
        original_labels = [e['label'] for e in audit_text(text)['entries']]
        candidate, _ = repair_text(text)
        result = audit_text(candidate)
        self.assertEqual(original_labels, [e['label'] for e in result['entries']])
        self.assertEqual(candidate.count('id="ref-3"'), 0)
        codes = {item['code'] for item in result['issues']}
        self.assertTrue({'duplicate_reference_label', 'reference_label_gap', 'reference_label_order',
                         'dangling_numeric_citation'} <= codes, codes)

    def test_reverse_range_does_not_change_source(self) -> None:
        text = self.text.replace('1,3–4', '4–1')
        candidate, _ = repair_text(text)
        self.assertIn('<sup>4–1</sup>', candidate)
        self.assertIn('invalid_citation_group', {i['code'] for i in audit_text(candidate)['issues']})

    def test_heading_promotion_excludes_bibliography(self) -> None:
        text = '# Title\n\n**1. Methods**\n\n**References**\n\n**1. A. Example, title, 2020.**\n'
        candidate = repair_headings(text)
        self.assertIn('## 1. Methods', candidate)
        self.assertIn('## References', candidate)
        self.assertIn('**1. A. Example, title, 2020.**', candidate)
        self.assertNotIn('## 1. A. Example', candidate)

    def test_fences_and_math_cannot_create_reference_scope(self) -> None:
        text = '# Title\n\n## Abstract\n\n```md\n## References\n1. Code, 2020.\n```\n\n$$\n1. x=2\n$$\n'
        candidate, changes = repair_text(text)
        self.assertEqual(candidate, text)
        self.assertEqual(changes, [])
        self.assertEqual(audit_text(text)['entries'], [])

    def test_unclosed_fence_and_longer_closing_fence_are_protected(self) -> None:
        text = '# Title\n\n## Abstract\n\n```md\n## References\n1. Code, 2020.\n'
        self.assertEqual(repair_text(text), (text, []))
        text += '````\n\n## References\n\n1. A. Example, Actual title, 2020.\n'
        candidate, _ = repair_text(text)
        self.assertIn('1. Code, 2020.', candidate)
        self.assertIn('[1] A. Example, Actual title, 2020.', candidate)

    def test_new_numbering_audit_preserves_default_exit_policy(self) -> None:
        script = Path(__file__).with_name('audit_markdown_conversion.py')
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'gap.md'
            source.write_text('# Study\n\n## Abstract\n\nProse [1].\n\n## References\n\n[2] A. Example, title, 2020.\n', encoding='utf-8')
            command = [sys.executable, str(script), str(source)]
            default = subprocess.run(command, capture_output=True, text=True, encoding='utf-8')
            strict = subprocess.run([*command, '--strict'], capture_output=True, text=True, encoding='utf-8')
            self.assertIn('reference_label_gap', default.stdout)
            self.assertEqual(default.returncode, 0, default.stdout + default.stderr)
            self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)

    def test_existing_anchor_and_dangling_link_audit(self) -> None:
        candidate, _ = repair_text(self.text)
        self.assertEqual(candidate.count('id="ref-1"'), 1)
        candidate += '\n[8](#ref-8)\n'
        self.assertIn('dangling_reference_link', {i['code'] for i in audit_text(candidate)['issues']})

    def test_source_evidence_does_not_expose_field_payload(self) -> None:
        xml = '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="ENBib"/></w:pPr><w:r><w:instrText> ADDIN EN.CITE.DATA private-payload </w:instrText></w:r><w:r><w:instrText> ADDIN EN.CITE </w:instrText></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>1-3</w:t></w:r></w:p><w:p><w:fldSimple w:instr=" ADDIN EN.REFLIST "/></w:p></w:body></w:document>'''
        styles = '''<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:styleId="ENBib"><w:name w:val="EndNote Bibliography"/></w:style></w:styles>'''
        with tempfile.TemporaryDirectory() as tmp:
            docx = Path(tmp) / 'source.docx'
            with ZipFile(docx, 'w') as archive:
                archive.writestr('word/document.xml', xml)
                archive.writestr('word/styles.xml', styles)
            report = inspect_docx(docx)
        self.assertEqual(report['field_counts'], {'EN.CITE.DATA': 1, 'EN.CITE': 1, 'EN.REFLIST': 1})
        self.assertEqual(report['paragraph_evidence'][0]['style'], 'EndNote Bibliography')
        self.assertNotIn('private-payload', json.dumps(report))

    def test_cli_dry_run_apply_and_overwrite_protection(self) -> None:
        script = Path(__file__).with_name('academic_numbering.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, output, report = root / 'source.md', root / 'derived.md', root / 'audit.json'
            source.write_text(self.text, encoding='utf-8')
            def run(*args: str) -> subprocess.CompletedProcess:
                return subprocess.run([sys.executable, str(script), str(source), *args],
                                      capture_output=True, text=True, encoding='utf-8')
            dry = run('--dry-run', '-o', str(output), '--json-report', str(report))
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(report.read_text(encoding='utf-8'))['mode'], 'dry-run')
            self.assertEqual(run('--apply', '-o', str(source)).returncode, 2)
            self.assertEqual(run('--json-report', str(source)).returncode, 2)
            applied = run('--apply', '-o', str(output))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertEqual(run('--apply', '-o', str(output)).returncode, 2)
            self.assertEqual(source.read_text(encoding='utf-8'), self.text)


    def test_bibliography_labels_without_period(self) -> None:
        text='## References\n\n## 1 A. Example, Work, Journal, 2020.\n\n## 2 B. Example, Other, Journal, 2021.\n'
        candidate,_=repair_text(text)
        self.assertIn('[1] A. Example, Work, Journal, 2020.',candidate)
        self.assertIn('[2] B. Example, Other, Journal, 2021.',candidate)
        self.assertEqual(candidate.count('id="ref-'),2)
        self.assertEqual(repair_text(candidate)[0],candidate)
    def test_paired_bilingual_reference_headings(self) -> None:
        text='## 参考文献\n\n## References\n\n## 1 A. Example, Work, Journal, 2020.\n\n## 术语对照\n\nOther prose.\n'
        candidate,_=repair_text(text)
        self.assertIn('[1] A. Example, Work, Journal, 2020.',candidate)
        self.assertIn('## 术语对照',candidate)
    def test_inline_citation_before_colon_and_textual_refs(self) -> None:
        text='## Abstract\n\nEquation [1]:\n\nRefs. 2 and 3; Ref.4.\n\n[9]: https://example.com\n\n## References\n\n'+''.join(f'[{n}] A. Example, Journal, 2020.\n\n' for n in range(1,5))
        result=audit_text(text)
        self.assertEqual(result['citation_labels'],[1,2,3,4])
        self.assertNotIn('possibly_uncited_reference',{i['code'] for i in result['issues']})

if __name__ == '__main__':
    unittest.main(verbosity=2)
