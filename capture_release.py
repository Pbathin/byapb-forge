"""Capture actual Forge screenshots with a separately installed Playwright Chromium.

Uses only Forge's public files and a disposable database. No remote pages, models,
user data, deployment, or automatic downloads. Python 3.11+.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import tempfile
from threading import Thread

from release_smoke import PUBLIC_FILES, ROOT
from studio_core import Studio
from studio_server import make_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("screenshots"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright, expect
    except ImportError:
        parser.error("Install optional Playwright and Chromium first; see RELEASE.md.")
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forge-capture-") as tmp:
        db_path = Path(tmp) / "capture.sqlite"
        studio = Studio(db_path)
        files = [{"path": name, "text": (ROOT / name).read_text(encoding="utf-8")} for name in PUBLIC_FILES]
        studio.nexus_import({"collection": "forge-public", "files": files})
        studio.nexus_import({"collection": "forge-candidate", "files": [
            {**f, "text": f["text"] + ("\n# Synthetic comparison marker.\n" if f["path"] == "forge_hybrid.py" else "")} for f in files]})
        studio.atlas.save({"name": "Forge source intelligence", "description": "Public code · two indexed snapshots", "collections": ["forge-public", "forge-candidate"]})
        server = make_server(0, db_path)
        worker = Thread(target=server.serve_forever, daemon=True); worker.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM_PATH") or None)
                try:
                    for label, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
                        page = browser.new_page(viewport={"width": width, "height": height},
                                                is_mobile=label == "mobile", has_touch=label == "mobile")
                        failures = []
                        page.on("pageerror", lambda exc: failures.append(str(exc)))
                        page.goto(base + "/#atlas")
                        expect(page.get_by_role("heading", name="Atlas Workspace")).to_be_visible()
                        page.get_by_role("button", name="Open project Forge source intelligence").click()
                        assert page.locator(".cortex-scope").evaluate_all("""rows => rows.length>0 && rows.every(row => {
                            const c=row.querySelector("input").getBoundingClientRect(), s=row.querySelector("span").getBoundingClientRect();
                            return c.width>=17 && c.width<=19 && s.width>=80 && c.right<s.left && row.getBoundingClientRect().height<100;
                        })"""), "Collection control/label layout"
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=str(args.output / f"atlas-{label}.png"), animations="disabled")
                        page.get_by_label("Project graph collection").select_option("forge-public")
                        page.get_by_role("button", name="Explore project architecture").click()
                        expect(page.get_by_text("Project architecture loaded.")).to_be_visible()
                        page.get_by_role("button", name="Inspect forge_vectors.py", exact=True).click()
                        page.get_by_role("button", name="Inspect indexed source").click()
                        expect(page.get_by_role("heading", name="Indexed source")).to_be_visible()
                        page.locator(".atlas-graph-wrap").evaluate("(e) => {window.scrollTo({top:e.getBoundingClientRect().top+scrollY-85,behavior:'instant'})}")
                        page.screenshot(path=str(args.output / f"architecture-{label}.png"), animations="disabled")
                        page.get_by_label("Project question").fill("feature_vector signed feature hashing trigrams")
                        page.get_by_role("button", name="Search project evidence").click()
                        expect(page.get_by_text("Project retrieval completed locally.")).to_be_visible()
                        expect(page.get_by_role("heading", name="Grounded answer")).to_be_visible()
                        page.get_by_role("heading", name="Grounded answer").evaluate("(e) => {window.scrollTo({top:e.getBoundingClientRect().top+scrollY-85,behavior:'instant'})}")
                        page.screenshot(path=str(args.output / f"evidence-{label}.png"), animations="disabled")
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
                        assert not failures, failures
                        page.close()
                        print(f"Actual {label} screenshots captured ({width}x{height})")
                finally:
                    browser.close()
        finally:
            server.shutdown(); server.server_close(); worker.join()


if __name__ == "__main__":
    main()
