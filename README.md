# Smart Retail – AI Shopping Assistant (Person 5: agent & app)

FastAPI back end + LangGraph agent + Streamlit screens, reading the Gold tables
(built by Person 1) from Databricks.

## Where the files go

Copy the `app/` folder, `.env.example` and the lines of `.gitignore` into the **root of the team repo**.
Don't overwrite files other people own: if a file with the same name already exists, compare them first.

```
app/
  api/            main.py, data_access.py, tools.py, agent.py, safety.py
  ui/             Home.py, pages/1_Search.py, 2_Assistant.py, 3_Analytics.py
  tests/          test_api.py, test_tools.py
  hello_llm.py    try_databricks.py    try_agent.py
  requirements.txt
.env.example
```

## Person 4's FAQ chatbot

`return_policy` in `app/api/tools.py` calls `answer_question()` from `rag/chatbot.py`
(Person 4's folder, in the repo root next to `app/`). The agent passes on only the answer and its
`sources`; the Assistant page shows the sources under the answer.

## Set up (once)

```
python -m venv .venv
.venv\Scripts\activate            (Windows)   or   source .venv/bin/activate   (Mac/Linux)
pip install -r app/requirements.txt
copy .env.example .env            (Windows)   or   cp .env.example .env        (Mac/Linux)
```
Fill in `.env` (never commit it).

## Check each piece (from the repo root)

| Command | What you should see |
|---|---|
| `python -m app.check_endpoints` | Browser sign-in, then `[OK]` for the chat model and the embeddings model |
| `python -m app.try_databricks` | Browser sign-in, then 2 rows from each Gold table |
| `python -m app.try_chatbot` | 3 FAQ answers from Person 4's chatbot, each with sources (the cricket one says "I don't know") |
| `python -m app.try_agent` | 6 answers with `tools_used` (paste a real customer ID and product ID first) |
| `python -m app.api.agent` | Mermaid text of the graph – paste into mermaid.live for a picture |
| `python -m pytest app/tests -q` | `24 passed` |

## Logins and roles (admin set-up, once)

1. Make a signing secret and paste it into `.env` as `AUTH_SECRET=`:
   ```
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
2. Add yourself as admin (asks for your name and a password, typed hidden):
   ```
   python -m app.add_user adithyapersonal04@gmail.com admin
   ```
3. Add the others the same way, or run `python -m app.add_user` and answer the questions.
   This writes `app/users.json` (git-ignored; only a salted hash of each password is saved).
   Run it again with the same email to change a role or password; delete an entry to remove someone.
4. For Streamlit Cloud: `python -m app.add_user --secrets` prints a `USERS_JSON = ...` line for the Secrets box.

| Role | Pages | Notes |
|---|---|---|
| `admin` | Home numbers, Search, Assistant, Analytics | Can test the assistant as any demo customer; `GET /auth/users` lists who can log in |
| `analyst` | Home numbers, Search, Analytics (with Power BI) | |
| `customer` | Search, Assistant | Linked to one `customer_unique_id`; sees only their own profile; the back end always uses that ID |

How it works: the Home page sends the email and password to `POST /auth/login`. The back end checks the
user list (`USERS_JSON` secret if set, else `app/users.json`) and returns a token signed with `AUTH_SECRET`
(valid 8 hours). `ui_common.api_get/api_post` send it as `Authorization: Bearer <token>`, over HTTP or
in-process; every endpoint except `/health` and `/auth/login` checks it and the role.

## Run the app - one command (repo root, `.venv312` active)

```
python -m app.run
```
Starts the back end (http://127.0.0.1:8000/docs) and the screens (http://localhost:8501).
Press Ctrl+C once to stop both. The look (colours) comes from `.streamlit/config.toml`.

## Run the app by hand instead (two terminals, both from the repo root, venv active)

```
uvicorn app.api.main:app --reload        # terminal 1 -> http://127.0.0.1:8000/docs
streamlit run app/ui/Home.py             # terminal 2 -> opens the app in the browser
```
Start the SQL Warehouse in Databricks first; the first query after a pause can take ~1 minute.

## Safety rules
- The customer ID comes from the login (customers) or the admin's demo dropdown, never from the LLM (`make_tools(customer_id)` in `agent.py`).
- Only SELECT queries; user text goes into SQL only as `:name` parameters.
- Secrets only in `.env` / GitHub Secrets.
- Streamlit only calls the FastAPI endpoints.

## Known limitations
- Login is a simple email + password list kept by the admin, not company single sign-on.
  No password reset by email, no lock-out after many wrong tries; Log out only clears the browser session
  (the token itself stays valid until it expires after 8 hours).
- The Power BI report inside the Analytics page asks each viewer to sign in to Power BI; only people the
  report is shared with see it (no "embed for your customers" set-up).
- Olist products have no names (search by category).
- "My orders" is a summary (no per-order table in Gold).
- Recommendations = top-rated in-stock products, not yet tailored per segment.
- FAQ answers come from Person 4's chatbot (`rag/chatbot.py`), which calls Databricks model endpoints:
  it needs the same browser sign-in as the Gold tables, and the first FAQ question of a run is slower
  (it builds the document index, about 30 passages). If the chatbot fails, the assistant says so politely.
- The assistant has no memory between questions: each question is answered on its own.
- The agent uses GPT OSS 120B served by Databricks (Free Edition, daily limits) through the user's own
  browser sign-in - no API keys stored. Browser sign-in works on a laptop, not on an unattended server.

## FAQ chatbot on Free Edition
The embeddings model has a low rate limit. The first `python -m app.try_chatbot` embeds the policy
documents slowly (small batches with pauses) and saves the vectors in `rag_cache/embeddings.json`.
After that, the documents are never embedded again. Run it once BEFORE the demo, and commit
`rag_cache/embeddings.json` (it holds no secrets) so the demo laptop doesn't need to rebuild it.

## Hosting on Streamlit Community Cloud
- Main file: `app/ui/Home.py` · Python 3.12 · packages from the root `requirements.txt`.
- Paste `.streamlit/secrets.toml.example` (filled in) into the app's **Secrets**.
- `API_MODE = "inprocess"` runs the FastAPI back end inside the Streamlit program.
- A Databricks **service principal** (`DATABRICKS_CLIENT_ID` / `DATABRICKS_CLIENT_SECRET`) replaces the
  browser sign-in, which is impossible on a server. It needs: Can Use on the SQL warehouse; USE CATALOG,
  USE SCHEMA and SELECT on the gold schema; Can Query on the chat AND the embeddings model endpoints.
- Login on the cloud: put `AUTH_SECRET` and `USERS_JSON` (from `python -m app.add_user --secrets`) in Secrets.
- Power BI: `POWER_BI_EMBED_URL` and `POWER_BI_URL` go in Secrets too (with quotes - it is TOML).

## Rollback
Revert the bad pull request on GitHub and merge the revert.
