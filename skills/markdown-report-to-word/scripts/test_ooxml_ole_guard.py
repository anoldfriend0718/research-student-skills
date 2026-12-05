"""Synthetic package and rendered-page checks. No Word installation required."""
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from zipfile import ZIP_STORED, ZipFile

from ooxml_ole_guard import DOCUMENT, audit_rels, inspect_ole, scan_blank_pages, transplant_toc


NAMESPACES = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:v="urn:schemas-microsoft-com:vml"'
)
OPC = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
OLE_PART = "word/embeddings/equation.bin"
PREVIEW = "word/media/preview.wmf"
OLE = b"synthetic OLE bytes"
WMF = b"synthetic WMF bytes"


def text(value: str) -> str:
    return f"<w:r><w:t>{value}</w:t></w:r>"


def char(kind: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'


def instruction(value: str) -> str:
    return f'<w:r><w:instrText xml:space="preserve">{value}</w:instrText></w:r>'


def pageref(anchor: str, cache: str) -> str:
    return char("begin") + instruction(f" PAGEREF {anchor} ") + char("separate") + cache + char("end")


def toc_row(title: str, page: str, anchor: str | None, mode: str = "complex") -> str:
    cache = "".join(text(value) for value in page.split("|"))
    if anchor and mode == "complex":
        cache = pageref(anchor, cache)
    elif anchor and mode == "simple":
        cache = f'<w:fldSimple w:instr=" PAGEREF &quot;{anchor}&quot; ">{cache}</w:fldSimple>'
    return text(title) + "<w:r><w:tab/></w:r>" + cache


def toc(rows: list[str]) -> str:
    result = "</w:p><w:p>".join(rows)
    return ("<w:p>" + char("begin") + instruction(" T") + instruction("OC ") +
            char("separate") + result + char("end") + "</w:p>")


def ole_run(geometry="width:36pt; height:12pt", rid="one", preview="pic") -> str:
    return (
        '<w:r><w:rPr><w:position w:val="-3"/></w:rPr><w:object>'
        f"<v:shape id='_shape' style='{geometry}'><v:imagedata r:id='{preview}'/></v:shape>"
        f'<o:OLEObject ProgID="Equation.DSMT4" Type="Embed" ShapeID="_shape" r:id="{rid}"/>'
        "</w:object></w:r>"
    )


def bookmark(name: str, number: int) -> str:
    return (
        f'<w:p><w:bookmarkStart w:id="{number}" w:name="{name}"/>'
        f'{text("Heading")}<w:bookmarkEnd w:id="{number}"/></w:p>'
    )


def document(body: str, *, anchors=("_One", "_Two"), rid="one", preview="pic", ole_geometry=None) -> bytes:
    geometry = ole_geometry or "width:36pt; height:12pt"
    before = "<w:p>" + text("Equation near text") + ole_run(geometry, rid, preview) + "</w:p>"
    after = "".join(bookmark(anchor, i) for i, anchor in enumerate(anchors, 1))
    after += "<w:p>" + pageref(anchors[0], text("101")) + "</w:p>" if anchors else ""
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<w:document {NAMESPACES}><!-- keep spacing --><w:body>'
            f'{before}{body}{after}</w:body></w:document>').encode("utf-8")


def relation(rid: str, target: str, mode="Internal") -> str:
    return f'<Relationship Id="{rid}" Type="urn:test" Target="{target}" TargetMode="{mode}"/>'


def relationships(*relations: str) -> bytes:
    return (f"<Relationships {OPC}>" + "".join(relations) + "</Relationships>").encode("utf-8")


