# Enterprise IT Support Agentic RAG Copilot

A free-first Django + LangGraph starter implementing the architecture in the reference:
question router → internal retrieval → evidence grading → optional Tavily web fallback
→ final answer / fallback.

## 1. Requirements
- Python 3.10+
- Ollama installed and running
- Git (recommended)

## 2. Setup (Windows PowerShell)
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Install and start Ollama, then pull the two models:
```powershell
ollama pull llama3.2:3b
ollama pull nomic-embed-text
ollama serve
```
If Ollama is already running as a background service, you do not need to run `ollama serve` again.

## 3. Django setup
```powershell
python manage.py makemigrations documents chatbot
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/

## 4. API endpoints
All endpoints except registration require authentication.
- `POST /api/accounts/register/` — JSON: `username`, `email`, `password`
- `GET /api/accounts/me/` — current authenticated user
- `GET /api/documents/` — list your uploaded documents
- `POST /api/documents/` — multipart form with `file` (PDF/DOCX/TXT)
- `POST /api/chat/` — JSON: `{"question": "How do I reset my company VPN?"}`

For local API testing, use Django admin or Basic Auth in a REST client. Create a user first.
Example:
```powershell
curl.exe -u YOUR_USERNAME:YOUR_PASSWORD -X POST http://127.0.0.1:8000/api/chat/ `
  -H "Content-Type: application/json" `
  -d "{\"question\":\"Explain the VPN setup procedure\"}"
```

## 5. Optional Tavily web fallback
Create an API key at https://tavily.com/ and add it to `.env`:
```env
TAVILY_API_KEY=your_key_here
```
Without a key, the app still works: weak KB evidence triggers the safe fallback response.

## 6. Architecture mapping
- Router: `chatbot/ai_graph.py::router_node`
- Pinecone-equivalent local vector DB: ChromaDB in `documents/services.py`
- Retrieval: `retrieve_node`
- KB evidence grader: `grade_kb_node`
- Web search: `web_search_node`
- Web evidence grader: `grade_web_node`
- KB answer: `generate_kb_node`
- Web answer: `generate_web_node`
- Fallback: `fallback_node`

## 7. Important development notes
- This is the first runnable backend milestone, not a production-hardened deployment.
- It uses SQLite locally; PostgreSQL can be configured before deployment.
- Uploaded documents are currently indexed into one local Chroma collection. For a multi-tenant enterprise deployment, add tenant/document access filters and deletion/re-index workflows before real company data is used.
- Add rate limiting, file-size limits, malware scanning, audit logging, secret management, HTTPS, and stronger token authentication before production.
- Never commit `.env`, API keys, private company documents, or database files to Git.
