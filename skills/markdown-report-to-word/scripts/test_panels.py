"""Regression checks for lossless panel views and optional labels."""
import hashlib
import io
import unittest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn
from docx.shared import Pt
from PIL import Image
from convert_report import split_figure,validate_panel_parts


class PanelTests(unittest.TestCase):
    def test_reject_missing_overlapping_and_invalid_regions(self):
        invalid=[[[0,0,100000,49000],[0,50000,100000,100000]],
                 [[0,0,100000,51000],[0,50000,100000,100000]],
                 [[-1,0,100000,50000],[0,50000,100000,100000]],
                 [[0,0,100000,50000.0],[0,50000,100000,100000]]]
        for boxes in invalid:
            with self.subTest(boxes=boxes),self.assertRaises(ValueError):
                validate_panel_parts([{'box':b} for b in boxes])

    def test_original_bytes_caption_and_no_added_labels(self):
        image=Image.new('RGB',(200,300),'white')
        image.paste('red',(10,10,190,140));image.paste('blue',(10,160,190,290))
        stream=io.BytesIO();image.save(stream,format='PNG');blob=stream.getvalue()
        d=Document();d.styles.add_style('ReportPartLabel',WD_STYLE_TYPE.PARAGRAPH)
        intro=d.add_paragraph('First panel explanation.')
        p=d.add_paragraph();p.add_run().add_picture(io.BytesIO(blob),width=Pt(100))
        cap=d.add_paragraph('Original full caption.')
        cfg={'content_width':400,'content_height':700}
        parts=[{'box':[0,0,100000,50000],'width':300,'label':'a','after_paragraph_prefix':'First panel'},
               {'box':[0,50000,100000,100000],'width':300,'label':'b'}]
        record,_=split_figure(d,d._element.body,[p._p],cap._p,'1.1-1',{'parts':parts},cfg,10000)
        self.assertEqual(record['generated_labels'],[])
        self.assertEqual(record['source_sha256'],hashlib.sha256(blob).hexdigest())
        self.assertEqual(len(d.inline_shapes),2)
        self.assertEqual(len(d._element.body.xpath('.//w:t[text()="Original full caption."]')),1)
        self.assertEqual(len(d._element.body.xpath('.//w:pPr/w:pStyle[@w:val="ReportPartLabel"]')),0)
        ids=[n.get('id') for n in d._element.body.xpath('.//wp:docPr')]
        self.assertEqual(len(ids),len(set(ids)))
        for shape in d.inline_shapes:
            rid=shape._inline.xpath('.//a:blip')[0].get(qn('r:embed'))
            self.assertEqual(d.part.related_parts[rid].blob,blob)
            self.assertAlmostEqual(shape.width.pt,300)
            self.assertAlmostEqual(shape.height.pt,225)
        self.assertEqual(intro._p.getnext().tag,qn('w:tbl'))


if __name__=='__main__':unittest.main()