def write_package(path: Path, xml: bytes, *, rid="one", preview="pic", extra=None, extra_rels=()) -> Path:
    with ZipFile(path, "w", compression=ZIP_STORED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("_rels/.rels", relationships(relation("main", DOCUMENT)))
        archive.writestr(DOCUMENT, xml)
        archive.writestr("word/_rels/document.xml.rels", relationships(
            relation(rid, "embeddings/equation.bin"), relation(preview, "/word/media/pre%76iew.wmf"),
            relation("external", "https://example.test/image.png", "External"), *extra_rels))
        archive.writestr(OLE_PART, OLE)
        archive.writestr(PREVIEW, WMF)
        for part, content in (extra or {}).items():
            archive.writestr(part, content)
    return path


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.target = self.directory / "target.docx"
        self.donor = self.directory / "refreshed.docx"
        self.output = self.directory / "output.docx"

    def test_inspect_ole_order_geometry_and_reindexed_relationships(self):
        body = "<w:p>" + ole_run("width:24pt;height:9pt") + "</w:p>"
        revised = "<w:p>" + ole_run("width:24pt;height:9pt", "rId35", "rId42") + "</w:p>"
        write_package(self.target, document(body))
        write_package(self.donor, document(revised, rid="rId35", preview="rId42"),
                      rid="rId35", preview="rId42")
        rows = inspect_ole(self.target)
        self.assertEqual(rows, inspect_ole(self.donor))
        self.assertEqual([row["index"] for row in rows], [1, 2])
        self.assertEqual(rows[0]["context"], "Equation near text")
        self.assertEqual(rows[0]["position_half_points"], "-3")
        self.assertEqual([row["shapes"][0]["width"] for row in rows], ["36pt", "24pt"])
        self.assertEqual(rows[1]["shapes"][0]["height"], "9pt")
        self.assertEqual(rows[0]["payload"]["sha256"], sha256(OLE).hexdigest())
        self.assertEqual(rows[0]["previews"][0]["sha256"], sha256(WMF).hexdigest())

    def test_relationships_reachability_resolved_uris_and_external_links(self):
        write_package(self.target, document(""))
        report = audit_rels(self.target)
        self.assertTrue(report["ok"])
        self.assertEqual(report["internal_relationships"], 3)
        self.assertEqual(report["external_relationships"], 1)

    def test_relationships_missing_escaping_and_orphan_chain(self):
        extras = {"word/unlinked.xml": "<x/>",
                  "word/_rels/unlinked.xml.rels": relationships(relation("isolated", "media/orphan.emf")),
                  "word/media/orphan.emf": b"x", "word/embeddings/unused.bin": b"y"}
        write_package(self.target, document(""), extra=extras, extra_rels=(
            relation("broken", "media/missing.wmf"), relation("escape", "../../outside.bin")))
        report = audit_rels(self.target)
        self.assertFalse(report["ok"])
        self.assertEqual([item["id"] for item in report["relationship_errors"]], ["broken", "escape"])
        self.assertEqual(report["orphan_parts"], ["word/embeddings/unused.bin", "word/media/orphan.emf"])

    def test_audit_reports_bad_crc(self):
        write_package(self.target, document(""))
        self.target.write_bytes(self.target.read_bytes().replace(WMF, b"x" * len(WMF)))
        self.assertEqual(audit_rels(self.target), {"ok": False, "bad_crc": PREVIEW})

    def test_transplant_patches_only_cache_bytes_and_keeps_target_objects(self):
        original = document(toc([toc_row("Theory &amp; results", "1|2", "_One"),
                                 toc_row("Appendix", "iii", "_Two", "simple")]))
        donor = document(toc([toc_row("Theory &amp; results", "7", "_One", "simple"),
                              toc_row("Appendix", "xii", "_New")]),
                         anchors=("_One", "_New"), ole_geometry="width:90pt;height:60pt")
        write_package(self.target, original)
        write_package(self.donor, donor)
        result = transplant_toc(self.target, self.donor, self.output)
        self.assertEqual(result["changed_entries"], 2)
        self.assertEqual([item["matched_by"] for item in result["rows"]], ["PAGEREF", "title_and_ordinal"])
        self.assertEqual(inspect_ole(self.target), inspect_ole(self.output))
        expected = original.replace(text("1").encode(), text("7").encode(), 1)
        expected = expected.replace(text("2").encode(), text("").encode(), 1)
        expected = expected.replace(b">iii<", b">xii<", 1)
        with ZipFile(self.target) as left, ZipFile(self.output) as right:
            self.assertIsNone(right.testzip())
            self.assertEqual(right.namelist(), left.namelist())
            self.assertEqual(right.read(DOCUMENT), expected)
            for name in left.namelist():
                if name != DOCUMENT:
                    self.assertEqual(right.read(name), left.read(name))
                    self.assertEqual(right.getinfo(name).CRC, left.getinfo(name).CRC)

    def test_tab_cache_without_pageref(self):
        write_package(self.target, document(toc([toc_row("Unlinked", "9", None)])))
        write_package(self.donor, document(toc([toc_row("Unlinked", "15", None)])))
        result = transplant_toc(self.target, self.donor, self.output)
        self.assertEqual(result["rows"][0]["new_page"], "15")
        self.assertEqual(result["rows"][0]["matched_by"], "title_and_ordinal")

    def test_rejects_tab_fallback_when_toc_can_omit_page_numbers(self):
        target = toc([toc_row("Part", "IV", None)]).replace(instruction("OC "), instruction(r"OC \n "))
        donor = toc([toc_row("Part", "V", None)]).replace(instruction("OC "), instruction(r"OC \n "))
        write_package(self.target, document(target))
        write_package(self.donor, document(donor))
        with self.assertRaisesRegex(ValueError, "no unambiguous terminal page cache"):
            transplant_toc(self.target, self.donor, self.output)

    def test_no_matching_toc_ignores_pageref_in_body(self):
        write_package(self.target, document(""))
        write_package(self.donor, document(""))
        with self.assertRaisesRegex(ValueError, "No matching TOC"):
            transplant_toc(self.target, self.donor, self.output)
        self.assertFalse(self.output.exists())

    def test_rejects_swapped_live_bookmarks_even_if_titles_match(self):
        write_package(self.target, document(toc([toc_row("A", "1", "_One"), toc_row("B", "2", "_Two")])))
        write_package(self.donor, document(toc([toc_row("A", "2", "_Two"), toc_row("B", "1", "_One")])))
        with self.assertRaisesRegex(ValueError, "conflicting anchors"):
            transplant_toc(self.target, self.donor, self.output)
        self.assertFalse(self.output.exists())

    def test_rejects_repeated_titles_when_bookmarks_regenerate(self):
        write_package(self.target, document(toc([toc_row("A", "1", "_One"), toc_row("A", "2", "_Two")])))
        write_package(self.donor, document(toc([toc_row("A", "3", "_New1"), toc_row("A", "4", "_New2")]),
                                           anchors=("_New1", "_New2")))
        with self.assertRaisesRegex(ValueError, "repeated title"):
            transplant_toc(self.target, self.donor, self.output)

    def test_rejects_revision_inside_page_cache(self):
        markup = text("A") + pageref("_One", f"<w:ins>{text('2')}</w:ins>")
        write_package(self.target, document(toc([markup])))
        write_package(self.donor, document(toc([toc_row("A", "3", "_One")])))
        with self.assertRaisesRegex(ValueError, "protected TOC page cache"):
            transplant_toc(self.target, self.donor, self.output)

    def test_existing_output_is_not_overwritten(self):
        write_package(self.target, document(toc([toc_row("A", "1", "_One")])))
        write_package(self.donor, document(toc([toc_row("A", "2", "_One")])))
        self.output.write_bytes(b"existing result")
        with self.assertRaises(FileExistsError):
            transplant_toc(self.target, self.donor, self.output)
        self.assertEqual(self.output.read_bytes(), b"existing result")

    @unittest.skipUnless(find_spec("pymupdf") or find_spec("fitz"), "PyMuPDF is optional")
    def test_pdf_blank_headers_raster_and_vector_content(self):
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        pdf_path = self.directory / "pages.pdf"
        with fitz.open() as pdf:
            page = pdf.new_page(width=300, height=400)
            page.insert_text((15, 20), "Header")
            page.insert_text((15, 390), "Footer")
            page = pdf.new_page(width=300, height=400)
            page.draw_line((120, 190), (180, 200), width=0.8)
            page = pdf.new_page(width=300, height=400)
            ppm = b"P6\n2 2\n255\n" + bytes((0, 0, 0)) * 4
            page.insert_image(fitz.Rect(100, 100, 120, 120), stream=ppm)
            pdf.save(pdf_path)
        report = scan_blank_pages(pdf_path, header=0.09, footer=0.09)
        self.assertEqual(report["blank_pages"], [1])
        self.assertEqual(scan_blank_pages(pdf_path, header=0, footer=0)["blank_pages"], [])

    def test_rejects_invalid_pdf_crop(self):
        with self.assertRaisesRegex(ValueError, "crop fractions"):
            scan_blank_pages(self.directory / "sample.pdf", header=0.6, footer=0.4)


if __name__ == "__main__":
    unittest.main()
