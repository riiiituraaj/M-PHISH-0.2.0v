"""Loopback-only verification. Reuses no user profiles, services or account databases."""

import base64
import contextlib
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from datetime import UTC,datetime,timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TRUST_CHECK="--trust" in sys.argv
CNN_EVIDENCE = "--cnn" in sys.argv
OUT = ROOT / ("artifacts/trust" if TRUST_CHECK else "artifacts/cnn" if CNN_EVIDENCE else "artifacts/verification")
WEB_PORT = int(os.getenv("LOCAL_WEB_PORT", "3000"))
WEB = f"http://localhost:{WEB_PORT}"
os.environ["WEB_TEST_URL"] = WEB
API_PORT = int(os.getenv("LOCAL_API_PORT", "8000"))
API = f"http://localhost:{API_PORT}/api/v1"
os.chdir(ROOT)
OUT.mkdir(parents=True, exist_ok=True)
checks = []
elapsed = {}


@contextlib.contextmanager
def server(command, url, env, cwd=ROOT):
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        for _ in range(80):
            if process.poll() is not None:
                raise RuntimeError("Local test server failed to start")
            try:
                with urllib.request.urlopen(
                    url.replace("localhost", "127.0.0.1"), timeout=2
                ) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Local test service unavailable")
        yield process
    finally:
        process.terminate()
        process.wait(timeout=15)
        # Windows terminate() bypasses lifespan shutdown. The spawned worker sees
        # the lost parent on its next 0.5 s poll, then releases the SQLite handle.
        if os.name == "nt" and CNN_EVIDENCE and url.endswith("/ready"):
            time.sleep(1.5)


def main():
    for port in [WEB_PORT] if "--web" in sys.argv else [WEB_PORT, API_PORT]:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    dashboard = "--dashboard" in sys.argv
    if CNN_EVIDENCE and not dashboard:
        raise ValueError("Use --cnn with --dashboard")
    with server(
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
    ):
        if "--real" not in sys.argv and not dashboard:
            browsers = ["chromium", "firefox", "webkit"] if "--matrix" in sys.argv else ["chromium"]
            for browser in browsers:
                subprocess.run([sys.executable, "web/tests/browser_smoke.py", browser], check=True)
        if "--web" in sys.argv:
            return
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
            extension = ROOT / "extension"
            start = time.perf_counter()
            context = p.chromium.launch_persistent_context(
                str(Path(tmp) / "profile"),
                channel="chromium",
                headless=True,
                timeout=18000,
                ignore_default_args=["--disable-extensions"] if not dashboard else [],
                args=[] if dashboard else ["--enable-unsafe-extension-debugging"],
            )
            try:
                context.set_default_timeout(8000)
                if not dashboard:
                    # CDP over Playwright's private pipe, disposable profile only.
                    cdp = context.browser.new_browser_cdp_session()
                    cdp.send("Extensions.loadUnpacked", {"path": str(extension)})
                worker = (
                    None
                    if dashboard
                    else context.service_workers[0]
                    if context.service_workers
                    else context.wait_for_event("serviceworker")
                )
                elapsed["browser_startup_ms" if dashboard else "browser_plus_worker_ms"] = round(
                    (time.perf_counter() - start) * 1000, 1
                )
                eid = worker.url.split("/")[2] if worker else "a" * 32
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k
                    not in {
                        "CRAWLER_URL",
                        "ML_ARTIFACT_PATH",
                        "GROQ_API_KEY",
                        "REDIS_URL",
                        "AI_PROVIDER",
                    }
                }
                env.update(
                    DATABASE_URL="sqlite:///" + str(Path(tmp) / "test.db"),
                    EXTENSION_IDS=eid,
                    APP_ENV="development",
                    LOCAL_WORKER="auto" if CNN_EVIDENCE else "false",
                    ALLOW_REGISTRATION="true",
                    WEB_ORIGINS=WEB,
                )
                if TRUST_CHECK:
                    stamp=datetime.now(UTC)
                    snapshot=Path(tmp)/"fixture.json"
                    snapshot.write_text(json.dumps([{"source":"fixture","license":"internal-test","quality":"reviewed",
                    "authorized":True,"state":"available","hosts":["fixture.example"],
                    "observed_at":stamp.isoformat(),"expires_at":(stamp+timedelta(minutes=10)).isoformat()}]))
                    env.update(MPHISH_INTEL_FILE=str(snapshot),MPHISH_INTEL_SHA256=hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                    ML_CNN_ARTIFACT_PATH="",ENABLE_RDAP="false")
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "alembic",
                        "-c",
                        "backend/alembic.ini",
                        "upgrade",
                        "head",
                    ],
                    env=env,
                    check=True,
                )
                with server(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "backend.app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(API_PORT),
                        "--no-access-log",
                    ],
                    API + ("/ready" if CNN_EVIDENCE else "/health"),
                    env,
                ) as api_server:
                    run(context, worker, eid, env, api_server)
            finally:
                context.close()


