"""Private research import and anonymous browser handling of official PMI files."""
import contextlib
from importlib.util import find_spec
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import report_samples
from scripts import gl_pmi, gl_sources as gl, gl_tables


ID = "ab12" * 8
URL = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + ID
ARGS = ["--purpose", "personal-education", "--metrics", "GL-PMI", "--periods", "1"]
TEXT = """S&P Global JPMorgan Global Manufacturing PMI
April 2026 Index, sa, >50 = improvement m/m.
Global Manufacturing PMI at 51.3 in April
The J.P.Morgan Global Manufacturing PMI posted 51.3 in April.
The Manufacturing Output Index average in 2026 was 54.9.
Embargoed until 1100 EDT (1500 UTC ) 1 May 2026"""


def pdf():
    """Single page synthetic release using a built-in PDF font."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject as N
    out = io.BytesIO()
    doc = PdfWriter()
    page = doc.add_blank_page(width=595, height=842)
    font = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N("/Helvetica")})
    page[N("/Resources")] = DictionaryObject({N("/Font"): DictionaryObject({N("/F1"): font})})
    stream = DecodedStreamObject()
    lines = "".join("(" + line.replace("(", "\\(").replace(")", "\\)") + ") Tj T* " for line in TEXT.splitlines())
    stream.set_data(("BT /F1 10 Tf 14 TL 24 800 Td " + lines + "ET").encode())
    page[N("/Contents")] = stream
    doc.write(out)
    return out.getvalue()


class PmiDownloads(unittest.TestCase):
    @unittest.skipUnless(find_spec("pypdf"), "optional pypdf")
    def test_retained_file_is_eligible_traceable_and_never_overwritten(self):
        raw = pdf()
        with tempfile.TemporaryDirectory() as root, patch.object(gl, "fetch", return_value=raw):
            filename = Path(root)/(ID+".pdf")
            def collect(at):
                args = gl.arguments(ARGS+["--url", URL, "--pmi-dir", root, "--as-of", at])
                return gl.Reader(args).collect()
            self.assertTrue(collect("2026-05-01T14:59Z")["missing"])
            self.assertFalse(filename.exists())
            for _ in range(2):
                result = collect("2026-05-01T15:00Z")
                self.assertTrue(result["evidence"][URL]["retained_pdf"])
                self.assertNotIn(root, json.dumps(result))
                self.assertEqual(filename.read_bytes(), raw)
            filename.write_bytes(b"existing evidence")
            self.assertTrue(collect("2026-05-01T15:00Z")["missing"])
            self.assertEqual(filename.read_bytes(), b"existing evidence")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gl.arguments(["--metrics", "GL-PMI", "--pmi-dir", root])

    @unittest.skipUnless(find_spec("pypdf"), "optional pypdf")
    def test_original_pdf_import_before_and_after_embargo(self):
        with tempfile.TemporaryDirectory() as root, patch.object(gl, "fetch") as get:
            path = Path(root)/(ID+" (1).pdf")
            path.write_bytes(pdf())
            def run(at):
                args = gl.arguments(ARGS+["--offline", "--pmi-pdf", str(path), "--as-of", at])
                return gl.Reader(args).collect()
            self.assertEqual(run("2026-05-01T14:59Z")["missing"], ["GL-PMI"])
            result = run("2026-05-01T15:00Z")
            get.assert_not_called()
            row, = result["rows"]
            self.assertEqual((row["period"], row["value"], row["released"]),
                             ("2026-04", "51.3", "2026-05-01T15:00:00+00:00"))
            self.assertEqual((row["source"], result["evidence"][URL]["method"]), (URL, "local-pdf"))
            self.assertNotIn(root, json.dumps(result))
            self.assertFalse(result["needs_web_check"])
            older = run("2026-06-30T15:00Z")
            self.assertIn("GL-PMI/lag", older["issues"])
            self.assertTrue(older["browser_tasks"])
            self.assertEqual(older["rows"][0]["period"], "2026-04")

    def test_only_authorized_official_files(self):
        filename = ID + ".pdf"
        for args in (["--metrics", "GL-PMI", "--pmi-pdf", filename],
                     ["--metrics", "GL-BDI", "--purpose", "personal-education", "--pmi-pdf", filename],
                     ARGS+["--pmi-pdf", "other.pdf"],
                     ARGS+["--pmi-pdf", filename, "--file", URL, "copy.pdf"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gl.arguments(args)
        with self.assertRaises(ValueError):
            gl_pmi.check_pdf(b"%PDF-1.4", URL, "b"*32+".pdf")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/filename
            path.write_text(TEXT)
            result = gl.Reader(gl.arguments(ARGS+["--offline", "--pmi-pdf", str(path)])).collect()
            self.assertFalse(result["rows"])
            self.assertEqual(result["browser_tasks"][0]["pdf_links"], [URL])
            self.assertIn("--pmi-pdf", result["browser_tasks"][0]["action"])

    def test_reject_wrong_issue_and_other_indices(self):
        for bad in (TEXT.replace("April 2026", "April 2025"), TEXT.replace("posted 51.3", "posted 51.2"),
                    TEXT.replace("JPMorgan Global Manufacturing", "JPMorgan Global Composite"),
                    TEXT+"\nEmbargoed until 1100 EDT (1500 UTC ) 2 May 2026"):
            with self.assertRaises(ValueError):
                list(gl_tables.pmi(bad.encode()))

    @unittest.skipUnless(find_spec("playwright"), "optional playwright")
    def test_public_download_or_inline_pdf_only(self):
        from playwright.sync_api import Error
        page = Mock()
        page.goto.side_effect = Error("Download is starting")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"temporary"
            data = b"%PDF-1.4\n"
            path.write_bytes(data)
            download = page.wait_for_event.return_value
            download.url, download.suggested_filename = URL, ID+".pdf"
            download.path.return_value = path
            self.assertEqual(gl_pmi.press(page, URL), data)
            download.url = URL+"?token=invalid"
            with self.assertRaises(ValueError):
                gl_pmi.press(page, URL)
        page = Mock()
        response = page.goto.return_value
        response.url, response.ok, response.headers = URL, True, {"content-type":"application/pdf"}
        response.body.return_value = data
        self.assertEqual(gl_pmi.press(page, URL), data)
        response.body.return_value = b'<!doctype html><embed type="application/pdf">'
        response.ok = False
        with self.assertRaises(ValueError):
            gl_pmi.press(page, URL)
        page.request.get.assert_not_called()
        response.ok = True
        page.request.get.return_value = Mock(ok=True, url=URL, body=lambda: data)
        self.assertEqual(gl_pmi.press(page, URL), data)
        page.request.get.assert_called_once_with(URL, max_redirects=0, timeout=25000)
