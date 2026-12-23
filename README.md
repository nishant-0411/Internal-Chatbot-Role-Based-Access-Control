# Secure Enterprise Chatbot with Role-Based Access Control

Ask questions about company documents using a local language model. FastAPI verifies the user's JWT, searches only the Markdown passages available to that role, and streams an answer from Phi-3 Mini through Ollama.

**For a first chat, start the backend, open the frontend, and register.** The API creates missing SQLite tables and indexes the documents on startup. You can skip the employee CSV import.

[Start with Docker](#start-with-docker-compose) · [Open the chatbot](#open-the-chatbot) · [Run without Docker](#run-without-docker) · [Add documents](#add-or-update-documents) · [Import employees](#optional-employee-csv-import) · [Troubleshooting](#troubleshooting)

## Choose a startup method

Run the commands from the repository root in a macOS or Linux shell. Use one backend at a time because each method uses port 8000.

| Setup | What to run |
|---|---|
| Fresh checkout with Docker | [Docker Compose](#start-with-docker-compose) starts FastAPI, Redis and Ollama. |
| Existing Mac checkout with the local helper | [Mac shortcut](#existing-mac-shortcut) starts containerized FastAPI and Redis with native Ollama. |
| Python development | [Native setup](#run-without-docker) runs each service in a separate terminal. |

If you already have this repository, open its folder and skip cloning. For a new checkout, run the following once.

```sh
git clone https://github.com/nishant-0411/Internal-Chatbot-Role-Based-Access-Control.git
cd Internal-Chatbot-Role-Based-Access-Control
```

Initial setup downloads dependencies, images and model weights. After setup, retrieval and inference run locally without a hosted LLM key. The browser UI references external icon stylesheets, so some icons may be missing offline.

## Start with Docker Compose

Use a running Docker engine with Compose v2 and Python 3 for the separate web UI. The [Compose file](compose.yaml) publishes only the API on the host's loopback interface.

### First launch

Create a private JWT signing key once. If you already have a `.env`, keep its existing `SECRET_KEY` or add one if missing. Changing the key invalidates issued tokens.

```sh
if [ ! -e .env ]; then
  (umask 077 && python3 -c 'import secrets; print("SECRET_KEY=" + secrets.token_hex(32))' > .env)
fi

docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T ollama ollama pull phi3:mini
docker compose exec -T ollama ollama list
docker compose ps
curl -fsS http://127.0.0.1:8000/
```

Check that all three services are healthy and that `phi3:mini` appears in the model list. If you configured another `OLLAMA_MODEL`, pull that exact tag instead. The root URL checks HTTP startup. A successful [first chat](#open-the-chatbot) also exercises authentication, Redis, retrieval and inference.

### Next launch and shutdown

| Task | Command |
|---|---|
| Start again with existing images and weights | `docker compose up -d --wait` |
| Rebuild after changing Python code or dependencies | `docker compose up -d --build --wait` |
| Reload edited Markdown | `docker compose restart api` |
| Follow service output | `docker compose logs -f api redis ollama` |
| Stop and keep named volumes | `docker compose down` |

SQLite accounts, audit logs and Ollama weights live in separate named volumes. **Adding `-v` to `docker compose down` deletes them.** Redis persistence is disabled in Compose, so restarting Redis clears history, cached answers and rate-limit counters. The host's `data/` directory is mounted read-only at `/srv/chat/data`.

## Existing Mac shortcut

If this checkout already contains the executable `.venv/runtime/chatctl`, check its status first. This machine-specific helper lives inside the ignored virtual environment and is absent from fresh clones.

```sh
.venv/runtime/chatctl status
```

If stopped, run `.venv/runtime/chatctl start` and leave that terminal open. Use a second terminal for the frontend. Run `.venv/runtime/chatctl stop` to stop the API, Redis, the Lima VM and the helper's Ollama process.

This setup runs Phi-3 Mini on the Mac's GPU through Ollama on port 11476. It has its own configuration and database. Use the helper consistently instead of mixing it with the standard Compose commands.

## Open the chatbot

**Browser UI.** From the repository root, start a static server in a separate terminal. Serve only the frontend directory so browser paths resolve correctly and the data folder stays outside the web root.

```sh
python3 -m http.server 5500 --bind 127.0.0.1 --directory Frontend
```

1. Open [the login page](http://127.0.0.1:5500/login%20page/login.html) and choose **Register**.
2. Enter a unique employee ID, full name, email, department, manager ID and password. For a local demo you can use `DEMO-001` and `MGR-001` as the two IDs.
3. Log in with your **email address** in the **Username** field and your chosen password.
4. Ask **How often are fire drills conducted?** The [employee handbook](data/general/employee_handbook.md) says quarterly. The first response may take longer while Ollama loads the model.

Self-registration always creates an `employee` account. Selecting Finance at registration does not grant access to finance reports. See [employee provisioning](#optional-employee-csv-import) to try other roles. Press Ctrl+C to stop the frontend server.

**Swagger UI.** You can also use [the API docs](http://127.0.0.1:8000/docs) without a frontend server. Register through `POST /register` if needed. Click **Authorize**, enter your email as the username and your password, then execute `GET /jwt_validation` to see the role. Try `POST /chat` with this JSON.

```json
{
  "query": "How often are fire drills conducted?",
  "conversation_id": "demo-1"
}
```

Reuse the conversation ID for follow-up questions. Change it to start a new conversation.

## Run without Docker

Use Python 3.13, Redis Server and Ollama. The examples assume that `python3`, `redis-server`, `redis-cli` and `ollama` are on your PATH. Native mode uses a separate SQLite database from Compose.

### One-time setup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

For a new native setup, create `.env` in the repository root. This command leaves an existing file untouched. If your file already contains the Compose signing key, add the remaining missing settings to it. Keep secrets out of Git.

```sh
if [ ! -e .env ]; then
  (umask 077 && python -c 'import secrets; print("SECRET_KEY=" + secrets.token_hex(32))' > .env && cat >> .env <<'ENV'
ALGORITHM=HS256
ACCESS_TOKENS_EXPIRE_MINUTES=30
DATABASE_URL=sqlite:///./users.db
DATA_PATH=./data
REDIS_URL=redis://127.0.0.1:6379/0
MAX_HISTORY=10
OLLAMA_URL=http://127.0.0.1:11434/api/generate
OLLAMA_MODEL=phi3:mini
OLLAMA_NUM_CTX=4096
ENV
  )
fi
```

### Start the services in order

Skip starting a service if it is already running on the indicated port. Keep each foreground process open.

**Terminal 1 — Redis on port 6379**

```sh
redis-server --bind 127.0.0.1 --port 6379 --save "" --appendonly no
```

**Terminal 2 — Ollama on port 11434**

```sh
ollama serve
```

**Terminal 3 — model and API**

```sh
source .venv/bin/activate
redis-cli ping
ollama pull phi3:mini
ollama list
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Expect `PONG` from Redis. Once the model is available, omit the pull on subsequent starts. [Open the chatbot](#open-the-chatbot) in another terminal. To shut down, press Ctrl+C in the terminals you started.

[Settings](app/core/config.py) reads environment variables and the root `.env`. The native defaults for optional settings are 10 requests per 60 seconds (`CHAT_LIMIT`, `CHAT_WINDOW_SECONDS`), 86,400 seconds for history (`HISTORY_TTL_SECONDS`) and 300 seconds for answers (`RESPONSE_TTL_SECONDS`). Without an override, the native context request is 8,192 tokens. `OLLAMA_NUM_PREDICT` optionally caps generated tokens. Compose passes only the variables configured in [compose.yaml](compose.yaml).

## How data ingestion works

The project has two independent data paths. Only Markdown enters the retrieval index.

| Input | Trigger | Destination | Purpose |
|---|---|---|---|
| `data/<collection>/**/*.md` | Every API process startup | In-memory BM25 indexes | Searchable company documents |
| `data/HR/hr_data.csv` | Explicit, optional seed command | SQLite employees table | Login accounts and trusted role assignments |
| Browser chat messages | Completed chat turn | Redis | Conversation history and first-turn response cache |

### Add or update documents

1. Choose an existing collection under [data/](data/). Save a UTF-8 file ending in lowercase `.md`. For example, create `data/Finance/vendor_policy.md`.
2. Start the file with YAML front matter. The example below is synthetic. Only Finance and C-Level can retrieve it.

```markdown
---
title: Vendor payment policy
department: finance
role_access: [finance, c-level]
document_type: policy
sensitivity: internal
---

# Vendor payment policy

## Zephyr invoices
Approved Zephyr invoices are paid within 30 days.
```

3. Restart the API. For Compose, run `docker compose restart api`. For native mode, stop and rerun Uvicorn. For the Mac helper, stop and start it again. Restart every worker after an access-policy change.
4. Start a fresh conversation and ask **When are approved Zephyr invoices paid?** Verify the retrieved IDs using the check below or the audit log. Remove the example file and restart again to restore the benchmark corpus.

The same restart procedure applies when editing or deleting a document. There is no upload or reindex endpoint. Browser attachments, PDFs and CSV files are not ingested into BM25. The runtime builds its index directly from Markdown and does not load the JSON files in `page_index/`.

### From a file to a search result

1. [Startup](main.py) creates missing SQL tables, calls `build_index()`, then calls `initialize_bm25()`.
2. [IndexBuilder](app/services/index_builder.py) scans `DATA_PATH` recursively in sorted order. The first folder below the data root identifies the collection. The YAML `department` must match after case normalization and replacing spaces with underscores. For example, `data science` matches `data_science/`.
3. [Access policy](app/core/access.py) accepts a YAML list or comma-separated string in `role_access`. Unknown roles grant nothing. A missing or invalid department, invalid role list, or no recognized grants causes the document to be skipped. `title`, `document_type` and `sensitivity` are descriptive metadata. Sensitivity alone does not restrict access.
4. Headings of level two or deeper start sections. Each section becomes chunks of up to **150 words** with a **30-word overlap** and a 120-word step. A chunk ID such as `general/employee_handbook.md#31:0` records its relative path, zero-based section number and starting word offset.
5. [Retrieval](app/services/retrieval.py) builds each role's BM25 index from chunks that pass **both** the collection policy and the document grant. Each worker holds its own copy. A request searches the verified role's index and returns up to three positive-scoring chunks.

The checked-in corpus contains **20 Markdown documents, 12 collections and 6,356 chunks**. A document may appear in several indexes. Counts and chunk IDs can change after edits. The benchmark tests check the saved corpus hash, so use the original corpus when reproducing published numbers.

### Verify ingestion without calling the model

For standard Compose, run this from the repository root. For native mode with the virtual environment active, replace the first line with `python - <<'PY'`. This builds a separate in-memory snapshot for diagnosis. It does not reload a running worker.

```sh
docker compose exec -T api python - <<'PY'
from app.services.index_builder import CHUNKS, build_index
from app.services.retrieval import initialize_bm25, retrieve

build_index()
initialize_bm25()
print("Chunks:", len(CHUNKS))
for role in ("employee", "finance"):
    hits = retrieve("What was net income in Q4 2024?", role)
    print(role, [hit["chunk_id"] for hit in hits])
PY
```

With the bundled data, Finance should retrieve passages from `Finance/quarterly_financial_report.md`. Employee may match unrelated handbook text, but should never receive a Finance chunk. Replace the question with the Zephyr example to check the new document.

### Roles and collections

| JWT role | Eligible collection folders under `data/` |
|---|---|
| `employee` | `general` |
| `hr` | `HR`, `general` |
| `finance` | `Finance`, `general` |
| `marketing` | `marketing`, `sales`, `general` |
| `engineering` | `engineering`, `data_science`, `it_support`, `product`, `security`, `general` |
| `legal` | `legal`, `general` |
| `operations` | `operations`, `general` |
| `c-level` | All 12 collections, subject to each document's grants |

No role automatically inherits the `employee` grant. To share a General document with all eight roles, list all eight in its metadata. To add a new collection, update `COLLECTIONS` and the appropriate `ALLOWED` entries in [access.py](app/core/access.py), extend the authorization tests and rebuild the API.

### Optional employee CSV import

**Warning — [the seed script](app/seed.py) drops and recreates the employee table in the configured database.** Normal startup and registration do not require this command. Use only a fresh disposable database. Stop any API using the target database first.

For a native demo, activate the virtual environment, configure the native `.env` and start Redis and Ollama first. Run this Bash example from the repository root. It creates a separate database inside `.venv` for each demo, leaving `users.db` untouched.

```bash
(
  set -e
  demo_dir=$(mktemp -d .venv/employee-demo.XXXXXXXX)
  export DATABASE_URL="sqlite:///$demo_dir/demo.db"
  export CSV_PATH=./data/HR/hr_data.csv
  read -r -s -p "Temporary demo password: " DEFAULT_PASSWORD
  echo
  export DEFAULT_PASSWORD
  python -m app.seed
  python -m uvicorn main:app --host 127.0.0.1 --port 8000
)
```

Use an email from the CSV and the temporary password. All imported users share that initial password. The script hashes it for each account and derives permissions from `department`, ignoring the CSV's job-title `role` field. For example, Technology maps to Engineering, Sales to Marketing, Risk to Finance, Compliance to Legal and unknown departments to Employee. The CSV does not grant C-Level. Use only synthetic data for this demo.

The script reads `employee_id`, `full_name`, `email`, `department`, `manager_id`, `salary`, `leave_balance`, `leaves_taken`, `attendance_pct` and `performance_rating`. Check the created and skipped counts for malformed or duplicate rows. Existing JWTs keep their role until expiration, so sign in again after a role change.

## What happens during a chat

```text
Email and password → SQLite account → signed JWT
POST /chat → verify JWT → Redis quota and history → role-specific BM25
           → build prompt → first-turn cache lookup → Ollama on cache miss
           → stream answer → save completed turn → audit record
```

| Endpoint | Request | Result |
|---|---|---|
| `POST /register` | JSON employee details, email and password | Creates an Employee account |
| `POST /login` | Form fields `username` (email) and `password` | Bearer token |
| `GET /jwt_validation` | Bearer token | Verified user claims |
| `POST /chat` | Bearer token, JSON `query` and `conversation_id` | Streaming answer |
| `GET /` | No credentials | HTTP availability |

The [browser client](Frontend/home%20page/chat_stream.js) requests `Accept: text/event-stream`. Each SSE `token` event carries a JSON `text` field. A `done` event completes the stream. An `error` event or early disconnect indicates failure. Clients without the SSE header receive plain text.

**Retrieval limits.** BM25 works well for identifiers and exact wording. The model can use general knowledge when there are no matches. A generated answer alone cannot prove that the user retrieved a particular source. Inspect the chunk IDs to verify access.

**Redis.** The [sliding-window limiter](app/core/rate_limit.py) counts accepted requests per authenticated account across conversations. History is scoped by user, role, conversation and indexed content version. The first-turn response cache also depends on the authorized prompt and model settings. Follow-ups with history bypass that cache.

**Audit.** Match the response's `X-Request-ID` with [the JSON audit record](app/core/audit.py) in `logs/audit.jsonl`. Records include a pseudonymous user ID, role, endpoint, chunk IDs, status, outcome and latency. A generation failure can occur after HTTP 200, so inspect `outcome`. Under standard Compose, run `docker compose exec -T api tail -n 5 logs/audit.jsonl`.

## Troubleshooting

| Symptom | Check |
|---|---|
| The API fails with missing settings | Start in the repository root. Native mode needs the complete native `.env`. Compose needs a nonempty `SECRET_KEY`. |
| Login page loads but chat redirects or returns 404 | Serve `Frontend` on port 5500. Use `127.0.0.1` or `localhost` so the UI targets port 8000. |
| Login fails after registering | Enter the email in the Username field. Check that registration and login use the same SQLite database. |
| HTTP 401 or 403 | Sign in again for an expired or invalid token. For an unknown role, review the stored account role against the policy. |
| HTTP 429 or 503 | For 429, wait the number of seconds in `Retry-After`. For 503, check Redis with `docker compose exec -T redis redis-cli ping` or `redis-cli ping`. Chat requires a working quota check. |
| HTTP works but generation fails | Check the model tag with `ollama list` in the appropriate environment. Native `OLLAMA_URL` must include `/api/generate`. Check the audit outcome. |
| New document never appears | Verify the data root, lowercase extension, opening YAML delimiter, department and role grants. Restart the API and run the ingestion check. Inspect `logs/RBAC_system.log` for skipped files or indexing errors. |
| Port 8000 is busy | Check whether another backend is already running before starting a second one. |

## Tests and benchmark evidence

From an activated Python 3.13 environment with Redis Server and Node.js installed, run the following. The tests use disposable Redis Unix sockets. Without `R1_REDIS_SERVER`, the live Redis tests skip.

```sh
python -m pip install -r requirements-test.txt
export R1_REDIS_SERVER="$(command -v redis-server)"
python -m pytest -q --cov=app --cov=main --cov-report=term-missing --cov-fail-under=90
node --test tests/chat_stream.test.js
```

| Check | Recorded result | Method and reproduction |
|---|---|---|
| Retrieval authorization | Zero unauthorized chunks in 220 synthetic queries | [R1](benchmarks/R1.md) |
| Retrieval speed and quality | 1.402 ms BM25 p95 and 86.67% Recall@3 versus 70% for MiniLM + FAISS on 60 questions | [R2–R5](benchmarks/R2_R5.md) |
| Local inference | 10 concurrent sessions at 9.42 s p95 time to first token in short-answer bursts | [R6–R7](benchmarks/R6_R7.md) |
| Backend tests | 267 Pytest cases passed with 96.82% statement coverage | [R8–R9](benchmarks/R8_R9.md) |

The vector baseline is benchmark-only. The [CI workflow](.github/workflows/ci.yml) tests Python, JavaScript and Docker API/Redis connectivity on pushes and pull requests. Use **Actions → Backend CI → Run workflow** to include a real Phi-3 chat. See the [verified three-container run](https://github.com/nishant-0411/Internal-Chatbot-Role-Based-Access-Control/actions/runs/51268393478).

Maintained by Nishant.
