# """RetailNest RAG chatbot (Stage 12, Person 4).

# Pipeline: markdown docs -> chunks -> embeddings (Databricks-hosted model) -> Chroma
#           -> retrieve top-k passages -> LLM answers ONLY from them, with sources.

# Public function for the agent / app:
#     answer_question(question) -> {"answer": str, "sources": [str], "retrieved": [dict]}

# Endpoint names and paths can be changed with environment variables (see below).
# """

"""RetailNest RAG chatbot (Stage 12, Person 4) - Fast NumPy Vector Store."""
import glob
import os
import re
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
DOCS_DIR = os.environ.get("RAG_DOCS_DIR", os.path.join(HERE, "documents"))
EMBED_ENDPOINT = os.environ.get("RAG_EMBED_ENDPOINT", "databricks-gte-large-en")
CHAT_ENDPOINT = os.environ.get("RAG_CHAT_ENDPOINT", "databricks-meta-llama-3-3-70b-instruct")
TOP_K = 4

IDK = ("I don't know based on our policy documents. "
       "Please contact support at support@retailnest.example.")

SYSTEM_PROMPT = f"""You are the RetailNest customer-support assistant.
Answer ONLY from the numbered passages provided. Rules:
- Use only facts that appear in the passages. Never use outside knowledge and never guess.
- After each fact, cite the passage it came from like [1] or.
- If the passages do not contain the answer, reply exactly: "{IDK}"
- Live stock levels are not in the documents. For availability, tell the customer to check the product page.
- Be concise (at most 4 sentences). Prices are in Brazilian reais (R$)."""

_INDEX_CACHE = None


def _client():
    from mlflow.deployments import get_deploy_client
    return get_deploy_client("databricks")


def embed(texts, batch=16):
    vectors = []
    for i in range(0, len(texts), batch):
        out = _client().predict(endpoint=EMBED_ENDPOINT, inputs={"input": texts[i:i + batch]})
        vectors += [d["embedding"] for d in out["data"]]
    return vectors


def chat(messages, max_tokens=500):
    out = _client().predict(endpoint=CHAT_ENDPOINT,
                            inputs={"messages": messages, "max_tokens": max_tokens, "temperature": 0.0})
    return out["choices"][0]["message"]["content"]


def _split_long(body, max_chars):
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    out, buf = [], ""
    for p in paras:
        if buf and len(buf) + len(p) > max_chars:
            out.append(buf.strip())
            buf = ""
        buf += p + "\n\n"
    if buf.strip():
        out.append(buf.strip())
    return out


def chunk_markdown(text, filename, max_chars=1200):
    stem = os.path.splitext(filename)[0]
    is_catalogue = stem.startswith("06_")
    lines = text.splitlines()
    title = lines[0].lstrip("# ").strip() if lines else stem
    sections, heading, buf = [], None, []

    def flush():
        if heading and "".join(buf).strip():
            sections.append((heading, "\n".join(buf).strip()))

    for line in lines[1:]:
        if line.startswith("## ") or (is_catalogue and line.startswith("### ")):
            flush()
            heading, buf = line.lstrip("# ").strip(), []
        else:
            buf.append(line)
    flush()

    chunks = []
    for heading, body in sections:
        if len(body) < 20:
            continue
        for n, part in enumerate(_split_long(body, max_chars)):
            chunks.append({"id": f"{stem}-{len(chunks)}", "file": stem, "section": heading,
                           "text": f"{title} - {heading}\n{part}"})
    return chunks


def build_index(docs_dir=DOCS_DIR, store_dir=None, backup_dir=None):
    global _INDEX_CACHE
    chunks = []
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.md"))):
        with open(path, encoding="utf-8") as f:
            chunks += chunk_markdown(f.read(), os.path.basename(path))
    if not chunks:
        raise FileNotFoundError(f"No .md documents found in {docs_dir}")
    mat = np.array(embed([c["text"] for c in chunks]), dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True) + 1e-10
    _INDEX_CACHE = {"chunks": chunks, "vectors": mat / norms}
    return len(chunks)


