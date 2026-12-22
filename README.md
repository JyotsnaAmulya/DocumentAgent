# Autonomous Document Agent

A minimal, clean, and robust autonomous agent in Python that plans, executes, and assembles polished Microsoft Word (`.docx`) documents from unstructured natural language requests.

---

## What It Does

When given a request via `POST /agent`:
1. **Plans**: Autonomously determines the document type, title, assumptions (resolving conflicting or ambiguous constraints), and an ordered list of tasks/sections.
2. **Executes**: Iterates through each task, passing previously generated sections as context to the LLM to guarantee document coherence.
3. **Assembles**: Renders the structured content (paragraphs, bullet points, and tables) into a Word (`.docx`) document using `python-docx`.
4. **Responds**: Returns a structured JSON response containing the request ID, plan, execution status, summary, and generated file path.

---

## Tech Stack

- **Python 3.11+**
- **FastAPI & Uvicorn**: High-performance asynchronous REST API
- **Pydantic v2**: Strict schema validation and data modeling
- **Groq API**: High-speed LLM inference with active models (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`)
- **python-docx**: Programmatic Word document generation
- **python-dotenv**: Environment configuration

---

## Project Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI endpoints (POST /agent, GET /download/{id})
│   ├── agent.py         # Autonomous pipeline: plan -> execute -> assemble
│   ├── llm.py           # Groq wrapper with retry, backoff, and JSON recovery
│   ├── docx_builder.py  # Structured Word document renderer
│   └── schemas.py       # Pydantic models for request, response, and sections
├── outputs/             # Generated .docx documents
├── .env.example         # Environment template
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Installation & Setup

### 1. Clone & Navigate
```bash
git clone <repo-url>
cd AutonomusAgent
```

### 2. Create Virtual Environment
```bash
py -3.12 -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment
Copy `.env.example` to `.env` and fill in your Groq API key:
```bash
cp .env.example .env
```
In `.env`:
```env
GROQ_API_KEY=gsk_your_api_key_here
GROQ_MODEL=openai/gpt-oss-120b
```

---

## Running the Server

Start the FastAPI server:
```bash
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```
The interactive Swagger API documentation will be available at:
`http://127.0.0.1:8000/docs`

---

## API Reference

### 1. `POST /agent`
Accepts a natural language request and autonomously creates the document.

**Request Body:**
```json
{
  "request": "Create a project plan for launching a food delivery mobile app over 6 months with a team of 8."
}
```

**Response (200 OK):**
```json
{
  "request_id": "a1b2c3d4e5",
  "document_type": "Project Plan",
  "title": "Food Delivery Mobile App 6-Month Launch Plan",
  "assumptions": [
    "Team of 8 comprises 1 PM, 4 engineers, 1 UI/UX designer, and 2 QA/DevOps specialists.",
    "Targeting an MVP release across iOS and Android platforms.",
    "Budget accommodates standard cloud hosting and third-party API costs."
  ],
  "plan": [
    {"id": 1, "task": "Project Overview and Scope", "status": "done"},
    {"id": 2, "task": "Team Roles and Resource Allocation", "status": "done"},
    {"id": 3, "task": "Phased 6-Month Timeline and Milestones", "status": "done"},
    {"id": 4, "task": "Technical Architecture and MVP Features", "status": "done"},
    {"id": 5, "task": "Risk Management and Quality Assurance", "status": "done"}
  ],
  "summary": "This project plan establishes a phased 6-month roadmap for developing and launching a food delivery mobile app with a dedicated 8-person team.",
  "document_path": "outputs/a1b2c3d4e5.docx",
  "warnings": []
}
```

**Validation Error (422 Unprocessable Entity):**
If `request` is empty or only whitespace:
```json
{
  "detail": [
    {
      "type": "value_error",
      "loc": ["body", "request"],
      "msg": "Value error, Request prompt cannot be empty or solely whitespace."
    }
  ]
}
```

### 2. `GET /download/{id}`
Downloads the generated `.docx` file by request ID.

Example:
`http://127.0.0.1:8000/download/a1b2c3d4e5`

---

## Engineering Improvement: Retry & Fallback Logic

Located in `app/llm.py`:
- **Exponential Backoff**: Transient errors (timeouts, rate limits, connection errors) are retried up to 3 times with exponentially increasing wait times (1s, 2s, 4s).
- **JSON Repair & Re-Prompt**: If an LLM returns invalid JSON or markdown code fences, fences are stripped first. If parsing still fails, the agent re-prompts the LLM once with the exact syntax error.
- **Fault-Tolerant Section Execution**: If an individual section generation fails permanently, it is marked `"status": "failed"`, a warning is appended to the response, and execution proceeds with remaining sections without crashing the run.
- **Model Fallback**: If the configured Groq model is decommissioned or unavailable on an account, the system automatically falls back through `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b`, logging each transition.
- **Logging**: All retry attempts and warnings are recorded using Python's standard `logging` module.
