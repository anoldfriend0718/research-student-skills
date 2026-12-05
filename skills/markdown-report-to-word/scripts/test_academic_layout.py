"""Round-trip checks for optional academic table and heading configuration."""
from pathlib import Path
import tempfile
import unittest
from docx import Document
from docx.oxml.ns import qn
from convert_report import format_table, heading_options, set_font


class AcademicLayoutTests(unittest.TestCase):
    def test_three_line_table_preserves_merged_content(self):
        d=Document();table=d.add_table(rows=3,cols=3)
        table.style='Light Shading Accent 1'
        for i,row in enumerate(table.rows):
            for j,cell in enumerate(row.cells):cell.text=f'保留文本{i}/{j}'
        table.cell(1,1).merge(table.cell(1,2))
        before=[cell.text for row in table.rows for cell in row.cells]
        cfg={'content_width':450,'table_size':10.5,'table_line':14,
             'figure_max_height':600,'table_border_style':'three_line'}
        format_table(table,d,cfg);format_table(table,d,cfg)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'table.docx';d.save(path);out=Document(path).tables[0]
            self.assertEqual([c.text for row in out.rows for c in row.cells],before)
            self.assertEqual(out.cell(1,1)._tc.grid_span,2)
            self.assertEqual(len(out._tbl.tblPr.findall(qn('w:tblBorders'))),1)
            self.assertIsNone(out._tbl.tblPr.find(qn('w:tblStyle')))
            self.assertEqual(len(out.rows[0]._tr.trPr.findall(qn('w:tblHeader'))),1)
            for i,row in enumerate(out.rows):
                for tc in row._tr.tc_lst:
                    borders=tc.tcPr.find(qn('w:tcBorders'))
                    for side in ['left','right','insideH','insideV']:
                        self.assertEqual(borders.find(qn('w:'+side)).get(qn('w:val')),'nil')
                    top=borders.find(qn('w:top'));bottom=borders.find(qn('w:bottom'))
                    self.assertEqual(top.get(qn('w:val')),'single' if i==0 else 'nil')
                    self.assertEqual(bottom.get(qn('w:val')),'single' if i in (0,2) else 'nil')
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for r in p.runs:self.assertEqual(r.font.size.pt,10.5)

    def test_heading_override_survives_save_and_theme(self):
        d=Document();cfg={'heading_styles':{'3':{'font':'宋体','size':12,'line':18,'bold':True}}}
        h=heading_options(cfg,3);set_font(d.styles['Heading 3'],h['size'],h['font'],h['bold'])
        d.add_paragraph('1.4.2 方法','Heading 3')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'heading.docx';d.save(path);out=Document(path)
            s=out.paragraphs[0].style
            self.assertEqual(s.font.size.pt,12)
            self.assertEqual(s.element.rPr.rFonts.get(qn('w:eastAsia')),'宋体')
            self.assertNotIn(qn('w:eastAsiaTheme'),s.element.rPr.rFonts.attrib)
        self.assertEqual(heading_options({},1)['size'],16)

    def test_invalid_table_mode_does_not_silently_use_grid(self):
        d=Document();table=d.add_table(rows=2,cols=1)
        with self.assertRaises(ValueError):format_table(table,d,{'table_border_style':'unknown'})


if __name__=='__main__':unittest.main()
