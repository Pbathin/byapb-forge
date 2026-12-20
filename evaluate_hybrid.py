"""Compare lexical and hybrid retrieval on a transparent synthetic smoke dataset."""
from pathlib import Path
import json
import time
import math
from forge_rag import DEFAULT_CORPUS, LexicalIndex, load_corpus
from forge_vectors import HybridIndex

def metrics(index, cases):
    relevant = [row for row in cases if row["expected"] is not None]
    unknown = [row for row in cases if row["expected"] is None]
    rows = []
    timings=[]
    for row in cases:
        started=time.perf_counter()
        hits = [m.passage.source_id for m in index.search(row["query"])]
        elapsed=(time.perf_counter()-started)*1000
        timings.append(elapsed)
        expected = row["expected"]
        rank = hits.index(expected) + 1 if expected in hits and expected is not None else None
        rows.append({**row, "hits": hits, "rank": rank, "pass": rank == 1 if expected else not hits,"elapsed_ms":round(elapsed,3)})
    return {
        "queries": len(rows),
        "answerable": len(relevant),
        "unanswerable": len(unknown),
        "top1": sum(r["rank"] == 1 for r in rows),
        "hit_at_3": sum(r["rank"] is not None for r in rows),
        "mrr": round(sum(1 / r["rank"] for r in rows if r["rank"]) / len(relevant), 4),
        "abstained": sum(r["expected"] is None and not r["hits"] for r in rows),
        "p50_ms":round(sorted(timings)[max(0,math.ceil(len(timings)*0.5)-1)],3),
        "p95_ms":round(sorted(timings)[max(0,math.ceil(len(timings)*0.95)-1)],3),
        "rows": rows,
    }

def main():
    cases = json.loads(Path(__file__).with_name("retrieval_cases.json").read_text(encoding="utf-8"))
    passages = load_corpus(DEFAULT_CORPUS)
    results = {"bm25": metrics(LexicalIndex(passages), cases), "hybrid": metrics(HybridIndex(passages), cases)}
    print(json.dumps(results, indent=2))
    # Minimal regression gates on synthetic examples, not a real-world accuracy benchmark.
    hybrid = results["hybrid"]
    return 0 if hybrid["top1"] >= 30 and hybrid["hit_at_3"] >= 32 and hybrid["abstained"] == hybrid["unanswerable"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
