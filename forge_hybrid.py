"""Run a hybrid RAG example; optional embeddings and generation are separately opt-in."""
import argparse
import json
from pathlib import Path
from forge_rag import DEFAULT_CORPUS, answer, load_corpus, ollama_generator
from forge_vectors import HybridIndex, feature_embeddings, ollama_embeddings

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--embedding-model", help="Explicit installed offline Ollama embedding model")
    parser.add_argument("--chat-model", help="Explicit installed offline Ollama chat model")
    args = parser.parse_args()
    try:
        embed = ollama_embeddings(args.embedding_model) if args.embedding_model else feature_embeddings
        # Conservative gate for supplied model; tune using representative evaluations.
        index = HybridIndex(load_corpus(args.corpus), embed, vector_min=0.65 if args.embedding_model else 0.23)
        generator = ollama_generator(args.chat_model) if args.chat_model else None
        output = answer(args.query, index, generator)
        output["retrieval"] = "bm25+ollama-embeddings" if args.embedding_model else "bm25+hashed-features"
        print(json.dumps(output, indent=2, ensure_ascii=True))
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(1, f"Forge hybrid failed: {type(exc).__name__}. Check input or local model.\n")

if __name__ == "__main__":
    main()
