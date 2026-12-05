"""Portable checks for manifest rejection and OLE preview/package validation."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from zipfile import ZipFile

from docx import Document
from lxml import etree

from mathtype_convert import load_manifest, package_inventory, preview_colors, NS


class MathTypeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def manifest(self, equations):
        p = self.root/'manifest.json'
        p.write_text(json.dumps({'equations': equations}), encoding='utf-8')
        return load_manifest(p)

    def test_roman_labels_and_variable_index_are_preserved(self):
        tex = r'D_{\mathrm{eff}}+x_i+\left\{a\right\}'
        result = self.manifest([{'marker': '[[MT0001]]', 'tex': tex}])
        self.assertEqual(result[0]['tex'], tex)

    def test_duplicate_marker_rejected(self):
        with self.assertRaises(ValueError):
            self.manifest([{'marker': '[[MT0001]]', 'tex': 'x'}]*2)

    def test_unsafe_or_broken_tex_rejected(self):
        for tex in (r'\frac{x}{y', '$x$', '', '\ufffd', r'\color{red}{x}', r'x\tag{2}'):
            with self.subTest(tex=tex), self.assertRaises(ValueError):
                self.manifest([{'marker': '[[MT0001]]', 'tex': tex}])

    def test_colorref_low_byte_red_detected(self):
        # WMF COLORREF is BGR; the high flag byte does not change visible color.
        wmf = b'\0'*18 + struct.pack('<IHI', 5, 0x0209, 0x020000ff) + struct.pack('<IH', 3, 0)
        emf = struct.pack('<III', 24, 12, 0x0000ff) + struct.pack('<II', 14, 8)
        self.assertEqual(preview_colors(wmf, '.wmf'), [255])
        self.assertEqual(preview_colors(emf, '.emf'), [255])

    def test_truncated_record_rejected(self):
        with self.assertRaises(ValueError):
            preview_colors(b'\0'*18 + struct.pack('<IH', 10, 0x0209), '.wmf')

    def test_package_missing_object_relationship_rejected(self):
        p = self.root/'source.docx'
        d = Document();d.add_paragraph('正文');d.save(p)
        with ZipFile(p) as z:
            parts = {n:z.read(n) for n in z.namelist()}
        root = etree.fromstring(parts['word/document.xml'])
        para = root.find('.//w:p', NS)
        obj = etree.SubElement(para, '{'+NS['o']+'}OLEObject')
        obj.set('ProgID', 'Equation.DSMT4');obj.set('{'+NS['r']+'}id', 'missing')
        parts['word/document.xml'] = etree.tostring(root)
        broken = self.root/'broken.docx'
        with ZipFile(broken, 'w') as z:
            for name, data in parts.items():z.writestr(name, data)
        with self.assertRaises(ValueError):package_inventory(broken)

    def test_plain_docx_text_retained(self):
        p = self.root/'plain.docx';d=Document();d.add_paragraph('金额$12；[[MT0001]]');d.save(p)
        result = package_inventory(p)
        self.assertEqual(result['text'], '金额$12；[[MT0001]]')
        self.assertEqual(result['mathtype'], 0)


if __name__ == '__main__':
    unittest.main()
