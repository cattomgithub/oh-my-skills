"""Local collection permissions, with no browser, external service or model required."""
import contextlib
import ctypes
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_handoff_desktop import manifest
from scripts import codex_collect, collection_runtime as runtime, fedwatch, gl_pmi, gl_sources
from scripts import xa_browser, xa_iron_browser, xa_sources


class RuntimeTests(unittest.TestCase):
    def test_sandbox_membership_and_unknown_status(self):
        with patch.object(sys, "platform", "darwin"), patch.object(ctypes, "CDLL") as lib:
            for code, state in [(0, "outside"), (1, "inside"), (-1, "unknown")]:
                lib.return_value.sandbox_check.return_value = code
                self.assertEqual(runtime.macos_sandbox(), state)
            lib.side_effect = OSError()
            self.assertEqual(runtime.macos_sandbox(), "unknown")
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(runtime.macos_sandbox(), "not-applicable")

    def test_preflight_never_starts_playwright(self):
        with patch.object(codex_collect, "detect_codex", return_value={"found": True}), \
             patch.object(runtime, "macos_sandbox", return_value="inside"), \
             patch.object(codex_collect.snapshots, "preflight", return_value={"status": "access_denied"}), \
             patch.object(runtime, "collector_python", return_value=("/project/env/python", ("xlrd",))), \
             patch.object(runtime, "isolated_chrome", side_effect=AssertionError), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(codex_collect.main(["detect"]), 0)
            result = json.loads(out.getvalue())
            self.assertTrue(result.pop("host_review")["antigravity_review_required"])
            self.assertEqual(result, dict(found=True, host_macos_sandbox="inside",
                             collector_python="/project/env/python", missing_modules=["xlrd"],
                             snapshot_preflight={"status": "access_denied"}))

    def test_prefer_complete_environment_and_fall_back(self):
        with tempfile.TemporaryDirectory() as root:
            skill = Path(root)/"skill"
            (Path(root)/".git").mkdir()
            venv = Path(root)/".venv/bin/python3"
            venv.parent.mkdir(parents=True)
            venv.touch()
            probe = runtime.collector_python.__wrapped__
            with patch.object(runtime, "ROOT", skill), patch.object(runtime, "_probe") as check:
                check.return_value = set(runtime.DEPENDENCIES)
                self.assertEqual(probe(), (str(venv), ()))
                check.assert_called_once_with(venv)
                check.side_effect = [None, {"playwright.sync_api", "pypdf"}]
                self.assertEqual(probe(), (sys.executable, ("xlrd",)))
                check.side_effect = [{"pypdf"}, set(runtime.DEPENDENCIES)]
                self.assertEqual(probe(), (sys.executable, ()))

    def test_all_browser_entries_stop_before_driver_in_sandbox(self):
        now = datetime.now(timezone.utc)
        calls = [fedwatch.read_page, lambda: gl_sources.rendered(gl_pmi.DIRECTORY),
                 lambda: xa_browser.render(xa_browser.HSI, 2, now), lambda: xa_iron_browser.capture(now, 1)]
        fake = Mock()
        with patch.dict(sys.modules, {"playwright.sync_api": fake}):
            for state in ("inside", "unknown"):
                with patch.object(runtime, "macos_sandbox", return_value=state):
                    for call in calls:
                        with self.assertRaisesRegex(runtime.BrowserUnavailable, "Chrome not started"):
                            call()
            fake.sync_playwright.assert_not_called()

    def test_blocked_iron_keeps_other_evidence_and_action(self):
        args = xa_sources.arguments(["--no-vendors", "--metrics", "XA-IRON", "XA-EURUSD", "--periods", "1",
                                     "--as-of", "2026-12-28T20:00:00Z"])
        xml = b'<Envelope><Cube><Cube time="2026-12-24"><Cube currency="USD" rate="1.02"/></Cube></Cube></Envelope>'
        with patch.object(runtime, "macos_sandbox", return_value="inside"), \
                patch.object(xa_sources.policy_data, "fetch", return_value=xml):
            result = xa_sources.Reader(args).collect()
        self.assertEqual(result["missing"], ["XA-IRON"])
        self.assertIn("Chrome not started", result["attempts"][xa_iron_browser.URL])
        self.assertTrue(any("XA-IRON" in task["metrics"] for task in result["browser_tasks"]))
        self.assertEqual(result["rows"][0]["metric"], "XA-EURUSD")

    def test_failed_launch_is_not_repeated_for_next_publisher(self):
        fake = Mock(Error=RuntimeError)
        driver = Mock()
        fake.sync_playwright.return_value = contextlib.nullcontext(driver)
        launch = driver.chromium.launch
        launch.side_effect = RuntimeError("failed launch with private diagnostic")
        with patch.dict(sys.modules, {"playwright.sync_api": fake}), \
                patch.object(runtime, "_launch_failed", False), \
                patch.object(runtime, "macos_sandbox", return_value="outside"):
            with self.assertRaisesRegex(runtime.BrowserUnavailable, "could not start"):
                fedwatch.read_page()
            with self.assertRaisesRegex(runtime.BrowserUnavailable, "already failed"):
                gl_sources.rendered(gl_pmi.DIRECTORY)
        launch.assert_called_once()
        self.assertTrue(launch.call_args.kwargs["chromium_sandbox"])

    @unittest.skipUnless(os.environ.get("MACRO_BROWSER_SKILL"), "opt in to isolated Chrome checks")
    def test_chrome_attachment_is_read_before_cleanup(self):
        from test_gl_pmi import pdf, URL
        from pypdf import PdfReader
        raw = pdf()
        with tempfile.TemporaryDirectory() as root:
            evidence = Path(root).resolve() / "evidence"
            evidence.mkdir()
            with contextlib.chdir(evidence), runtime.isolated_chrome() as (browser, _):
                page = browser.new_page(accept_downloads=True, service_workers="block")
                # Fulfill the synthetic release locally. Never request a real publisher page.
                page.route("**/*", lambda route: route.fulfill(body=raw, content_type="application/pdf",
                           headers={"Content-Disposition": 'attachment; filename="' + URL.split("/")[-1] + '.pdf"'}))
                body = gl_pmi.press(page, URL)
                self.assertEqual(body, raw)
                self.assertTrue(any(evidence.glob("macro-downloads-*")))
            self.assertEqual(list(evidence.iterdir()), [])
            self.assertIn("Manufacturing PMI", PdfReader(io.BytesIO(body)).pages[0].extract_text())

    @unittest.skipUnless(os.environ.get("MACRO_BROWSER_SKILL"), "opt in to isolated Chrome checks")
    def test_pmi_view_more_new_tab_and_attachment(self):
        from test_gl_pmi import pdf, URL
        raw = pdf()
        html = ('<div class="listItem"><span class="releaseTitle">JPMorgan Global Manufacturing PMI</span>'
                f'<a target="_blank" href="{URL}">View More</a></div>')
        with runtime.isolated_chrome() as (browser, _):
            for mode in ("attachment", "inline"):
                page = browser.new_page(accept_downloads=True, service_workers="block")
                def serve(route):
                    url = route.request.url
                    if url == gl_pmi.DIRECTORY:
                        route.fulfill(body=html, content_type="text/html")
                    elif url == URL:
                        route.fulfill(body=raw, content_type="application/pdf",
                                      headers={"Content-Disposition": f'{mode}; filename="{URL.split("/")[-1]}.pdf"'})
                    else:
                        route.abort()
                page.context.route("**/*", serve)
                page.goto(gl_pmi.DIRECTORY)
                # Chrome may return its viewer shell. APIRequestContext is separate
                # from Page.route, so fulfill the exact public file re-read locally too.
                with patch.object(page.request, "get", return_value=Mock(ok=True, url=URL, body=lambda: raw)) as get:
                    self.assertEqual(gl_pmi.press(page, URL), raw)
                    if get.called:
                        get.assert_called_once_with(URL, max_redirects=0, timeout=25000)
                page.context.close()

    @unittest.skipUnless(os.environ.get("MACRO_BROWSER_SKILL"), "opt in to isolated Chrome checks")
    def test_cme_embedded_rows_with_zero_endpoint(self):
        frame = "https://cmegroup-tools.quikstrike.net/example"
        grid = """<table><tr><th>Meeting Date</th><th>Contract</th></tr>
            <tr><td>27 Jan 2027</td><td>ZQF7</td></tr>
            <tr><th>Target Rate (bps)</th><th>Probability(%)</th></tr>
            <tr><th></th><th>Now</th></tr>
            <tr><td>400-425 (Current)</td><td>50.0%</td></tr>
            <tr><td>425-450</td><td>50.0%</td></tr>
            <tr><td>450-475</td><td>0.0%</td></tr>
            <tr><td>Data as of 23 Dec 2026 02:00:00 CT</td></tr></table>"""
        with runtime.isolated_chrome() as (browser, error):
            context = browser.new_context()
            def serve(route):
                if route.request.url == frame:
                    route.fulfill(body=grid, content_type="text/html")
                elif route.request.url == fedwatch.PAGE:
                    route.fulfill(body=f'<div style="height:1400px">Quick links</div><iframe src="{frame}"></iframe>',
                                  content_type="text/html")
                else:
                    route.abort()
            context.route("**/*", serve)
            fake = Mock()
            fake.new_page.return_value = context.new_page()
            with patch.object(fedwatch, "isolated_chrome", return_value=contextlib.nullcontext((fake,error))):
                data, bins = fedwatch.read_page()
                self.assertEqual(fedwatch.parse_current(data, bins)["probabilities_pct"]["450-475bp"], "0.0")

    def test_fedwatch_http_denial_stops_and_transport_errors_are_redacted(self):
        with patch.object(fedwatch, "_read_page", side_effect=ValueError("official page unavailable (HTTP 403)")) as get:
            with self.assertRaises(ValueError):
                fedwatch.read_page()
            get.assert_called_once_with()
        problem = RuntimeError("net::ERR_HTTP2_PROTOCOL_ERROR https://example.org/private")
        notice = runtime.page_error("CME navigation", problem)
        self.assertNotIn("private",notice)
        with patch.object(fedwatch, "_read_page", side_effect=[ValueError(notice),("grid",[])]) as get:
            self.assertEqual(fedwatch.read_page(),("grid",[]))
            get.assert_called_with(http1=True)

    def test_cli_separates_authenticated_sources_and_browser(self):
        task = manifest("US-FEDWATCH", "GL-PMI")
        task.update(lock="test", relevant_refs=[])
        with patch.object(runtime, "collector_python", return_value=("/local env/bin/python3", ())):
            prompt = codex_collect._build_cli_prompt(task, Path("/task"))
        for part in ('"/local env/bin/python3" -B', '--no-browser', '--no-vendors --metrics',
                     '--cme-only --live --as-of', '--browser --metrics', '--current-file', '--market-calendar',
                     '--release-list', '--iron-text', 'require_escalated', '停止同条件重试'):
            self.assertIn(part, prompt)
        self.assertNotIn('manifest.json" --browser --pmi-dir', prompt)
        desktop = codex_collect.handoff_desktop.build_prompt(task)
        for part in ("/local env", "/task", "require_escalated"):
            self.assertNotIn(part, desktop)
