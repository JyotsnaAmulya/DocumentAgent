"""Autonomous Document Agent core logic: plan -> execute -> assemble -> respond."""

import logging
import uuid
from typing import Any, Dict, List
from app.docx_builder import build_docx_document
from app.llm import GroqClientWrapper, LLMGenerationError
from app.schemas import (
    AgentResponse,
    ExecutedTask,
    PlanOutput,
    PlanTaskItem,
    SectionContent,
    TableData,
)

logger = logging.getLogger("autonomous_agent.agent")


def run_autonomous_agent(user_request: str) -> AgentResponse:
    """Execute autonomous document generation lifecycle.

    1. PLANS: Prompts LLM to decide document type, title, assumptions, and tasks.
    2. EXECUTES: Loops through tasks, generating sections with coherent context.
    3. ASSEMBLES: Compiles Word (.docx) document via python-docx.
    4. RESPONDS: Returns structured summary, execution status, and file path.

    Args:
        user_request: Unstructured user instruction or prompt.

    Returns:
        AgentResponse containing metadata, plan status, and document path.
    """
    request_id = uuid.uuid4().hex[:10]
    llm_client = GroqClientWrapper()
    warnings: List[str] = []

    logger.info("Starting autonomous run %s for request: %s", request_id, user_request[:100])

    # ---------------------------------------------------------
    # 1. PLAN PHASE
    # ---------------------------------------------------------
    plan_system_prompt = (
        "You are an Autonomous Document Planning Agent. "
        "Analyze the user's prompt, resolve ambiguities, make strategic trade-offs, "
        "and decide the document type, title, key assumptions, and a sequence of 3 to 6 sections. "
        "Do not hardcode or rely on fixed templates. "
        "Return a JSON object strictly matching this schema:\n"
        "{\n"
        '  "document_type": "<e.g. Project Plan, Strategic Proposal, Whitepaper, Evaluation Report>",\n'
        '  "title": "<Professional document title>",\n'
        '  "assumptions": ["<Assumption 1 resolving constraints/ambiguity>", "<Assumption 2>"],\n'
        '  "tasks": [\n'
        '    {"id": 1, "task": "<Section Heading>", "description": "<What this section will cover>"},\n'
        '    {"id": 2, "task": "<Section Heading>", "description": "<What this section will cover>"}\n'
        "  ],\n"
        '  "summary": "<2-3 sentence executive summary of this plan>"\n'
        "}"
    )

    plan_user_prompt = f"User Request: {user_request}"

    logger.info("Generating autonomous document plan...")
    raw_plan_dict = llm_client.generate_json(
        messages=[{"role": "user", "content": plan_user_prompt}],
        system_prompt=plan_system_prompt,
    )

    # Validate and parse plan output
    tasks_raw = raw_plan_dict.get("tasks", [])
    parsed_tasks: List[PlanTaskItem] = []
    for idx, t in enumerate(tasks_raw, start=1):
        parsed_tasks.append(
            PlanTaskItem(
                id=t.get("id", idx),
                task=t.get("task", f"Section {idx}"),
                description=t.get("description", ""),
                status="planned",
            )
        )

    plan = PlanOutput(
        document_type=raw_plan_dict.get("document_type", "Business Document"),
        title=raw_plan_dict.get("title", "Autonomous Document Report"),
        assumptions=raw_plan_dict.get("assumptions", []),
        tasks=parsed_tasks,
        summary=raw_plan_dict.get("summary", "Document generated autonomously by AI agent."),
    )

    logger.info(
        "Plan generated: Title='%s', Type='%s', Tasks=%d",
        plan.title,
        plan.document_type,
        len(plan.tasks),
    )

    # ---------------------------------------------------------
    # 2. EXECUTE PHASE
    # ---------------------------------------------------------
    executed_tasks: List[ExecutedTask] = []
    rendered_sections: List[Dict[str, Any]] = []
    accumulated_context: List[str] = []

    for task_item in plan.tasks:
        logger.info("Executing Task %d: '%s'...", task_item.id, task_item.task)

        section_system_prompt = (
            "You are an expert business and technical document author. "
            f"You are writing a section for '{plan.title}' ({plan.document_type}).\n"
            f"Core Assumptions: {'; '.join(plan.assumptions)}\n"
            "Maintain coherence with previous sections. Do not repeat previous text, "
            "but expand logically upon what was already established.\n\n"
            "Return ONLY a JSON object with this structure:\n"
            "{\n"
            f'  "heading": "{task_item.task}",\n'
            '  "paragraphs": ["<Detailed, professional paragraph 1>", "<Paragraph 2>"],\n'
            '  "bullet_points": ["<Key action or metric 1>", "<Key action or metric 2>"],\n'
            '  "table": {\n'
            '    "headers": ["Column A", "Column B", "Column C"],\n'
            '    "rows": [["Val A1", "Val B1", "Val C1"], ["Val A2", "Val B2", "Val C2"]]\n'
            "  }\n"
            "}\n"
            "Note: If a table is not relevant, set 'table': null. Provide substantial, practical content."
        )

        context_snippet = (
            "\n".join(accumulated_context)
            if accumulated_context
            else "This is the initial section. No prior context."
        )

        section_user_prompt = (
            f"Task: {task_item.task}\n"
            f"Objective: {task_item.description}\n\n"
            f"Previously Completed Sections Context:\n{context_snippet}"
        )

        try:
            sec_dict = llm_client.generate_json(
                messages=[{"role": "user", "content": section_user_prompt}],
                system_prompt=section_system_prompt,
            )

            # Build TableData safely
            table_obj = None
            raw_table = sec_dict.get("table")
            if isinstance(raw_table, dict):
                headers = raw_table.get("headers", [])
                rows = raw_table.get("rows", [])
                if headers or rows:
                    table_obj = TableData(headers=headers, rows=rows)

            section_content = SectionContent(
                heading=sec_dict.get("heading", task_item.task),
                paragraphs=sec_dict.get("paragraphs", []),
                bullet_points=sec_dict.get("bullet_points", []),
                table=table_obj,
            )

            rendered_sections.append(
                {
                    "heading": section_content.heading,
                    "content": section_content,
                    "status": "done",
                }
            )
            executed_tasks.append(
                ExecutedTask(id=task_item.id, task=task_item.task, status="done")
            )

            # Update accumulated context for future sections
            para_preview = (
                section_content.paragraphs[0][:150]
                if section_content.paragraphs
                else "Section completed."
            )
            accumulated_context.append(
                f"- Section '{section_content.heading}': {para_preview}..."
            )
            logger.info("Task %d completed successfully.", task_item.id)

        except (LLMGenerationError, Exception) as err:
            logger.warning(
                "Task %d ('%s') failed during execution: %s. Continuing with remaining tasks.",
                task_item.id,
                task_item.task,
                err,
            )
            warnings.append(f"Task {task_item.id} ('{task_item.task}') failed: {str(err)}")
            rendered_sections.append(
                {
                    "heading": task_item.task,
                    "content": None,
                    "status": "failed",
                }
            )
            executed_tasks.append(
                ExecutedTask(id=task_item.id, task=task_item.task, status="failed")
            )

    # ---------------------------------------------------------
    # 3. ASSEMBLE PHASE
    # ---------------------------------------------------------
    logger.info("Assembling Word document (.docx) for %s...", request_id)
    doc_path = build_docx_document(
        request_id=request_id,
        title=plan.title,
        document_type=plan.document_type,
        assumptions=plan.assumptions,
        sections=rendered_sections,
    )

    # ---------------------------------------------------------
    # 4. RESPOND PHASE
    # ---------------------------------------------------------
    logger.info("Run %s finished. Returning response.", request_id)
    return AgentResponse(
        request_id=request_id,
        document_type=plan.document_type,
        title=plan.title,
        assumptions=plan.assumptions,
        plan=executed_tasks,
        summary=plan.summary,
        document_path=doc_path,
        warnings=warnings,
    )
