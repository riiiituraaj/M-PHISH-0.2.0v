"""Paired Chromium samples over intercepted static documents, no external page visits."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
target = "https://profile.example/"
body = '<html lang="en"><title>Controlled page</title><form><input type="email"></form></html>'


def measure(p, enabled):
    with tempfile.TemporaryDirectory() as profile:
        browser = p.chromium.launch_persistent_context(
            profile,
            channel="chromium",
            headless=True,
            ignore_default_args=["--disable-extensions"],
            args=["--enable-unsafe-extension-debugging"],
        )
        try:
            session = browser.browser.new_browser_cdp_session()
            if enabled:
                session.send("Extensions.loadUnpacked", {"path": str(ROOT / "extension")})
                worker = (
                    browser.service_workers[0]
                    if browser.service_workers
                    else browser.wait_for_event("serviceworker", timeout=6000)
                )
                first = next((p for p in browser.pages if p.url.endswith("/options.html")), None)
                if not first:
                    first = browser.new_page()
                    first.goto(worker.url.replace("background.js", "options.html"))
                first.get_by_role("button", name="Use local protection").click()
                first.get_by_text("You're ready.", exact=False).wait_for()
                assert worker.evaluate(
                    "async()=>!(await chrome.storage.local.get('cloudConsent')).cloudConsent"
                )
            browser.route(
                target + "**", lambda route: route.fulfill(content_type="text/html", body=body)
            )
            page = browser.new_page()
            page.goto(target)
            page.wait_for_timeout(500)
            for other in browser.pages:
                if page != other:
                    other.close()
            client = browser.new_cdp_session(page)
            client.send("Performance.enable")

            def cpu():
                return {
                    proc["id"]: proc["cpuTime"]
                    for proc in session.send("SystemInfo.getProcessInfo")["processInfo"]
                }

            before = cpu()
            start = time.perf_counter()
            for i in range(12):
                page.goto(target + str(i))
                page.wait_for_timeout(150)
            elapsed = time.perf_counter() - start
            after = cpu()
            common = before.keys() & after.keys()
            values = {
                item["name"]: item["value"]
                for item in client.send("Performance.getMetrics")["metrics"]
            }
            if enabled:
                assert worker.evaluate(
                    "async()=>Object.values(await chrome.storage.session.get()).some(x=>x?.origin==='https://profile.example/')"
                )
            return {
                "local_extension": enabled,
                "ms": round(elapsed * 1000, 1),
                "cpu_ms": round(sum(after[key] - before[key] for key in common) * 1000, 1),
                "page_js_heap_bytes": int(values["JSHeapUsedSize"]),
                "processes_in_both_samples": len(common),
            }
        finally:
            browser.close()


with sync_playwright() as p:
    samples = [measure(p, enabled) for enabled in [False, True, True, False, False, True]]
result = {
    "scope": "3 fresh profiles per mode, 12 intercepted same-origin navigations at 150 ms dwell. CPU seconds converted to ms for browser processes present at both endpoints. Heap is the final page renderer JS metric only. Excludes churn and worker memory. No significance or real-world performance claim.",
    "samples": samples,
    "median": {
        mode: {
            k: statistics.median(x[k] for x in samples if x["local_extension"] == enabled)
            for k in ("cpu_ms", "page_js_heap_bytes", "ms")
        }
        for mode, enabled in [("baseline", False), ("local", True)]
    },
}
(ROOT / "artifacts/verification/browser-cost.json").write_text(json.dumps(result, indent=2))
print(result["median"])
