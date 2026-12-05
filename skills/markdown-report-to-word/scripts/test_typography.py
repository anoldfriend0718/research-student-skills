"""Focused regressions for spacing across Word runs; no source-file mutation."""
import tempfile
import unittest
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from convert_report import normalize_typography, typography_text


class TypographyTests(unittest.TestCase):
    def test_ordinary_space_is_explicit_and_idempotent(self):
        source='54.10\u00a0μs；250\u202fnm；2mol/(m³·s)；Nature\u00a0Catalysis'
        expected='54.10 μs；250 nm；2 mol/(m³·s)；Nature Catalysis'
        self.assertEqual(typography_text(source,'ordinary'),expected)
        self.assertEqual(typography_text(expected,'ordinary'),expected)
        with self.assertRaises(ValueError):typography_text(source,'thin')

    def test_ordinary_space_across_runs_preserves_superscript(self):
        d=Document();p=d.add_paragraph()
        p.add_run('250');p.add_run('\u00a0');p.add_run('nm')
        t=d.add_table(rows=1,cols=1);cell=t.cell(0,0);cell.text=''
        cell.paragraphs[0].add_run('0.602×10')
        exponent=cell.paragraphs[0].add_run('6');exponent.font.superscript=True
        cell.paragraphs[0].add_run('\u202fm⁻¹')
        with tempfile.TemporaryDirectory() as tmp:
            normalize_typography(d,Path(tmp),'ordinary')
            d.save(Path(tmp)/'roundtrip.docx');reopened=Document(Path(tmp)/'roundtrip.docx')
            self.assertEqual(reopened.paragraphs[0].text,'250 nm')
            self.assertEqual(reopened.tables[0].cell(0,0).text,'0.602×106 m⁻¹')
            self.assertTrue(next(r for r in reopened.tables[0].cell(0,0).paragraphs[0].runs if r.text=='6').font.superscript)

    def test_quantities_and_non_units(self):
        source = '16.8 K降至11.5 K；1.15×10⁻⁴ m² · K / W；100kW/m²；20℃；50%；图2.3-12(b)；DOI:10.1016/j.energy.2026.142250'
        expected = '16.8\u00a0K降至11.5\u00a0K；1.15×10⁻⁴\u00a0m²·K/W；100\u00a0kW/m²；20\u00a0℃；50%；图2.3-12(b)；DOI:10.1016/j.energy.2026.142250'
        self.assertEqual(typography_text(source), expected)
        self.assertEqual(typography_text(expected), expected)

    def test_preserve_run_formatting_and_tables(self):
        d = Document();p = d.add_paragraph()
        for value in ['图2.3-6', '\u3000', 'MPCM：', '1.15×10', '⁻⁴', ' ', 'm', '²', ' · ', 'K', ' / W']:
            p.add_run(value)
        p.runs[0].bold = True;p.runs[7].font.superscript = True
        table = d.add_table(rows=1, cols=1);table.cell(0,0).text = '17.1kPa'
        with tempfile.TemporaryDirectory() as tmp:
            normalize_typography(d, Path(tmp))
            self.assertEqual(p.text, '图2.3-6 MPCM：1.15×10⁻⁴\u00a0m²·K/W')
            self.assertTrue(p.runs[0].bold)
            self.assertTrue(p.runs[7].font.superscript)
            self.assertEqual(table.cell(0,0).text, '17.1\u00a0kPa')
            self.assertEqual(p._p.pPr.find(qn('w:autoSpaceDE')).get(qn('w:val')), '0')
            self.assertEqual(p._p.pPr.find(qn('w:autoSpaceDN')).get(qn('w:val')), '0')


if __name__ == '__main__':
    unittest.main()
