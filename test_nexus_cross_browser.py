"""Optional Firefox and WebKit browser-engine smoke tests (not physical iOS Safari)."""
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from studio_server import make_server

def main():
    with tempfile.TemporaryDirectory() as t, sync_playwright() as playwright:
        server=make_server(0,Path(t)/"cross.sqlite")
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        base=f"http://127.0.0.1:{server.server_address[1]}"
        try:
            for engine in ("firefox","webkit"):
                browser=getattr(playwright,engine).launch(headless=True)
                failures=[]
                page=browser.new_page(viewport={"width":1440,"height":900})
                page.on("pageerror",lambda exc:failures.append(str(exc)))
                page.goto(base+"#nexus")
                expect(page.get_by_role("heading",name="Nexus Workspace")).to_be_visible()
                page.get_by_role("button",name="Stage sample codebase").click()
                page.get_by_role("button",name="Import staged files").click()
                expect(page.get_by_text("3 source files imported locally.")).to_be_visible()
                page.get_by_role("button",name="Search collection").click()
                expect(page.get_by_text("Collection retrieval completed locally.")).to_be_visible()
                page.get_by_role("link",name="Workflows").click()
                page.get_by_role("button",name="Execute workflow").click()
                expect(page.get_by_text("Workflow completed locally.")).to_be_visible()
                first=page.get_by_role("button",name="Inspect step 1: Plan");first.focus();page.keyboard.press("ArrowRight")
                expect(page.get_by_role("button",name="Inspect step 2: Retrieve")).to_have_attribute("aria-pressed","true")
                page.get_by_role("link",name="Neural",exact=True).click()
                page.get_by_role("button",name="Generate response").click()
                expect(page.get_by_text("Response completed locally.")).to_be_visible()
                for w,h in [(320,568),(390,844),(768,1024)]:
                    page.set_viewport_size({"width":w,"height":h})
                    for route,heading in [("retrieval","RAG Playground"),("neural","Neural Lab"),("documents","Document Library"),("nexus","Nexus Workspace"),("evaluation","Evaluation Lab"),("agents","Agent Lab"),("security","Security Lab")]:
                        page.goto(base+"#"+route)
                        expect(page.get_by_role("heading",name=heading,exact=True)).to_be_visible()
                        layout=page.evaluate("""() => ({width:innerWidth, scroll:document.documentElement.scrollWidth,
                           overflowing:[...document.querySelectorAll('main *, .rail *, .topbar *')].filter(e=>{
                              const r=e.getBoundingClientRect(); return r.width && r.right>innerWidth+1 && !e.closest('.table-wrap');
                           }).slice(0,15).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right])})""")
                        assert layout["scroll"] <= layout["width"],(engine,w,route,layout)
                assert not failures,failures
                browser.close()
                print(f"{engine}: source import/retrieval, keyboard workflow, conversation and 21 responsive page checks passed",flush=True)
        finally:
            server.shutdown();server.server_close();worker.join()
if __name__=="__main__":main()
