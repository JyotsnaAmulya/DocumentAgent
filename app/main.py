"""FastAPI application for Autonomous Document Agent."""

import logging
import os
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from app.agent import run_autonomous_agent
from app.schemas import AgentRequest, AgentResponse

# Configure structured logging for console output
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("autonomous_agent.main")

app = FastAPI(
    title="Autonomous Document Agent",
    description="Minimal, autonomous agent that plans, executes, and assembles structured Word documents.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["Health"])
def root_status() -> dict:
    """Service status and information."""
    return {
        "service": "Autonomous Document Agent",
        "status": "operational",
        "endpoints": {
            "POST /agent": "Generate a new document autonomously",
            "GET /download/{id}": "Download the generated .docx file",
        },
    }


@app.post(
    "/agent",
    response_model=AgentResponse,
    status_code=status.HTTP_200_OK,
    tags=["Agent"],
)
def create_document(request_body: AgentRequest) -> AgentResponse:
    """Autonomously plan, write sections with context, and build a Word document.

    Rejects empty or whitespace-only requests with 422 Unprocessable Entity.
    """
    logger.info("Received document generation request: '%s'", request_body.request[:80])
    try:
        response = run_autonomous_agent(request_body.request)
        return response
    except Exception as e:
        logger.error("Error executing autonomous agent run: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent execution encountered an unrecoverable failure: {str(e)}",
        )


@app.get(
    "/download/{id}",
    tags=["Download"],
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document": {}}},
        404: {"description": "Document not found"},
    },
)
def download_document(id: str) -> FileResponse:
    """Download the generated Word (.docx) document by request ID."""
    file_path = os.path.join("outputs", f"{id}.docx")
    if not os.path.exists(file_path):
        logger.warning("Download requested for non-existent document ID: %s", id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID '{id}' was not found.",
        )

    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{id}.docx",
    )


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=True)
