# Enterprise Incident Intelligence GraphRAG

An incident war-room demo with a FastAPI backend and a Vite, React, and Tailwind dashboard. It ships with synthetic service, deployment, runbook, and incident data so the operational UI works without connecting to production systems.

## AI providers

- Retrieval embeddings use Gemini when `GEMINI_API_KEY` is configured, with `gemini-embedding-001` as the default model. If no Gemini key is configured, the backend uses Hugging Face Inference API; its default model is `Qwen/Qwen3-Embedding-4B`, configurable with `HF_EMBEDDING_MODEL`.
- Answer generation uses the Azure OpenAI deployment configured in `backend/.env`.
- If Hugging Face inference is private or rate-limited, set `HUGGINGFACE_API_KEY` in `backend/.env`. Do not put provider keys in the frontend.
- The chat endpoint reports provider/configuration failures rather than returning an ungrounded or fabricated answer.

## Run locally

1. Use Python 3.10+ and Node.js 18+.
2. Install backend dependencies from `backend`:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app.main:app --reload
   ```

   The API is served at `http://localhost:8000`; interactive API documentation is at `http://localhost:8000/docs`. Keep provider credentials in the ignored `backend/.env` file.

3. In another terminal, install and start the dashboard:

   ```powershell
   cd frontend
   npm.cmd install
   npm.cmd run dev
   ```

   Open the Vite URL shown in the terminal. Override the API origin with `frontend/.env.local` using `VITE_API_BASE_URL=http://localhost:8000/api/v1` if needed.

## Implemented workflows

- Dashboard metrics, on-call roster, severity/service filters, live incident board, acknowledgements, and topology/blast-radius exploration.
- Multilingual GraphRAG chat with Hugging Face query/document embeddings, service-graph context, Azure OpenAI synthesis, and evidence citations.
- Incident timeline WebSocket stream and postmortem summary endpoint.
- Remediation proposal, approval, and rejection endpoints. Approved actions are explicitly simulated; no production webhook or infrastructure is invoked.

The graph and sample data are held in memory and reset when the backend restarts. The UI and API are demo-ready; Neo4j persistence, production telemetry connectors, and real remediation executors are not configured.

## Verify

```powershell
cd backend
python -m unittest discover -s tests
cd ..\frontend
npm.cmd run build
```
