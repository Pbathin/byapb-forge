"""Browser-only verification; provider results are explicitly intercepted test fixtures."""
import argparse
import functools
import http.server
import pathlib
import threading
from playwright.sync_api import sync_playwright, expect

ROOT = pathlib.Path(__file__).resolve().parent
class Server(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_): pass
    def end_headers(self):
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'")
        super().end_headers()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--engines", nargs="+", default=["chromium"])
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server, directory=str(ROOT/"dist")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    passed = 0
    try:
        with sync_playwright() as p:
            for engine in args.engines:
                kwargs = {}
                browser = getattr(p, engine).launch(**kwargs)
                try:
                    for width,height in [(320,568),(390,844),(768,1024),(1440,900)]:
                        page = browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
                        errors=[]; external=[]
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.on("request",lambda r: external.append(r.url) if not r.url.startswith(url) else None)
                        state={"enabled":False,"fail":False,"calls":0}
                        page.route("**/api/status",lambda r:r.fulfill(json={"enabled":state["enabled"]}))
                        def ask(r):
                            state["calls"]+=1
                            assert r.request.post_data_json == {"scenarioId":"tenant"}
                            if state["fail"]: r.fulfill(status=429,json={"message":"Daily demo allowance reached."})
                            else: r.fulfill(json={"mode":"live","model":"TEST FIXTURE — not provider inference","answer":"Test fixture [S3]."})
                        page.route("**/api/ask",ask)
                        page.goto(url,wait_until="networkidle")
                        expect(page.locator("#availability")).to_have_text("Offline evidence")
                        expect(page.locator("#infer")).to_be_disabled()
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"overflow at {width}"
                        expect(page.locator("#answer")).to_contain_text("session")
                        assert len(page.locator("#evidence details").all())==4
                        page.get_by_role("button",name="Duplicate events").click()
                        expect(page.locator("#question")).to_contain_text("same event")
                        expect(page.locator("#evidence details")).to_have_count(1)
                        page.get_by_role("button",name="Tenant isolation").click()
                        page.get_by_role("button",name="Authorization policy.ts").click()
                        expect(page.locator("#graph-detail")).to_contain_text("tenant equality")
                        page.locator("#search").fill("audit")
                        expect(page.locator("#source-list details")).to_have_count(1)
                        page.locator("#search").fill("zzzz")
                        expect(page.locator("#source-list")).to_contain_text("No matching sources")
                        page.locator("#search").fill("")
                        expect(page.locator("#source-list details")).to_have_count(6)
                        # Actual running offline UI screenshots, never simulated live output.
                        if args.screenshots and engine=="chromium" and width in [390,1440]:
                            (ROOT/"screenshots").mkdir(exist_ok=True)
                            page.evaluate("window.scrollTo(0,0)")
                            page.screenshot(path=str(ROOT/"screenshots"/f"open-access-{width}.png"),animations="disabled")
                            page.locator("#investigation-title").scroll_into_view_if_needed()
                            page.screenshot(path=str(ROOT/"screenshots"/f"investigation-{width}.png"),animations="disabled")
                        state["enabled"]=True
                        page.reload(wait_until="networkidle")
                        expect(page.locator("#availability")).to_have_text("Live AI available")
                        page.locator("#infer").click()
                        expect(page.locator("#mode-label")).to_have_text("LIVE MODEL OUTPUT")
                        expect(page.locator("#answer")).to_have_text("Test fixture [S3].")
                        expect(page.locator("#status")).to_contain_text("TEST FIXTURE")
                        state["fail"]=True
                        page.locator("#infer").click()
                        expect(page.locator("#mode-label")).to_have_text("OFFLINE EVIDENCE")
                        expect(page.locator("#status")).to_contain_text("Daily demo allowance reached.")
                        expect(page.locator("#answer")).not_to_contain_text("Test fixture")
                        assert state["calls"]==2
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        assert not errors, errors
                        assert not external, external
                        page.close()
                        passed+=1
                        print(f"PASS {engine} {width}x{height} — navigation, evidence, source search, fixture success and quota fallback, overflow, no external requests")
                finally: browser.close()
    finally: server.shutdown();server.server_close()
    print(f"{passed} responsive browser scenarios passed (provider fixtures, not live inference).")
if __name__ == "__main__": main()