def get_index():
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        build_index()
    return _INDEX_CACHE


def answer_question(question, k=TOP_K):
    q = (question or "").strip()
    if not q:
        return {"answer": IDK, "sources": [], "retrieved": []}
    idx = get_index()
    q_vec = np.array(embed([q])[0], dtype=np.float32)
    q_vec = q_vec / (np.linalg.norm(q_vec) + 1e-10)
    sims = idx["vectors"] @ q_vec
    top_ids = np.argsort(-sims)[:min(k, len(sims))]

    retrieved = [{"file": idx["chunks"][i]["file"],
                  "section": idx["chunks"][i]["section"],
                  "distance": round(float(1.0 - sims[i]), 3),
                  "text": idx["chunks"][i]["text"]} for i in top_ids]
    passages = "\n\n".join(f"[{i + 1}] ({r['file']} | {r['section']})\n{r['text']}"
                           for i, r in enumerate(retrieved))
    answer = chat([{"role": "system", "content": SYSTEM_PROMPT},
                   {"role": "user", "content": f"Passages:\n{passages}\n\nQuestion: {q}"}]).strip()

    if "i don't know" in answer.lower():
        sources = []
    else:
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer) if 1 <= int(n) <= len(retrieved)})
        used = [retrieved[i - 1] for i in cited] or retrieved
        sources = list(dict.fromkeys(f"{r['file']} | {r['section']}" for r in used))
    return {"answer": answer, "sources": sources, "retrieved": retrieved}


# import glob
# import os
# import re
# import shutil

# HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
# # Documents live in the repo: <folder of this file>/documents (override with RAG_DOCS_DIR)
# DOCS_DIR = os.environ.get("RAG_DOCS_DIR", os.path.join(HERE, "documents"))
# STORE_DIR = os.environ.get("RAG_STORE_DIR", "/tmp/chroma_retailnest")
# BACKUP_DIR = os.environ.get("RAG_BACKUP_DIR", "")   # optional copy of the index; empty = rebuild when needed
# EMBED_ENDPOINT = os.environ.get("RAG_EMBED_ENDPOINT", "databricks-gte-large-en")
# CHAT_ENDPOINT = os.environ.get("RAG_CHAT_ENDPOINT", "databricks-meta-llama-3-3-70b-instruct")
# COLLECTION = "retailnest_docs"
# TOP_K = 4

# IDK = ("I don't know based on our policy documents. "
#        "Please contact support at support@retailnest.example.")

# SYSTEM_PROMPT = f"""You are the RetailNest customer-support assistant.
# Answer ONLY from the numbered passages provided. Rules:
# - Use only facts that appear in the passages. Never use outside knowledge and never guess.
# - After each fact, cite the passage it came from like [1] or [2].
# - If the passages do not contain the answer, reply exactly: "{IDK}"
# - Live stock levels are not in the documents. For availability, tell the customer to check the product page.
# - Be concise (at most 4 sentences). Prices are in Brazilian reais (R$)."""

# _COLLECTION_CACHE = None


# # ---------- model calls (Databricks Foundation Model APIs: no API key needed) ----------
# def _client():
#     from mlflow.deployments import get_deploy_client
#     return get_deploy_client("databricks")


# def embed(texts, batch=16):
#     vectors = []
#     for i in range(0, len(texts), batch):
#         out = _client().predict(endpoint=EMBED_ENDPOINT, inputs={"input": texts[i:i + batch]})
#         vectors += [d["embedding"] for d in out["data"]]
#     return vectors


# def chat(messages, max_tokens=500):
#     out = _client().predict(endpoint=CHAT_ENDPOINT,
#                             inputs={"messages": messages, "max_tokens": max_tokens, "temperature": 0.0})
#     return out["choices"][0]["message"]["content"]


