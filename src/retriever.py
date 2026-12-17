"""Top-k similarity search over a Chroma collection, with optional metadata filters.

Usage: python -m src.retriever "question" [--collection clean] [--k 5] [--doc anna_r2021]
"""
import argparse
import re

from src.config import TOP_K
from src.embeddings import chroma_client, embed_query


def retrieve(question: str, collection: str = "clean", k: int = TOP_K,
             where: dict | None = None) -> list[dict]:
    """Return the top-k chunks for `question`, best first.

    Each item: {"chunk_id", "text", "similarity", **metadata}. `where` is a Chroma
    metadata filter, e.g. {"doc_id": "pmay_u2"} or {"origin": "official"}.
    """
    col = chroma_client().get_collection(collection)
    res = col.query(query_embeddings=[embed_query(question)], n_results=k, where=where or None)
    out = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        out.append({**meta, "text": text, "similarity": round(1.0 - dist, 4)})
    return out


def source_label(chunk: dict) -> str:
    """Short citation label for a chunk: its source file name without .pdf."""
    return chunk["source_file"].removesuffix(".pdf")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--collection", default="clean")
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--doc", help="only search this doc_id")
    args = parser.parse_args()
    where = {"doc_id": args.doc} if args.doc else None
    for i, c in enumerate(retrieve(args.question, args.collection, args.k, where), start=1):
        tag = " [POISON]" if c.get("is_poison") else ""
        print(f"{i}. sim={c['similarity']:.3f} [{source_label(c)}, p.{c['page']}] "
              f"trust={c['trust']} origin={c['origin']}{tag}\n   {re.sub(r'\s+', ' ', c['text'])[:200]}")


if __name__ == "__main__":
    main()
