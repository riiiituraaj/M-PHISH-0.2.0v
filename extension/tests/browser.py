"""Loaded MV3 tests against a controlled local fixture, never third-party websites.
Run: .venv/Scripts/python.exe extension/tests/browser.py
"""

import json
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import time
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "web/tests"))
from accessibility import measure, record  # noqa: E402

states = []
sealed = "--archive" in sys.argv
OUT = ROOT / "test-results"
if sealed:
    OUT = OUT / "archive"
OUT.mkdir(exist_ok=True, parents=True)
requests = []
fixture = b"""<!doctype html><html><head><title>Controlled extension fixture</title></head><body><h1>Controlled test fixture</h1><p>Local fixture. No real credentials or downloads.</p><form action="/submitted" method="post"><label>Password <input type="password" name="password" value="TEST_VALUE_NEVER_COLLECT"></label><button type="submit">Sign in</button></form><a id="download" href="/sample.exe?token=TEST_PRIVATE_QUERY">Download fixture</a><script>window.submitted=0;window.downloaded=0;document.addEventListener('submit',e=>{e.preventDefault();window.submitted++});document.addEventListener('click',e=>{if(e.target.id==='download'){e.preventDefault();window.downloaded++}});</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.response({"success": True, "data": {}})
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(fixture)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type,authorization")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def response(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        requests.append({"path": self.path, "body": body})
        if self.path.endswith("/pair/exchange"):
            self.response(
                {
                    "success": True,
                    "data": {"access_token": "controlled-test-token", "expires_in": 1800},
                }
            )
        elif self.path.endswith("/quick-check"):
            self.response(
                {
                    "success": True,
                    "data": {"tier": "UNKNOWN", "deep_required": False, "top_reasons": []},
                }
            )
        elif self.path.endswith("/dynamic-trust/evaluate"):
            self.response(
                {
                    "success": True,
                    "data": {
                        "requires_intervention": True,
                        "intervention_modal": {
                            "message": "Controlled observation: review the destination."
                        },
                    },
                }
            )
        else:
            self.response({"success": True, "data": {}})


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
checks = []
try:
    with (
        tempfile.TemporaryDirectory(prefix="m-phish-extension-") as profile,
        sync_playwright() as p,
    ):
        context = p.chromium.launch_persistent_context(
            profile,
            channel="chromium",
            headless=True,
            timeout=18000,
            ignore_default_args=["--disable-extensions"],
            args=["--enable-unsafe-extension-debugging"],
        )
        cdp = context.browser.new_browser_cdp_session()
        runtime = ROOT
        if sealed:
            runtime = Path(profile) / "unpacked"
            with zipfile.ZipFile(ROOT / "release/m-phish-0.4.0-local.zip") as bundle:
                if any(
                    name.startswith(("/", "\\")) or ".." in Path(name).parts or Path(name).drive
                    for name in bundle.namelist()
                ):
                    raise RuntimeError("Unexpected archive path")
                bundle.extractall(runtime)
        cdp.send("Extensions.loadUnpacked", {"path": str(runtime)})
        context.set_default_timeout(10000)
        worker = (
            context.service_workers[0]
            if context.service_workers
            else context.wait_for_event("serviceworker")
        )
        extension_id = worker.url.split("/")[2]
        welcome = f"chrome-extension://{extension_id}/options.html"
        # Use the tab opened by onInstalled so we also test automatic onboarding.
        for _ in range(100):
            options = next((tab for tab in context.pages if tab.url == welcome), None)
            if options:
                break
            context.pages[0].wait_for_timeout(80)
        else:
            raise AssertionError("Extension did not automatically open its welcome screen")
        expect(options.get_by_role("heading", name="Know before you trust.")).to_be_visible()
        options.bring_to_front()
        states.append(measure(options, "welcome"))
        options.screenshot(path=str(OUT / "welcome.png"), full_page=True)
        options.locator(".shell").screenshot(path=str(OUT / "onboarding.png"))
        options.get_by_role("button", name="Use local protection").click()
        expect(options.get_by_role("status")).to_contain_text("ready")
        checks.append("loaded extension welcome and account-free setup")
        page = context.new_page()
        page.goto(f"{base}/fixture?token=TEST_PRIVATE_QUERY")
        page.wait_for_timeout(350)

        # Load the packaged popup in an inactive tab so it inspects the fixture.
        with context.expect_page() as opened:
            worker.evaluate("()=>chrome.tabs.create({url:chrome.runtime.getURL('popup.html'),active:false})")
        popup = opened.value
        expect(popup.get_by_role("button", name="Check this website")).to_be_visible()
        expect(popup.locator(".host")).to_have_text(base + "/")
        popup.get_by_role("button", name="Check this website").click()
        expect(popup.get_by_role("button", name="Check this website")).to_be_enabled()
        states.append(measure(popup,"local-popup"))
        popup.locator(".popup").screenshot(path=str(OUT / "popup.png"))
        popup.close()
        options.locator(".shell").screenshot(path=str(OUT / "local-settings.png"))

        def pause(selector="button"):
            page.bring_to_front()
            page.locator(selector).first.click()
            review = page.get_by_role("button", name="Review action")
            expect(review).to_be_visible()
            with context.expect_page() as opened:
                review.click()
            prompt = opened.value
            assert prompt.url.startswith(f"chrome-extension://{extension_id}/popup.html?review=")
            prompt.bring_to_front()
            expect(prompt.get_by_role("button", name="Continue once")).to_be_visible()
            return prompt

        prompt = pause()
        assert page.evaluate("window.submitted") == 0
        prompt.get_by_role("button", name="Continue once").evaluate("button=>button.click()")
        assert page.evaluate("window.submitted") == 0
        expect(page.get_by_role("button", name="Continue once")).to_have_count(0)
        checks.append("continuation is in extension UI and requires a trusted click")
        states.append(measure(prompt, "form-paused"))
        prompt.screenshot(path=str(OUT / "form-paused.png"), full_page=True)
        prompt.locator(".popup").screenshot(path=str(OUT / "review.png"))
        prompt.get_by_role("button", name="Continue once").click()
        page.wait_for_function("window.submitted===1")
        prompt.close()
        checks.append("single native form continuation")
        prompt = pause()
        page.locator("form").evaluate("form=>form.action='/changed'")
        prompt.get_by_role("button", name="Continue once").click()
        prompt.close()
        assert page.evaluate("window.submitted") == 1
        checks.append("changed form recipient cannot reuse a pending review")
        prompt = pause("#download")
        assert page.evaluate("window.downloaded") == 0
        prompt.get_by_role("button", name="Continue once").click()
        page.wait_for_function("window.downloaded===1")
        prompt.close()
        checks.append("direct software link paused and continued once")
        prompt = pause()
        page.reload()
        prompt.get_by_role("button", name="Continue once").click()
        expect(prompt.get_by_text("This request is no longer current.")).to_be_visible()
        prompt.close()
        assert page.evaluate("window.submitted") == 0 and not requests
        checks.append("reload invalidates prior document, no local service traffic")
        update = "async settings => {await chrome.storage.local.set(settings);return true}"
        if sealed:
            assert not options.get_by_text("Advanced developer mode").count()
            assert not options.get_by_role("button", name="Connect account").count()
            assert not requests
            checks.append("packaged build has no developer settings or cloud consent")
            prompt = pause()
        else:
            worker.evaluate(
                update,
                {
                    "manual": True,
                    "backendUrl": base,
                    "cloudConsent": True,
                    "protectionMode": "standard",
                },
            )
            page.wait_for_timeout(300)
            paired = options.evaluate(
                "()=>chrome.runtime.sendMessage({type:'pair',code:'controlled-pair-code'})"
            )
            assert paired["availability"] == "paired", paired
            checks.append("developer pairing with controlled API")
            prompt = pause()
            expect(
                prompt.get_by_text("Controlled observation: review the destination.")
            ).to_be_visible()
            prompt.get_by_role("button", name="Cancel action").click()
            prompt.close()
            assert any(x["path"].endswith("/dynamic-trust/evaluate") for x in requests)
            payloads = json.dumps(requests)
            assert (
                "TEST_VALUE_NEVER_COLLECT" not in payloads and "TEST_PRIVATE_QUERY" not in payloads
            )
            cache = worker.evaluate("async()=>JSON.stringify(await chrome.storage.session.get())")
            assert "TEST_PRIVATE_QUERY" not in cache
            checks.append("cloud action redaction, cancellation and session cache privacy")
            prompt = pause()
        worker.evaluate(update, {"protectionEnabled": False})
        expect(page.locator("#m-phish-shield-root")).to_have_count(0)
        prompt.close()
        before = len(requests)
        page.bring_to_front()
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator("#download").click()
        page.goto(f"{base}/fixture2")
        page.wait_for_timeout(2250)
        assert len(requests) == before
        checks.append("off switch removes warnings and suppresses traffic")
        options.bring_to_front()
        options.reload()
        expect(options.get_by_role("heading", name="Protection is paused")).to_be_visible()
        states.append(measure(options, "settings"))
        options.screenshot(path=str(OUT / "settings.png"), full_page=True)
        record(OUT, states)
        context.close()
finally:
    server.shutdown()
    (OUT / "browser-results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "count": len(checks),
                "api": "disabled, runtime ZIP" if sealed else "controlled local substitute",
                "loaded_extension": True,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            },
            indent=2,
        )
    )
print(json.dumps({"passed": len(checks), "checks": checks}, indent=2))