# # ---------- chunking ----------
# def _split_long(body, max_chars):
#     paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
#     out, buf = [], ""
#     for p in paras:
#         if buf and len(buf) + len(p) > max_chars:
#             out.append(buf.strip())
#             buf = ""
#         buf += p + "\n\n"
#     if buf.strip():
#         out.append(buf.strip())
#     return out


# def chunk_markdown(text, filename, max_chars=1200):
#     """Split on '## ' headings (catalogue: one chunk per '### ' product)."""
#     stem = os.path.splitext(filename)[0]
#     is_catalogue = stem.startswith("06_")
#     lines = text.splitlines()
#     title = lines[0].lstrip("# ").strip() if lines else stem
#     sections, heading, buf = [], None, []

#     def flush():
#         if heading and "".join(buf).strip():
#             sections.append((heading, "\n".join(buf).strip()))

#     for line in lines[1:]:
#         if line.startswith("## ") or (is_catalogue and line.startswith("### ")):
#             flush()
#             heading, buf = line.lstrip("# ").strip(), []
#         else:
#             buf.append(line)
#     flush()

#     chunks = []
#     for heading, body in sections:
#         if len(body) < 20:
#             continue
#         for n, part in enumerate(_split_long(body, max_chars)):
#             chunks.append({"id": f"{stem}-{len(chunks)}", "file": stem, "section": heading,
#                            "text": f"{title} - {heading}\n{part}"})
#     return chunks


# # ---------- index ----------
# # ---------- index ----------
# def build_index(docs_dir=DOCS_DIR, store_dir=STORE_DIR, backup_dir=BACKUP_DIR):
#     import chromadb
#     global _COLLECTION_CACHE
#     chunks = []
#     for path in sorted(glob.glob(os.path.join(docs_dir, "*.md"))):
#         with open(path, encoding="utf-8") as f:
#             chunks += chunk_markdown(f.read(), os.path.basename(path))
#     if not chunks:
#         raise FileNotFoundError(f"No .md documents found in {docs_dir}")
#     vectors = embed([c["text"] for c in chunks])
#     client = chromadb.EphemeralClient()
#     try:
#         client.delete_collection(COLLECTION)
#     except Exception:
#         pass
#     col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
#     col.add(ids=[c["id"] for c in chunks], documents=[c["text"] for c in chunks],
#             embeddings=vectors,
#             metadatas=[{"file": c["file"], "section": c["section"]} for c in chunks])
#     _COLLECTION_CACHE = col
#     return len(chunks)


# def get_collection():
#     global _COLLECTION_CACHE
#     if _COLLECTION_CACHE is None:
#         build_index()
#     return _COLLECTION_CACHE



# # ---------- the function the agent / app calls ----------
# def answer_question(question, k=TOP_K):
#     q = (question or "").strip()
#     if not q:
#         return {"answer": IDK, "sources": [], "retrieved": []}
#     res = get_collection().query(query_embeddings=embed([q]), n_results=k,
#                                  include=["documents", "metadatas", "distances"])
#     retrieved = [{"file": m["file"], "section": m["section"], "distance": round(float(d), 3), "text": doc}
#                  for doc, m, d in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])]
#     passages = "\n\n".join(f"[{i + 1}] ({r['file']} | {r['section']})\n{r['text']}"
#                            for i, r in enumerate(retrieved))
#     answer = chat([{"role": "system", "content": SYSTEM_PROMPT},
#                    {"role": "user", "content": f"Passages:\n{passages}\n\nQuestion: {q}"}]).strip()

#     if "i don't know" in answer.lower():
#         sources = []
#     else:
#         cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer) if 1 <= int(n) <= len(retrieved)})
#         used = [retrieved[i - 1] for i in cited] or retrieved
#         sources = list(dict.fromkeys(f"{r['file']} | {r['section']}" for r in used))
#     return {"answer": answer, "sources": sources, "retrieved": retrieved}
