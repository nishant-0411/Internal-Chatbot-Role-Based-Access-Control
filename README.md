# 🏢 Internal RBAC Chatbot (Offline RAG System)

A fully offline **Role-Based Access Control (RBAC) AI Assistant** built using:

- 🔐 FastAPI (JWT Authentication)
- 🗂 In-Memory BM25 Lexical Search (Rank-BM25)
- 🧠 Vectorless Keyword Search (High Precision, Zero Dep)
- 🤖 Ollama + Phi3 (Local LLM)
- 📊 Department-Based Access Control
- 🏗 Clean Modular Backend Architecture

This project simulates a real **enterprise internal knowledge assistant** that restricts document access based on user roles.

---

## 🚀 Features

- ✅ JWT-based authentication
- ✅ Role-Based Access Control (RBAC)
- ✅ Department-level document filtering
- ✅ Sub-second lexical similarity search using in-memory BM25
- ✅ Fully offline LLM (no API key required)
- ✅ Context-aware RAG pipeline
- ✅ Clean service-based architecture
- ✅ Config-driven environment setup

---

## 🏗 Architecture Overview

User  
↓  
FastAPI (JWT Auth)  
↓  
Role Validation  
↓  
In-Memory BM25 Search Engine (Lexical + Metadata Filter)  
↓  
Ollama (Local LLM - Phi3)  
↓  
Context-Aware Answer  

---

## 📂 Project Structure

```
Internal-Chatbot-RBAC/
│
├── app/
│   ├── api/
│   │   ├── auth.py
│   │   ├── chat.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │
│   ├── services/
│   │   ├── index_builder.py
│   │   ├── rag_orchestrator.py
│   │   ├── retrieval.py
│   │   ├── streaming.py
│
├── data/                # Department documents
├── main.py
├── requirements.txt
└── README.md
```

---

## 🔐 Roles & Access

Each indexed Markdown document must explicitly grant the role and match its collection folder.
The signed JWT selects a prefiltered BM25 index. Unknown roles are denied.

| Role | Eligible collections |
|---|---|
| HR | HR, General |
| Finance | Finance, General |
| Marketing | Marketing, Sales, General |
| Engineering | Engineering, Data Science, IT Support, Product, Security, General |
| Legal | Legal, General |
| Operations | Operations, General |
| Employee | General |
| C-Level | All 12, subject to document grants |

The trusted seed mapping assigns Compliance to Legal and Operations to Operations.
Business and unknown departments get Employee. The seed script drops existing tables,
so use it only for a disposable database. Existing accounts need a separate role review.

Redis stores conversation turns and first-turn answers. The defaults are
`REDIS_URL=redis://localhost:6379/0`, `HISTORY_TTL_SECONDS=86400` and
`RESPONSE_TTL_SECONDS=300`. An unavailable quota check returns HTTP 503. Cache and
history errors after a successful quota check are handled independently.

Self-registration grants Employee only. Provision department roles through trusted database
administration. Review existing accounts before deployment because earlier versions accepted
client-supplied roles. See [R1 evidence and migration notes](benchmarks/R1.md).

---

## 🧠 RAG Workflow

1. User logs in → receives JWT token  
2. User sends query to `/chat`  
3. Role extracted from JWT  
4. BM25 retrieval targets optimal content section filtered by department  
5. Retrieved context passed to local LLM  
6. LLM generates answer using ONLY internal context  

---

# ⚙️ Installation Guide (Step-by-Step)

This guide is for anyone cloning the repository.

---

## 1️⃣ Clone the Repository

```bash
git clone https://github.com/YOUR-USERNAME/Internal-Chatbot-RBAC.git
cd Internal-Chatbot-RBAC
```

---

## 2️⃣ Create Virtual Environment

Mac/Linux:

```bash
python -m venv venv
source venv/bin/activate
```

Windows:

```bash
python -m venv venv
venv\Scripts\activate
```

---

## 3️⃣ Install Dependencies

```bash
pip install -r requirements.txt
```

---

## 4️⃣ Initialize the database

The API creates missing tables at startup. Register a new Employee account through
the UI, or provision trusted department accounts separately. For a disposable
demo database only, `python -m app.seed` **drops existing tables** and imports
the CSV configured by `CSV_PATH` using `DEFAULT_PASSWORD`. Never run that command
on a database you want to keep. Importing the module does not seed anything.

