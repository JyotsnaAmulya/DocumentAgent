"""Pydantic models and schemas for the Autonomous Document Agent."""

from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class AgentRequest(BaseModel):
    """Incoming user request for document generation."""

    request: str = Field(
        ...,
        description="User prompt or requirements for the autonomous document generation.",
    )

    @field_validator("request")
    @classmethod
    def validate_request_not_empty(cls, value: str) -> str:
        """Reject empty or whitespace-only user requests with 422."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Request prompt cannot be empty or solely whitespace.")
        return stripped


class PlanTaskItem(BaseModel):
    """A task generated as part of the document plan."""

    id: int
    task: str
    description: Optional[str] = ""
    status: str = "planned"


class PlanOutput(BaseModel):
    """The structured plan produced autonomously by the LLM."""

    document_type: str
    title: str
    assumptions: List[str] = Field(default_factory=list)
    tasks: List[PlanTaskItem] = Field(default_factory=list)
    summary: str


class TableData(BaseModel):
    """Structured table representation for a document section."""

    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)


class SectionContent(BaseModel):
    """Structured section written by the LLM."""

    heading: str
    paragraphs: List[str] = Field(default_factory=list)
    bullet_points: List[str] = Field(default_factory=list)
    table: Optional[TableData] = None


class ExecutedTask(BaseModel):
    """Task item with final execution status for the API response."""

    id: int
    task: str
    status: str  # "done" or "failed"


class AgentResponse(BaseModel):
    """Final API response returned by POST /agent."""

    request_id: str
    document_type: str
    title: str
    assumptions: List[str]
    plan: List[ExecutedTask]
    summary: str
    document_path: str
    warnings: List[str] = Field(default_factory=list)
