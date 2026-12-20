"""A deterministic smoke evaluation on synthetic reference documents."""
from forge_rag import DEFAULT_CORPUS, LexicalIndex, answer, load_corpus
import json

CASES = [
    ("transient error retry jitter", "retry-policy"),
    ("cross tenant administrator permissions", "tenant-boundary"),
    ("durable idempotency request fingerprint", "idempotency"),
    ("privacy logs redact credentials", "logging"),
    ("grounded retrieval line references citations", "rag"),
    ("infrastructure adapters domain policies", "architecture"),
    ("recipe sourdough starter", None),
    ("distance between Saturn and Neptune", None),
    ("weather tomorrow", None),
]

def evaluate():
    index = LexicalIndex(load_corpus(DEFAULT_CORPUS))
    rows = []
    for q, expected in CASES:
        matches = index.search(q)
        actual = matches[0].passage.source_id if matches else None
        rows.append({"query": q, "expected_top1": expected, "actual_top1": actual, "pass": expected == actual,
                     "mode": answer(q, index)["mode"]})
    report = {"passed": sum(row["pass"] for row in rows), "total": len(rows), "cases": rows}
    print(json.dumps(report, indent=2))
    return report["passed"] == report["total"]

if __name__ == "__main__":
    raise SystemExit(0 if evaluate() else 1)
