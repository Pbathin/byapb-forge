"""Reproducible offline release smoke using only this repository's public source.

Run on Python 3.11+ (Windows, macOS or Linux). No network except loopback,
no packages/models, no external repositories, no permanent database.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from urllib import request, error

from forge import VERSION
from studio_server import make_server

ROOT = Path(__file__).resolve().parent
PUBLIC_FILES = ("forge_rag.py", "forge_vectors.py", "forge_hybrid.py", "evaluate_hybrid.py")
QUESTIONS = (
    ("feature_vector signed feature hashing trigrams", "forge_vectors.py"),
    ("NoRedirect redirect_request redirect refused", "forge_rag.py"),
    ("reciprocal rank fusion vector search", "forge_vectors.py"),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    config = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    require(config["version"] == VERSION, "Package and CLI version disagree")
    require(("'v" + VERSION + "'") in (ROOT / "studio-app.mjs").read_text(encoding="utf-8"),
            "UI and CLI version disagree")
    # Invocation from a path that differs from the repository root.
    with tempfile.TemporaryDirectory(prefix="forge release ") as tmp:
        result = subprocess.run(
            [sys.executable, str(ROOT / "forge.py"), "doctor", "--json"],
            cwd=tmp, capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
        require(json.loads(result.stdout)["ready"], "CLI doctor failed")
        database = Path(tmp) / "private smoke workspace.sqlite"
        files = [{"path": name, "text": (ROOT / name).read_text(encoding="utf-8")} for name in PUBLIC_FILES]

        def launch():
            server = make_server(0, database)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            return server, thread

        def stop(server, thread):
            server.shutdown(); server.server_close(); thread.join(timeout=5)

        def call(server, path, payload=None, *, origin=True):
            base = "http://127.0.0.1:" + str(server.server_address[1])
            headers = {"Content-Type": "application/json"}
            if origin:
                headers["Origin"] = base
            data = None if payload is None else json.dumps(payload).encode("utf-8")
            req = request.Request(base + path, data=data, headers=headers)
            with request.build_opener(request.ProxyHandler({})).open(req, timeout=20) as response:
                require(response.headers["Cache-Control"] == "no-store", "Missing no-store")
                return json.load(response)

        server, thread = launch()
        findings = []
        try:
            require(server.server_address[0] == "127.0.0.1", "Non-loopback server")
            require(not call(server, "/api/models")["enabled"], "Unexpected model access")
            require(call(server, "/api/atlas")["projects"] == [], "Workspace not empty")
            checked = call(server, "/api/nexus/import", {"collection": "forge-base", "files": files})
            require(checked["created"] == 4, "Base import was incomplete")
            candidate = [{**item, "text": item["text"] + ("\n# Synthetic release smoke annotation.\n" if item["path"] == "forge_hybrid.py" else "")}
                         for item in files]
            call(server, "/api/nexus/import", {"collection": "forge-candidate", "files": candidate})
            call(server, "/api/nexus/import", {"collection": "unlinked", "files": [{"path": "sentinel.md", "text": "Synthetic lavender submarine marker"}]})
            project = call(server, "/api/atlas/save", {"name": "Forge public review", "collections": ["forge-base", "forge-candidate"]})
            scope = {"id": project["id"], "revision": project["revision"]}
            graph = call(server, "/api/atlas/graph", {**scope, "collection": "forge-base"})
            require(len(graph["nodes"]) == 4, "Graph source inventory mismatch")
            require(any(e["from"] == "forge_vectors.py" and e["to"] == "forge_rag.py" for e in graph["edges"]), "Known dependency missing")
            for question, expected in QUESTIONS:
                answer = call(server, "/api/atlas/retrieve", {**scope, "query": question})
                require(answer["embedding"] == "hashed features", "Unexpected embedder")
                rank = next((i for i, item in enumerate(answer["selected"], 1) if expected in item["title"]), None)
                require(rank is not None and rank <= 3, "Expected source missing from top three for " + question)
                require(all(x["title"].startswith(("forge-base / ", "forge-candidate / ")) for x in answer["selected"]), "Source outside project")
                findings.append({"question": question, "expected_path": expected, "top_source": answer["selected"][0]["title"], "expected_rank": rank})
            comparison = call(server, "/api/atlas/compare", {**scope, "baseline": "forge-base", "candidate": "forge-candidate"})
            require(comparison["counts"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 3}, "Snapshot comparison mismatch")
            for invalid in [
                ("/api/atlas/source", {**scope, "collection": "unlinked", "path": "sentinel.md"}, True, 400),
                ("/api/atlas/save", {"name": "Cross origin", "collections": []}, False, 403),
            ]:
                path, body, origin, status = invalid
                try:
                    call(server, path, body, origin=origin)
                    raise RuntimeError("Invalid request accepted")
                except error.HTTPError as exc:
                    require(exc.code == status, "Unexpected HTTP rejection")
            require(call(server, "/api/atlas/source", {**scope, "collection": "forge-base", "path": "forge_hybrid.py"})["text"] == next(item["text"] for item in files if item["path"] == "forge_hybrid.py"), "Read-only comparison mutated source")
        finally:
            stop(server, thread)

        server, thread = launch()
        try:
            saved = call(server, "/api/atlas")["projects"]
            require(len(saved) == 1 and saved[0]["id"] == project["id"], "Missing project after restart")
            result = call(server, "/api/atlas/retrieve", {**scope, "query": QUESTIONS[0][0]})
            require(result["selected"] and QUESTIONS[0][1] in result["selected"][0]["title"], "Restart retrieval regression")
        finally:
            stop(server, thread)

        print(json.dumps({
            "version": VERSION, "status": "passed", "source_files": len(files),
            "known_import_edges": len(graph["edges"]), "retrieval_cases": findings,
            "comparison": comparison["counts"], "project_restart": "passed",
            "outside_project_rejection": "passed", "cross_origin_rejection": "passed",
            "source_integrity": "passed", "loopback_only": True, "model": "offline hashed features",
        }, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
