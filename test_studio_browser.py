"""Optional browser integration tests. Run with an installed Python Playwright and Chromium."""
import os
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from studio_server import make_server

def run():
    with tempfile.TemporaryDirectory() as t, sync_playwright() as p:
        server=make_server(0,Path(t)/"studio.sqlite")
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,headless=True,args=["--no-sandbox"])
        base=f"http://127.0.0.1:{server.server_address[1]}"
        errors=[]
        page=browser.new_page(viewport={"width":1440,"height":900})
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.goto(base)
        expect(page.get_by_role("heading",name="RAG Playground")).to_be_visible()
        page.get_by_role("button",name="Run retrieval").click()
        expect(page.get_by_text("Retrieval completed locally.")).to_be_visible()
        expect(page.get_by_role("heading",name="Grounded answer")).to_be_visible()
        if os.getenv("STUDIO_SCREENSHOTS"): page.screenshot(path=str(Path(os.environ["STUDIO_SCREENSHOTS"])/"forge-desktop.png"),full_page=False)
        page.get_by_role("link",name="Documents").click()
        page.get_by_label("Document title").fill("Browser test <script>")
        page.get_by_label("Text",exact=True).fill("Cobalt penguin deployment requires local consistency.")
        page.get_by_role("button",name="Add to local corpus").click()
        expect(page.get_by_text("Document indexed on subsequent retrievals.")).to_be_visible()
        assert page.locator("script:not([src])").count()==0
        page.get_by_role("link",name="Retrieval").click()
        page.get_by_label("Question").fill("Cobalt penguin deployment")
        page.get_by_label("Corpus").select_option("local")
        page.get_by_role("button",name="Run retrieval").click()
        expect(page.get_by_text("Retrieval completed locally.")).to_be_visible()
        expect(page.get_by_text("Browser test <script>").first).to_be_visible()
        page.get_by_role("link",name="Documents").click()
        page.get_by_role("button",name="Remove Browser test <script>").click()
        expect(page.get_by_text("Local document removed.")).to_be_visible()
        page.get_by_role("link",name="Evaluation").click()
        page.get_by_role("button",name="Run evaluation").click()
        expect(page.get_by_text("Evaluation completed.")).to_be_visible()
        expect(page.get_by_text("91.7%")).to_be_visible()
        page.get_by_label("Filter cases").select_option("miss")
        assert page.locator("tbody tr").count()==3
        page.get_by_role("link",name="Workflows").click()
        page.get_by_label("Workflow").select_option("audit")
        page.get_by_role("button",name="Execute workflow").click()
        expect(page.get_by_text("Workflow completed locally.")).to_be_visible()
        expect(page.get_by_text("Tool policy",exact=True)).to_be_visible()
        page.get_by_role("link",name="Security").click()
        expect(page.get_by_text("tenant-mismatch",exact=True)).to_be_visible()
        page.get_by_label("Resource tenant").select_option("tenant-a")
        page.get_by_role("button",name="Evaluate access").click()
        expect(page.get_by_text("permitted",exact=True)).to_be_visible()
        page.get_by_role("button",name="Redact metadata").click()
        expect(page.get_by_text("[REDACTED]",exact=False)).to_be_visible()
        page.get_by_role("button",name="Evaluate tool policy").click()
        expect(page.get_by_text("BLOCKED",exact=True)).to_be_visible()
        page.get_by_role("link",name="Neural",exact=True).click()
        expect(page.get_by_role("heading",name="Neural Lab")).to_be_visible()
        page.get_by_role("button",name="Generate response").click()
        expect(page.get_by_text("Response completed locally.")).to_be_visible()
        expect(page.get_by_role("heading",name="Grounded answer")).to_be_visible()
        page.get_by_role("button",name="Clear conversation").click()
        expect(page.get_by_text("Conversation cleared.")).to_be_visible()
        print("Desktop: all six modules and document lifecycle passed")
        for width,height in [(320,568),(375,667),(390,844),(430,932),(768,1024),(1024,768)]:
            mobile=browser.new_page(viewport={"width":width,"height":height},is_mobile=width<690,has_touch=width<690)
            mobile.on("pageerror",lambda exc:errors.append(str(exc)))
            for route,heading in [("retrieval","RAG Playground"),("neural","Neural Lab"),("documents","Document Library"),("evaluation","Evaluation Lab"),("agents","Agent Lab"),("security","Security Lab")]:
                mobile.goto(base+"#"+route)
                expect(mobile.get_by_role("heading",name=heading,exact=True)).to_be_visible()
                assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth"),(width,route)
                assert mobile.locator(".nav-link").count()==6
            if width==390:
                mobile.goto(base+"#retrieval")
                mobile.get_by_role("button",name="Run retrieval").click()
                expect(mobile.get_by_text("Retrieval completed locally.")).to_be_visible()
                if os.getenv("STUDIO_SCREENSHOTS"): mobile.screenshot(path=str(Path(os.environ["STUDIO_SCREENSHOTS"])/"forge-mobile.png"),full_page=False)
            mobile.close()
            print(f"Responsive: {width}×{height}, all 6 modules fit")
        assert not errors,errors
        browser.close();server.shutdown();server.server_close();worker.join()
if __name__=="__main__": run()
