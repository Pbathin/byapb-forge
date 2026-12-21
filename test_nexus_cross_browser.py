"""Optional Firefox and WebKit browser-engine smoke tests (not physical iOS Safari)."""
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect,TimeoutError as PlaywrightTimeoutError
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
                page.get_by_role("link",name="Cortex",exact=True).click()
                expect(page.get_by_role("heading",name="Cortex Workspace")).to_be_visible()
                page.get_by_role("button",name="Inspect app/policy.py",exact=True).click()
                page.get_by_role("button",name="Load for change analysis").click()
                expect(page.get_by_label("Proposed source")).not_to_have_value("")
                page.get_by_label("Proposed source").fill("def check_access(actor, record): return False")
                page.get_by_role("button",name="Analyze proposed change").click()
                expect(page.get_by_text("Impact analysis complete. No source changed.")).to_be_visible()
                page.get_by_label("Cortex question").fill("tenant access")
                page.get_by_role("button",name="Ask selected collections").click()
                expect(page.get_by_text("Scoped response completed locally.")).to_be_visible()
                page.get_by_role("link",name="Atlas",exact=True).click()
                expect(page.get_by_role("heading",name="Atlas Workspace")).to_be_visible()
                page.get_by_label("Atlas project name").fill("Atlas "+engine)
                page.get_by_label("Link sample-codebase",exact=True).check()
                page.get_by_role("button",name="Save project").click()
                expect(page.get_by_text("Project saved locally.")).to_be_visible()
                page.get_by_role("button",name="Explore project architecture").click()
                expect(page.get_by_text("Project architecture loaded.")).to_be_visible()
                first=page.get_by_role("button",name="Inspect README.md",exact=True)
                first.focus();page.keyboard.press("ArrowRight")
                expect(page.get_by_role("button",name="Inspect app/policy.py",exact=True)).to_have_attribute("aria-pressed","true")
                page.get_by_label("Filter architecture").fill("policy")
                page.get_by_role("button",name="Inspect app/policy.py",exact=True).click()
                page.get_by_role("button",name="Inspect indexed source").click()
                expect(page.get_by_role("heading",name="Indexed source")).to_be_visible()
                page.get_by_label("Project question").fill("tenant access")
                page.get_by_role("button",name="Search project evidence").click()
                expect(page.get_by_text("Project retrieval completed locally.")).to_be_visible()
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
                    for route,heading in [("retrieval","RAG Playground"),("neural","Neural Lab"),("documents","Document Library"),("nexus","Nexus Workspace"),("cortex","Cortex Workspace"),("atlas","Atlas Workspace"),("evaluation","Evaluation Lab"),("agents","Agent Lab"),("security","Security Lab")]:
                        page.goto(base+"#"+route)
                        expect(page.get_by_role("heading",name=heading,exact=True)).to_be_visible()
                        # Wait for the hashchange and WebKit's viewport resize layout to settle.
                        # Fail if any visible, non-scrolling content is physically clipped;
                        # do not accept a merely hidden page scrollbar as a layout pass.
                        settled=True
                        try:
                            page.wait_for_function("""() => {
                            const w=innerWidth;
                            return document.documentElement.scrollWidth<=w &&
                                [...document.querySelectorAll('main,.topbar,.rail,.shell,main *, .topbar *, .rail *')].every(e=>{
                                    if(e.closest('.table-wrap,.source-list,.hero-art')) return true;
                                    const r=e.getBoundingClientRect();
                                    return !r.width || (r.left>=-1 && r.right<=w+1);
                                });
                            }""",timeout=4000)
                        except PlaywrightTimeoutError:
                            settled=False
                        layout=page.evaluate("""() => ({width:innerWidth, scroll:document.documentElement.scrollWidth,
                            body:document.body.scrollWidth, scrollX, viewport:visualViewport?.width,
                            overflowing:[...document.querySelectorAll('*')].filter(e=>{
                              const r=e.getBoundingClientRect(); return r.width && (r.right+scrollX>innerWidth+1 || r.left+scrollX< -1) && !e.closest('.table-wrap,.source-list,.hero-art');
                            }).slice(0,15).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right])})""")
                        assert settled and layout["scroll"] <= layout["width"],(engine,w,route,layout)
                    # Verify a fresh narrow viewport independently of resize history.
                    fresh=browser.new_page(viewport={"width":w,"height":h})
                    fresh.goto(base+"#retrieval")
                    expect(fresh.get_by_role("heading",name="RAG Playground")).to_be_visible()
                    assert fresh.evaluate("document.documentElement.scrollWidth <= innerWidth"),(engine,w,"fresh retrieval")
                    fresh.close()
                assert not failures,failures
                browser.close()
                print(f"{engine}: source import/retrieval, keyboard workflow, conversation and 30 responsive page checks passed",flush=True)
        finally:
            server.shutdown();server.server_close();worker.join()
if __name__=="__main__":main()
