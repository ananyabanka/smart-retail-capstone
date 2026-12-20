# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # Stage 12 - RAG chatbot (Chroma + Databricks-hosted embedding and LLM)
# MAGIC Keep `chatbot.py` in the **same folder** as this notebook (import `chatbot`).

# COMMAND ----------

# MAGIC %pip install -q chromadb

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %md ## 1. Check the documents are in the repo folder
# MAGIC Layout expected (inside your Git folder): `rag/chatbot.py`, `rag/02_rag_chatbot` (this notebook), `rag/documents/*.md`, `rag/documents/product_catalogue.json`, `rag/eval/test_questions.csv`.

# COMMAND ----------

import os, sys
sys.path.append(os.getcwd())          # the folder of this notebook (must contain chatbot.py)
import importlib
import chatbot as cb
importlib.reload(cb)

print("documents folder:", cb.DOCS_DIR)
print(sorted(os.listdir(cb.DOCS_DIR)))
EVAL_DIR = os.path.join(os.path.dirname(cb.DOCS_DIR), "eval")
print("eval folder:", EVAL_DIR, os.listdir(EVAL_DIR))

# COMMAND ----------

# MAGIC %md ## 2. Which model endpoints exist in YOUR workspace?
# MAGIC Open the **Serving** page too. Pick one embedding model and one chat model, and put their names in `chatbot.py` (`EMBED_ENDPOINT`, `CHAT_ENDPOINT`).

# COMMAND ----------

from databricks.sdk import WorkspaceClient
for e in WorkspaceClient().serving_endpoints.list():
    print(e.name)

# COMMAND ----------

# MAGIC %md ## 3. Smoke test: can the notebook call both models?

# COMMAND ----------

v = cb.embed(["hello"])
print("embedding length:", len(v[0]))
print(cb.chat([{"role": "user", "content": "Reply with the single word OK"}], max_tokens=5))

# COMMAND ----------

# MAGIC %md ## 4. (Optional) show the 'extract text from PDF' step from the brief
# MAGIC The index itself is built from the cleaner `.md` files.

# COMMAND ----------

# MAGIC %pip install -q pypdf

# COMMAND ----------

from pypdf import PdfReader
pdf_path = os.path.join(cb.DOCS_DIR, "03_returns_policy.pdf")
pdf_text = "\n".join(p.extract_text() for p in PdfReader(pdf_path).pages) if os.path.exists(pdf_path) else "(PDF not found)"
print(pdf_text[:500])

# COMMAND ----------

# MAGIC %md ## 5. Build the index (chunk -> embed -> Chroma)

# COMMAND ----------

import glob, os, time
import chatbot as cb

print("1. Docs found:", glob.glob(os.path.join(cb.DOCS_DIR, "*.md")))

t0 = time.time()
print("2. Testing embedding endpoint...")
vec = cb.embed(["hello world"])
print(f"   Embedding worked in {round(time.time() - t0, 2)}s! Dim:", len(vec[0]))

t0 = time.time()
print("3. Testing ChromaDB...")
import chromadb
client = chromadb.EphemeralClient() # in-memory test
print(f"   Chroma imported in {round(time.time() - t0, 2)}s!")


# COMMAND ----------


print(cb.__file__)

# COMMAND ----------

import inspect, chatbot as cb
print("Using NumPy build_index?", "np.array" in inspect.getsource(cb.build_index))

n = cb.build_index()
print("chunks indexed:", n)

# COMMAND ----------

import time
import chatbot as cb

t0 = time.time()
n = cb.build_index()
print(f"1. Indexed {n} chunks in {round(time.time() - t0, 2)}s")

t0 = time.time()
res = cb.answer_question("What is the return policy?")
print(f"2. Single question answered in {round(time.time() - t0, 2)}s:", res["answer"])


# COMMAND ----------

import importlib
import chatbot as cb
importlib.reload(cb)

# n = cb.build_index()
# print("chunks indexed:", n)
# print(cb.answer_question("What is the return policy?"))

# COMMAND ----------

import time
import numpy as np
import chatbot as cb