def run(context, worker, eid, env, api_server):
    account = {"email": "local@example.test", "password": "fixture-password-only"}
    response = context.request.post(API + "/auth/register", data=account, headers={"Origin": WEB})
    start = time.perf_counter()
    quick = context.request.post(
        API + "/quick-check", data={"url": "https://example.com/"}, headers={"Origin": WEB}
    )
    elapsed["one_authenticated_quick_http_ms"] = round((time.perf_counter() - start) * 1000, 1)
    assert quick.ok and quick.json()["data"]["tier"] == "UNKNOWN"
    assert response.ok, response.status
    checks.append("local account creation on migrated SQLite")
    page = context.new_page()
    photos = OUT / "screens" if CNN_EVIDENCE else ROOT / "artifacts/aegis/screens"
    photos.mkdir(parents=True, exist_ok=True)

    def capture(name, full=False):
        if not worker:
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(photos / (name + ".png")), full_page=full)

    if not worker:
        assert context.request.post(API + "/auth/logout", headers={"Origin": WEB}).ok
        page.goto(WEB + "/signin")
        capture("sign-in")
        page.get_by_label("Email", exact=True).fill(account["email"])
        page.get_by_label("Password", exact=True).fill(account["password"])
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.wait_for_url(WEB + "/")
        checks.append("real sign-in")

    tick = time.perf_counter()
    page.goto(WEB)
    expect(page.get_by_text("Recent investigations", exact=True)).to_be_visible()
    elapsed["dashboard_to_history_heading_ms"] = round((time.perf_counter() - tick) * 1000, 1)
    capture("dashboard", True)
    page.get_by_label("Website URL").fill("https://example.com/private?token=ignored")
    page.get_by_role("button", name="Check a website").click()
    expect(page.get_by_role("button", name="Start investigation")).to_be_visible()
    if TRUST_CHECK:
        page.get_by_role("button",name="Quick Trust Score check").click()
        expect(page.locator(".trust-panel")).to_contain_text("Insufficient Evidence")
        checks.append("authenticated unscored quick check")
    capture("checker", True)
    tick = time.perf_counter()
    page.get_by_role("button", name="Start investigation").click()
    if CNN_EVIDENCE:
        assert context.request.get(API + "/ready").json()["data"]["worker"] == "local"
        checks.append("API started a separate local investigation worker without Redis")
    else:
        expect(page.get_by_role("heading", name="Waiting for a worker")).to_be_visible()
        capture("queued")
        job = page.url.split("/")[-1]
        subprocess.run(
            [
                sys.executable,
                "-c",
                "from backend.app.jobs import run_job;import sys;run_job(sys.argv[1])",
                job,
            ],
            env=env,
            check=True,
        )
    expect(
        page.get_by_role("heading", name="Insufficient evidence to assess this page fully.")
    ).to_be_visible()
    elapsed["investigation_to_report_ms"] = round((time.perf_counter() - tick) * 1000, 1)
    assert "ignored" not in page.locator("main").inner_text()
    checks.append("dashboard, API and worker completed a report with missing observations")
    if CNN_EVIDENCE:
        expect(
            page.get_by_role(
                "heading", name="Research-only CNN output · excluded from this assessment"
            )
        ).to_be_visible()
        checks.append("research-only CNN output is visible without changing the report decision")
    if not worker:
        capture("report", True)
        page.get_by_role("button", name="View technical details").click()
        expect(page.get_by_text("Context relationships", exact=True)).to_be_visible()
        checks.append("technical details with graph")
        page.locator(".atlas").scroll_into_view_if_needed()
        page.get_by_role("button", name="Zoom in").focus()
        page.keyboard.press("Enter")
        page.get_by_role("button", name="Reset graph").click()
        page.locator("button.vertex").filter(
            has_text="Page or form observations incomplete"
        ).click()
        expect(page.locator(".provenance")).to_contain_text("Page or form observations incomplete")
        page.get_by_role("button", name="Reset graph").click()
        capture("atlas")
        page.get_by_role("heading", name="Checks and sources").scroll_into_view_if_needed()
        if os.getenv("ML_CNN_ALLOW_UNGATED") == "true":
            expect(page.get_by_text("Research only · excluded from decisions")).to_be_visible()
            expect(page.get_by_text("Hostname CNN · research", exact=False)).to_be_visible()
            page.get_by_text("Hostname CNN · research", exact=False).click()
            expect(page.locator(".runs .notice")).to_contain_text("calibrated output")
            page.locator(".runs").screenshot(path=str(photos / "research-inference.png"))
            checks.append(
                "actual experimental CNN details remain excluded from decisions"
            )
        capture("advanced", True)
        page.get_by_text("Save an assessment receipt").click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Download receipt").click()
        record = json.loads(download.value.path().read_text())
        assert record["body"]["origin"] == "https://example.com" and "ignored" not in str(record)
        checks.append("opt-in minimized receipt download")
        if CNN_EVIDENCE:
            page.goto(WEB + "/investigations")
            expect(page.locator(".recent-row").first).to_contain_text("COMPLETED")
            checks.append("completed investigation visible in saved history")
            page.goto(WEB + "/demo")
            page.get_by_role("button", name="View example").first.click()
            page.get_by_role("button", name="View technical details").click()
            page.get_by_text("Hostname and page CNN · research", exact=False).click()
            expect(page.locator(".runs .notice")).to_contain_text("ten counts")
            expect(page.locator(".runs .notice")).not_to_contain_text("100.0%")
            expect(page.locator(".runs .notice")).to_contain_text("excluded from decisions")
            page.locator(".runs").screenshot(path=str(photos / "page-inference.png"))
            checks.append("page-assisted CNN on an offline fixture, research only")
            page.goto(WEB + "/research")
            rows = json.loads(Path(env["ML_RESEARCH_RESULTS"]).read_text())["experiments"]
            for row in rows:
                rendered = page.get_by_role("row").filter(has_text=row["name"])
                for metric in ("accuracy", "recall"):
                    expect(rendered).to_contain_text(f"{row[metric]:.2%}")
            expect(page.get_by_text("Evaluation limitations")).to_be_visible()
            capture("evaluation", True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert page.locator('td[data-label="Accuracy"]').first.bounding_box()["height"] < 60
            capture("evaluation-mobile", True)
            page.set_viewport_size({"width": 1280, "height": 720})
            checks.append(
                "offline CNN comparison including accuracy and recall on desktop and mobile"
            )
        verifier = secrets.token_urlsafe(32)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        redirect = "https://" + eid + ".chromiumapp.org/connected"
        state = secrets.token_urlsafe(32)
        params = {"redirect_uri": redirect, "state": state, "extension_id": eid}
        request_params = params | {"code_challenge": challenge, "code_challenge_method": "S256"}
        context.route(
            redirect + "**",
            lambda route: route.fulfill(content_type="text/html", body="Controlled test callback"),
        )
        page.goto(WEB + "/connect#" + urlencode(request_params))
        page.get_by_role("button", name="Approve connection").click()
        page.wait_for_url(redirect + "#**")
        fragment = parse_qs(urlsplit(page.url).fragment)
        assert fragment["state"] == [state]
        reply = context.request.post(
            API + "/browser/exchange",
            headers={"Origin": "chrome-extension://" + eid},
            data=params | {"code": fragment["code"][0], "code_verifier": verifier},
        )
        assert reply.ok and reply.json()["data"]["audience"] == eid
        checks.append(
            "real web approval and API exchange with intercepted test callback, no extension"
        )
        page.goto(WEB + "/settings")
        expect(page.get_by_label("Explanation detail")).to_be_visible()
        capture("settings", True)
        page.get_by_role("button", name="Revoke browser access").click()
        expect(page.get_by_text("Browser access revoked.")).to_be_visible()
        assert not context.request.get(API + "/browser/connections").json()["data"]["authorized"]
        checks.append("dashboard revocation")
        delete_account(context, page)
        return
    options = context.new_page()
    options.goto(f"chrome-extension://{eid}/options.html")
    options.get_by_role("button", name="Use local protection").click()
    expect(options.get_by_role("status")).to_contain_text("ready")
    checks.append("local protection on first run")

    def approve(cancel=False):
        options.bring_to_front()
        with context.expect_page(timeout=8000) as opened:
            options.get_by_role("button", name="Connect account").click()
        auth = opened.value
        auth.wait_for_load_state()
        if not cancel and "--signed-out" in sys.argv:
            auth.get_by_label("Email", exact=True).fill(account["email"])
            auth.get_by_label("Password", exact=True).fill(account["password"])
            auth.get_by_role("button", name="Sign in", exact=True).click()
            review = auth.get_by_role("button", name="Review action", exact=True)
            approve_button = auth.get_by_role("button", name="Approve connection", exact=True)
            expect(review.or_(approve_button)).to_be_visible()
            if review.is_visible():
                with context.expect_page() as opened_review:
                    review.click()
                prompt = opened_review.value
                prompt.get_by_role("button", name="Continue once").click()
                prompt.close()
            expect(approve_button).to_be_visible()
            checks.append("sign-in within Chromium identity window")
        auth.get_by_role(
            "button", name="Cancel" if cancel else "Approve connection", exact=True
        ).click()
        options.bring_to_front()

    approve(True)
    expect(options.get_by_role("status")).to_contain_text("cancelled")
    checks.append("browser-mediated cancellation")
    if "--signed-out" in sys.argv:
        assert context.request.post(API + "/auth/logout", headers={"Origin": WEB}).ok
    approve()
    expect(options.get_by_role("heading", name="Connected", exact=True)).to_be_visible()
    assert not options.locator("#consent").is_checked()
    checks.append("actual Chromium identity callback, S256 exchange, separate sharing permission")
    options.screenshot(path=str(ROOT / "extension/test-results/connected.png"), full_page=True)
    options.locator("#consent").check()
    options.get_by_role("button", name="Save sharing preferences").click()
    expect(options.get_by_role("status")).to_contain_text("Cloud checks enabled")
    if "--signed-out" in sys.argv:
        # Exercise MV3 suspension without restarting the browser or reading credentials.
        worker.evaluate("()=>{globalThis.beforeRestart=true}")
        control = context.new_cdp_session(page)
        control.send("ServiceWorker.enable")
        control.send("ServiceWorker.stopAllWorkers")
        options.wait_for_timeout(650)
        options.evaluate("()=>chrome.runtime.sendMessage({type:'probe'})")
        worker = (
            context.service_workers[0]
            if context.service_workers
            else context.wait_for_event("serviceworker")
        )
        assert worker.evaluate("()=>globalThis.beforeRestart===undefined")
        checks.append("session survives actual worker shutdown and restart")
    worker.evaluate(
        "async()=>{const {auth}=await chrome.storage.session.get('auth');auth.expires=0;await chrome.storage.session.set({auth})}"
    )
    context.route(
        "https://fixture.example/**",
        lambda route: route.fulfill(content_type="text/html", body="<h1>Controlled test page</h1>"),
    )
    target = context.new_page()
    target.goto("https://fixture.example/private?token=never-upload")
    for _ in range(40):
        if worker.evaluate(
            "async()=>Object.entries(await chrome.storage.session.get()).some(([key,r])=>key.startsWith('report:')&&r.origin==='https://fixture.example/'&&r.value.quick?.status==='complete')"
        ):
            break
        target.wait_for_timeout(200)
    else:
        raise AssertionError("No renewed API check")
    checks.append("automatic renewal on next website check")
    if TRUST_CHECK:
        target.bring_to_front()
        with context.expect_page() as opened:
            worker.evaluate("()=>chrome.tabs.create({url:chrome.runtime.getURL('popup.html'),active:false})")
        popup=opened.value
        expect(popup.locator(".gauge strong")).to_have_text("22")
        popup.get_by_role("button",name="Request investigation").click()
        for _ in range(60):
            history=context.request.get(API+"/investigations").json()["data"]
            job=next((r for r in history if r["url"]=="https://fixture.example/"),None)
            if job:
                break
            popup.wait_for_timeout(150)
        assert job and job["trust"]["state"]=="pending"
        subprocess.run([sys.executable,"-c","from backend.app.jobs import run_job;import sys;run_job(sys.argv[1])",job["id"]],env=env,check=True)
        expect(popup.get_by_role("button",name="View full report")).to_be_visible(timeout=15000)
        detail=context.request.get(API+"/investigations/"+job["id"]).json()["data"]
        assert detail["trust"]["score"]==22 and "never-upload" not in str(detail)
        assert worker.evaluate("""async id=>{const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
        const k="report:"+tab.id;const r=(await chrome.storage.session.get(k))[k];
        return r.value.report?.trust?.assessment_id===id && (await chrome.action.getBadgeText({tabId:tab.id}))==="22"}""",job["id"])
        popup.screenshot(path=str(OUT/"popup.png"),full_page=True)
        with context.expect_page() as new_page:
            popup.get_by_role("button",name="View full report").click()
        report=new_page.value
        expect(report.locator(".trust-ring strong")).to_have_text("22")
        assert report.url.endswith("/"+job["id"])
        expect(report.locator(".trust-panel")).to_contain_text("Listed destination")
        report.locator(".trust-panel").screenshot(path=str(OUT/"trust.png"))
        report.set_viewport_size({"width":375,"height":800})
        assert report.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        report.goto(WEB+"/investigations")
        expect(report.locator(".recent-row").filter(has_text="fixture.example")).to_contain_text("22/100")
        report.close()
        popup.close()
        checks.append("one ID and score across MV3 badge, popup, queued worker, mobile report and dashboard history")
    if "--account-change" in sys.argv:
        assert context.request.post(API + "/auth/logout", headers={"Origin": WEB}).ok
        target.goto("https://fixture.example/signed-out")
        expect(options.get_by_role("button", name="Connect account")).to_be_visible(timeout=15000)
        options.wait_for_function("""async () => {
            const s = await chrome.storage.session.get();
            const p = await chrome.storage.local.get();
            return !s.auth && !p.cloudConsent && p.protectionMode==='local' &&
                !Object.entries(s).some(([k,v])=>k.startsWith('report:') && (v.value?.report || v.value?.quick));
        }""")
        checks.append(
            "web logout revokes the first connection and the next check clears cloud state"
        )
        replacement = {"email": "replacement@example.test", "password": secrets.token_urlsafe(28)}
        assert context.request.post(
            API + "/auth/register", data=replacement, headers={"Origin": WEB}
        ).ok
        approve()
        expect(options.get_by_role("heading", name="Connected", exact=True)).to_be_visible()
        expect(options.locator("#consent")).not_to_be_checked()
        expect(options.locator("#deep")).not_to_be_checked()
        assert context.request.get(API + "/investigations").json()["data"] == []
        checks.append("second account starts with separate history and sharing off")
        options.locator("#consent").check()
        options.get_by_role("button", name="Save sharing preferences").click()
        expect(options.get_by_role("status")).to_contain_text("Cloud checks enabled")
        api_server.terminate()
        api_server.wait(timeout=10)
        options.get_by_role("button", name="Disconnect account").click()
        expect(options.get_by_role("status")).to_contain_text("Disconnected locally", timeout=12000)
        assert options.evaluate(
            "async()=>!(await chrome.storage.session.get()).auth && !(await chrome.storage.local.get()).cloudConsent"
        )
        target.goto("https://fixture.example/offline")
        options.wait_for_function("""async()=>Object.entries(await chrome.storage.session.get())
            .some(([k,v])=>k.startsWith('report:') && v.origin==='https://fixture.example/' &&
                v.value.availability==='partial' && !v.value.quick && !v.value.report)""")
        checks.append("offline disconnect removes device access and leaves local checks available")
        with server(api_server.args, API + "/health", env):
            assert context.request.get(API + "/browser/connections").json()["data"]["authorized"]
            page.goto(WEB + "/settings")
            page.get_by_role("button", name="Revoke browser access").click()
            expect(page.get_by_text("Browser access revoked.")).to_be_visible()
            assert not context.request.get(API + "/browser/connections").json()["data"][
                "authorized"
            ]
            checks.append(
                "after API restart the remaining grant is explicitly revoked in web settings"
            )
            delete_account(context, page)
        return
    options.bring_to_front()
    options.get_by_role("button", name="Disconnect account").click()
    expect(options.get_by_role("status")).to_contain_text("Disconnected.")
    assert context.request.get(API + "/browser/connections").json()["data"]["authorized"] is False
    checks.append("extension disconnect revokes server grant")
    delete_account(context, page)


def delete_account(context, page):
    page.goto(WEB + "/settings")
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Delete my account").click()
    page.wait_for_url("**/signin")
    assert context.request.get(API + "/auth/session").status == 401
    checks.append("dashboard account deletion and session invalidation")


if __name__ == "__main__":
    complete = False
    try:
        main()
        complete = True
    finally:
        result = {
            "completed": complete,
            "checks": checks,
            "single_run": elapsed,
            "environment": "Local Chromium, SQLite, FastAPI and worker. No remote collection or Redis.",
        }
        if "--web" not in sys.argv:
            (
                OUT
                / (
                    "dashboard-integration.json"
                    if "--dashboard" in sys.argv
                    else "signed-out.json"
                    if "--signed-out" in sys.argv
                    else "account-change.json"
                    if "--account-change" in sys.argv
                    else "integration.json"
                )
            ).write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