---

# 🤖 5️⃣ Install Ollama (Required for LLM)

### Mac:

```bash
brew install ollama
```

### Pull Model:

```bash
ollama pull phi3
```

---

# ▶ 6️⃣ Start Ollama Server

```bash
ollama serve
```

Leave this running in background.

---

# 📚 7️⃣ Document Indexing

The application automatically builds the in-memory BM25 index on startup by reading the markdown files in the `/data` directory. No manual step is required.

---

# 🚀 8️⃣ Run FastAPI Server

```bash
uvicorn main:app --reload
```

Server runs at:

```
http://127.0.0.1:8000
```

---

# 🌐 9️⃣ Open API Docs

Open in browser:

```
http://127.0.0.1:8000/docs
```

---

# 🔑 🔟 Usage Flow

1. Call `/login`
2. Enter seeded credentials
3. Copy access token
4. Click **Authorize**
5. Paste token
6. Call `/chat`
7. Ask questions based on your role

---

# 🧪 Example Test Queries

### HR User:
```
What is the leave policy?
```

### Finance User:
```
Summarize financial performance over the past three years.
```

### C-Level User:
```
Provide an executive summary of company performance across all departments.
```

---

# 🛠 Configuration

All runtime configs are managed via:

```
app/core/config.py
```

Includes:
- Token expiry
- Ollama URL
- Model name
- Collection name

---

# 🧩 Tech Stack

| Component | Technology |
|------------|------------|
| Backend | FastAPI |
| Auth | JWT |
| Search Engine | In-Memory BM25 (Rank-BM25) |
| Extraction | Regex / Custom Stop Words |
| LLM | Ollama (Phi3) |
| Chunking | Markdown Section Splitting |

---

# 🏆 Future Improvements

- Add document citations

---

# 👨‍💻 Author

Nishant  
B.Tech CSE | Backend & AI Systems Enthusiast  

---

## Streaming chat

Send an authenticated POST to `/chat` with a JSON body containing `query` and
`conversation_id`. The web client requests `Accept: text/event-stream` via fetch
to support a bearer token and POST body. Legacy clients still receive plain text.

Each SSE event has a JSON data line. Append the `text` value of each `token` event.
A `done` event completes the answer. An `error` event or a disconnect before
`done` means generation failed or was interrupted. Incomplete model responses
are excluded from the history and answer cache. Set `OLLAMA_URL` to the local
`/api/generate` endpoint. The defaults use an 8192-token requested context
and leave generation length to Ollama.

[Live inference workload and measurements](benchmarks/R6_R7.md)

## Retrieval benchmarks

[RBAC checks](benchmarks/R1.md) · [BM25 and MiniLM comparison](benchmarks/R2_R5.md)

## Docker Compose

Start the API, Redis and Ollama from the repository root with Docker Compose v2.
Generate a local signing key once and keep it private. The example exports it
for this shell. Changing it invalidates existing tokens.

```sh
export SECRET_KEY="$(openssl rand -hex 32)"
docker compose up --build -d --wait
docker compose exec ollama ollama pull "${OLLAMA_MODEL:-phi3:mini}"
```

The first model pull requires network access. The model volume persists across
restarts. The API listens at http://127.0.0.1:8000 and reads the local data folder
as a read-only mount. SQLite and logs use named volumes. Redis is private to the
Compose network and ephemeral, so restarting it clears quotas, history and cached
answers. The existing frontend runs separately. Stop with `docker compose down`.
The API health check verifies HTTP startup, not model availability.

## Request limits and audit records

Authenticated POST /chat calls share a per-account quota across conversations,
roles and workers using Redis. Defaults are `CHAT_LIMIT=10` and
`CHAT_WINDOW_SECONDS=60`. Excess requests receive 429 with Retry-After in
seconds. If Redis cannot check the quota, the endpoint returns 503 instead of
running unmetered inference. Accepted requests consume quota even if generation fails.

Each API request has an X-Request-ID response header. The corresponding record
in `logs/audit.jsonl` contains a UTC timestamp, endpoint, role, keyed user
pseudonym, retrieved chunk IDs, response status, stream outcome and elapsed time.
Check the outcome for failures after SSE headers were sent. The rotating local log
retains up to five backups. Restrict access because document paths can be sensitive.

[Quota benchmark, coverage and CI](benchmarks/R8_R9.md)
