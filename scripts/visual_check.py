"""Measure this build on loopback, with a signed-out session and no website visits."""

import json
import os
import statistics

from browser_check import ROOT, WEB, WEB_PORT, server
from playwright.sync_api import expect, sync_playwright

dest = ROOT / "artifacts/aegis/screens"
dest.mkdir(exist_ok=True, parents=True)
with (
    server(
        [
            "node",
            "node_modules/next/dist/bin/next",
            "start",
            "-H",
            "127.0.0.1",
            "-p",
            str(WEB_PORT),
        ],
        WEB,
        os.environ.copy(),
        ROOT / "web",
    ),
    sync_playwright() as pw,
):
    browser = pw.chromium.launch(channel="chromium", args=["--disable-webgl"])
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.route(
        "**/api/v1/**",
        lambda r: r.fulfill(
            status=401,
            headers={
                "Access-Control-Allow-Origin": WEB,
                "Access-Control-Allow-Credentials": "true",
            },
            json={"success": False},
        ),
    )
    page.add_init_script("""
      window.metrics={lcp:null,cls:0};
      new PerformanceObserver(l=>{for(const e of l.getEntries())metrics.lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});
      new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)metrics.cls+=e.value}).observe({type:'layout-shift',buffered:true});
    """)
    page.goto(WEB)
    page.evaluate("document.fonts.ready")
    expect(page.get_by_role("link", name="Sign in", exact=True)).to_be_visible()
    page.wait_for_timeout(1600)
    timing = page.evaluate("""() => {
       const nav=performance.getEntriesByType('navigation')[0];
       return {...window.metrics, load_ms:nav.loadEventEnd,dom_ready_ms:nav.domContentLoadedEventEnd,
           first_contentful_paint_ms: performance.getEntriesByName('first-contentful-paint')[0]?.startTime,
           javascript_transfer_bytes:performance.getEntriesByType('resource').filter(x=>x.initiatorType==='script').reduce((t,r)=>t+r.transferSize,0),
           js_heap_bytes:performance.memory?.usedJSHeapSize, webgl:!!document.createElement('canvas').getContext('webgl')};
    }""")
    before = page.locator(".optics").evaluate("e=>getComputedStyle(e).transform")
    page.mouse.move(1230, 240, steps=10)
    frames = page.evaluate("""()=>new Promise(resolve=>{const d=[];let last=performance.now();
        function tick(t){if(t>last)d.push(t-last);last=t;if(d.length===90)resolve(d);else requestAnimationFrame(tick)}
        requestAnimationFrame(tick)})""")
    assert page.locator(".optics").evaluate("e=>getComputedStyle(e).transform") != before
    page.emulate_media(reduced_motion="reduce")
    expect(page.locator(".assembly")).to_have_css("animation-name", "none")
    for w, h in [(1440, 900), (1280, 720), (768, 1024), (390, 844), (320, 700)]:
        page.set_viewport_size({"width": w, "height": h})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        page.screenshot(path=str(dest / f"home-{w}.png"))
    page.get_by_label("Website URL").fill("no such link")
    page.get_by_role("button", name="Check a website").click()
    expect(page.get_by_role("alert").filter(has_text="Enter a website")).to_be_visible()
    page.get_by_label("Website URL").fill("https://example.com/private?drop=hidden")
    page.get_by_role("button", name="Check a website").click()
    expect(page.get_by_role("heading", name="Not enough information")).to_be_visible()
    assert "hidden" not in page.locator("main").inner_text()
    page.get_by_role("button", name="Destination", exact=True).click()
    for name in ("Start local protection", "Check the current website", "Review a paused action"):
        page.get_by_role("button", name=name).click()
        panel = page.locator(".showcase img")
        panel.scroll_into_view_if_needed()
        expect(panel).to_have_attribute(
            "src",
            ["/welcome.png", "/popup.png", "/review.png"][
                (
                    "Start local protection",
                    "Check the current website",
                    "Review a paused action",
                ).index(name)
            ],
        )
        assert panel.evaluate("async img=>{await img.decode();return img.naturalWidth>0}")
    data = {
        "scope": "Single Chromium headless run, simulated signed-out session, desktop 1440x900, WebGL disabled. LCP/CLS sampled before interaction, no field INP.",
        "version": browser.version,
        "metrics": timing,
        "frame_count": len(frames),
        "frame_median_ms": statistics.median(frames),
        "frame_p95_ms": sorted(frames)[85],
        "verified": [
            "pointer response",
            "reduced motion",
            "no page overflow 320/390/768/1280/1440",
            "invalid input",
            "private query omitted",
            "walkthrough controls",
        ],
    }
    (dest.parent / "performance.json").write_text(json.dumps(data, indent=2))
    browser.close()
    print(data)