def fast_embed(texts):
    vectors = []
    client = cb._client()
    for i, t in enumerate(texts):
        print(f"Embedding chunk {i+1}/{len(texts)}...", flush=True)
        out = client.predict(endpoint=cb.EMBED_ENDPOINT, inputs={"input": [t[:2000]]})
        vectors.append(out["data"][0]["embedding"])
        time.sleep(0.1)  # avoids Free Edition rate-limit hang
    return vectors

cb.embed = fast_embed

n = cb.build_index()
print("DONE! Chunks indexed:", n)


# COMMAND ----------

# MAGIC %md ## 6. Try it

# COMMAND ----------

for q in ["How much does it cost to return something I just changed my mind about?",
          "What is the price of the Urban Pillow Pair?",
          "Do you offer gift wrapping?"]:
    r = cb.answer_question(q)
    print("Q:", q, "\nA:", r["answer"], "\nSources:", r["sources"], "\n")

# COMMAND ----------

# MAGIC %md ## 7. Run the 20 test questions
# MAGIC Target: >= 16 of 18 answerable correct **with the right source**, and both unanswerable ones answered "I don't know".

# COMMAND ----------

import time
import pandas as pd
import mlflow

tests = pd.read_csv(f"{EVAL_DIR}/test_questions.csv")

def judge(question, expected, got):
    prompt = (f"Question: {question}\nExpected answer: {expected}\nBot answer: {got}\n"
              "Does the bot answer agree with the expected answer on all key facts (numbers, days, amounts)? "
              "Reply with exactly CORRECT or INCORRECT.")
    return cb.chat([{"role": "user", "content": prompt}], max_tokens=5).strip().upper().startswith("CORRECT")

rows = []
for t in tests.itertuples():
    r = cb.answer_question(t.question)
    idk = "i don't know" in r["answer"].lower()
    if t.type == "answerable":
        wanted = [s.strip().lower() for s in str(t.section).split(";")]
        hit = any(x["file"] == t.source_document and x["section"].lower() in wanted for x in r["retrieved"])
        correct = (not idk) and judge(t.question, t.expected_answer, r["answer"])
        ok = hit and correct
    else:
        hit, correct, ok = "n/a", idk, idk
    rows.append({"id": t.id, "type": t.type, "retrieval_hit": hit, "answer_correct": correct, "pass": ok,
                 "question": t.question, "answer": r["answer"], "sources": "; ".join(r["sources"])})
    time.sleep(1)    # stay under the free-tier rate limits

res = pd.DataFrame(rows)
ans = res[res.type == "answerable"]; unans = res[res.type != "answerable"]
print(f"Answerable passed: {int(ans['pass'].sum())}/{len(ans)}   Unanswerable passed: {int(unans['pass'].sum())}/{len(unans)}")
display(res)

# COMMAND ----------

res.to_csv(f"{EVAL_DIR}/eval_results.csv", index=False)
me = spark.sql("SELECT current_user()").first()[0]
mlflow.set_experiment(f"/Users/{me}/retail_rag_chatbot")
with mlflow.start_run(run_name="eval_20_questions"):
    mlflow.log_params({"embed_endpoint": cb.EMBED_ENDPOINT, "chat_endpoint": cb.CHAT_ENDPOINT, "top_k": cb.TOP_K})
    mlflow.log_metrics({"answerable_pass": int(ans["pass"].sum()), "unanswerable_pass": int(unans["pass"].sum())})
    mlflow.log_artifact(f"{EVAL_DIR}/eval_results.csv")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. If it fails, tune in this order
# MAGIC 1. Look at `retrieval_hit` = False rows: wrong passages retrieved -> raise `TOP_K` to 5-6 or change `max_chars` in `chunk_markdown`.
# MAGIC 2. Retrieved right but answer wrong -> tighten `SYSTEM_PROMPT`.
# MAGIC 3. Unanswerable questions get answered -> add "If unsure, say you don't know" rules or check `distance` values (large = weak match).
# MAGIC Re-run `build_index()` after any chunking change.
