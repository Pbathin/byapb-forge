"""Zero-dependency Atlas launcher. Does not install software or contact cloud services."""
from __future__ import annotations
import argparse
import importlib.util
from pathlib import Path
import sys
import sqlite3
import webbrowser

ROOT=Path(__file__).resolve().parent

def doctor():
    expected=("studio_server.py","studio.html","studio.css","studio-app.mjs","atlas-ui.mjs","atlas_engine.py")
    missing=[name for name in expected if not (ROOT/name).is_file()]
    return {"python":sys.version.split()[0],"supported_python":sys.version_info>=(3,11),
            "sqlite":sqlite3.sqlite_version,"pdf_optional":importlib.util.find_spec("pypdf") is not None,
            "missing_files":missing,"ready":not missing and sys.version_info>=(3,11)}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command")
    sub.add_parser("doctor",help="Check local Python, SQLite and required files without network access.")
    start=sub.add_parser("start",help="Start Forge on loopback only.")
    start.add_argument("--port",type=int,default=8765)
    start.add_argument("--database",type=Path,default=ROOT/".forge-studio.sqlite")
    start.add_argument("--enable-ollama",action="store_true",help="Explicitly enable already installed local models.")
    start.add_argument("--open",action="store_true",help="Open Atlas in your default local browser.")
    args=parser.parse_args(argv)
    if args.command is None:
        parser.print_help();return 0
    status=doctor()
    if args.command=="doctor":
        print(f"Python {status['python']} | SQLite {status['sqlite']} | PDF optional: {'available' if status['pdf_optional'] else 'not installed'}")
        if status["missing_files"]:print("Missing files: "+", ".join(status["missing_files"]))
        print("Ready for offline Studio." if status["ready"] else "Requires Python 3.11+ and all source files.")
        return 0 if status["ready"] else 1
    if not status["ready"]:
        parser.error("Run doctor first; Python 3.11+ and all Studio files are required.")
    if not 0<=args.port<=65535:parser.error("Port must be 0–65535.")
    from studio_server import make_server
    try:server=make_server(args.port,args.database,args.enable_ollama)
    except (OSError,sqlite3.Error):
        print("Unable to start local Studio. Check the database path or use another port.",file=sys.stderr);return 1
    url=f"http://127.0.0.1:{server.server_address[1]}/#atlas"
    print(f"Forge Atlas: {url}\nLocal model access: {'enabled explicitly' if args.enable_ollama else 'disabled'}\nPress Ctrl+C to stop.",flush=True)
    if args.open:
        try:webbrowser.open(url)
        except (OSError,webbrowser.Error):print("Open the printed address manually.")
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0

if __name__=="__main__":raise SystemExit(main())
