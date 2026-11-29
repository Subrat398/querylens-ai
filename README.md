# QueryLens AI — Self-Correcting Text-to-SQL Data Analyst

**QueryLens AI** lets non-technical users ask analytical questions in plain English against a SQLite database (or any uploaded CSV) and get **verified, zero-hallucination answers**, charts, and full execution observability powered by the **Google Gemini API**.

---

## Problem It Solves
1. **Business teams don't know SQL**, creating bottlenecks waiting for analysts.
2. **Naive LLM chatbots hallucinate numbers** and risk leaking raw rows if you paste spreadsheets into a prompt.

**QueryLens AI** sends **only the database schema** to Gemini, validates the generated SQL with read-only guardrails, executes it locally in SQLite read-only mode, auto-repairs SQL errors in a bounded retry loop, and summarizes only the real returned data.

---

## Architecture

```text
User Question
   │
   ▼
[1. Schema Extractor] ── DDL + low-cardinality column hints (no raw rows leaked)
   │
   ▼
[2. Gemini Structured Planner] ── Pydantic JSON Schema (SQLPlan)
   │
   ▼
[3. Defense-in-Depth Guardrails]
   ├── Static Validator: SELECT/WITH only, blocks DROP/DELETE/UPDATE/stacked ';'
   └── SQLite URI mode=ro: OS-level read-only connection
   │
   ├── (If SQL error) ──► [4. Self-Correction Loop (up to 2 retries)]
   │
   ▼
[5. Grounded Summary + Auto Chart + Observability Metrics]
```

---

## Local Setup

### Production SaaS Web App (FastAPI + Floating AI Copilot)
```bash
pip install -r requirements.txt
cp .env.example .env
# Add your GEMINI_API_KEY in .env
pytest
uvicorn server:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000

### Alternative Streamlit UI
```bash
streamlit run app.py
```

---

## Free Online Deployment (Streamlit Community Cloud)
1. Push this folder to a **public GitHub repository** (never commit `.env` or `.streamlit/secrets.toml`).
2. Go to [share.streamlit.io](https://share.streamlit.io) and click **New app**.
3. Select your repository, branch, and main file `app.py`.
4. Open **Advanced settings -> Secrets** and add:
   ```toml
   GEMINI_API_KEY = "your_gemini_api_key_here"
   ```
5. Click **Deploy** — you get a live public `https://...streamlit.app` URL in ~2 minutes.

---

## Interview Talking Points
- **Structured Outputs:** Uses Pydantic (`SQLPlan`) with Gemini's `response_format` JSON Schema so downstream parsing never breaks.
- **Schema Grounding:** Sends DDL + distinct low-cardinality filter hints (e.g., exact category names) instead of raw data.
- **Defense-in-Depth Safety:** Combines static SQL AST/regex checks with `sqlite3` `mode=ro` URI enforcement.
- **Self-Correction:** Bounded retry loop feeds exact SQLite errors back to Gemini to self-heal broken queries.
- **Groundedness & Observability:** Separates SQL execution (deterministic math) from LLM summarization, and tracks latency, retries, and tokens per request.
