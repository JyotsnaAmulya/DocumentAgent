"""Word (.docx) document builder using python-docx."""

import os
from typing import Any, Dict, List, Optional
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from app.schemas import SectionContent


def build_docx_document(
    request_id: str,
    title: str,
    document_type: str,
    assumptions: List[str],
    sections: List[Dict[str, Any]],
    output_dir: str = "outputs",
) -> str:
    """Build and save a structured Word (.docx) document.

    Renders:
    - Title and metadata banner
    - Assumptions section
    - Section Headings with paragraphs, bullet points, and tables
    - Fallback callouts for failed sections

    Args:
        request_id: Unique request identifier.
        title: Document title.
        document_type: Document classification.
        assumptions: List of assumptions made by the agent.
        sections: List of section dicts with keys 'heading', 'content' (SectionContent), 'status'.
        output_dir: Target output directory.

    Returns:
        Relative file path of the saved document.
    """
    os.makedirs(output_dir, exist_ok=True)
    file_path = os.path.join(output_dir, f"{request_id}.docx")

    doc = Document()

    # Set standard page margins (1 inch)
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Document Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(6)
    title_run = title_p.add_run(title)
    title_run.font.size = Pt(24)
    title_run.font.bold = True
    title_run.font.color.rgb = RGBColor(26, 54, 93)  # Deep Navy

    # Metadata subtitle
    subtitle_p = doc.add_paragraph()
    subtitle_p.paragraph_format.space_after = Pt(18)
    sub_run = subtitle_p.add_run(f"Document Type: {document_type}  |  Autonomous Generation ID: {request_id}")
    sub_run.font.size = Pt(10)
    sub_run.font.italic = True
    sub_run.font.color.rgb = RGBColor(113, 128, 150)

    # Divider line
    doc.add_heading("Assumptions & Strategic Context", level=1)
    if assumptions:
        for assumption in assumptions:
            doc.add_paragraph(assumption, style="List Bullet")
    else:
        doc.add_paragraph("No explicit assumptions required.", style="Normal")

    # Render each planned section
    for sec in sections:
        heading = sec.get("heading", "Untitled Section")
        status = sec.get("status", "done")
        content: Optional[SectionContent] = sec.get("content")

        doc.add_heading(heading, level=1)

        if status == "failed" or content is None:
            failed_p = doc.add_paragraph()
            failed_run = failed_p.add_run(
                "[Warning: Automated generation for this section failed due to API/Parsing issues. "
                "The agent logged the failure and proceeded with the remaining document sections.]"
            )
            failed_run.font.italic = True
            failed_run.font.color.rgb = RGBColor(197, 48, 48)  # Deep Red
            continue

        # Add paragraphs
        for para in content.paragraphs:
            if para.strip():
                p = doc.add_paragraph(para.strip())
                p.paragraph_format.space_after = Pt(6)

        # Add bullet points
        for bullet in content.bullet_points:
            if bullet.strip():
                doc.add_paragraph(bullet.strip(), style="List Bullet")

        # Add structured table if present
        if content.table and (content.table.headers or content.table.rows):
            headers = content.table.headers
            rows = content.table.rows
            num_cols = max(len(headers), max((len(r) for r in rows), default=0))
            num_rows = len(rows) + (1 if headers else 0)

            if num_cols > 0 and num_rows > 0:
                table = doc.add_table(rows=num_rows, cols=num_cols)
                table.style = "Table Grid"

                current_row_idx = 0
                if headers:
                    header_cells = table.rows[0].cells
                    for col_idx, header_text in enumerate(headers):
                        if col_idx < num_cols:
                            header_cells[col_idx].text = str(header_text)
                            for hp in header_cells[col_idx].paragraphs:
                                for run in hp.runs:
                                    run.font.bold = True
                    current_row_idx = 1

                for row_data in rows:
                    row_cells = table.rows[current_row_idx].cells
                    for col_idx, cell_value in enumerate(row_data):
                        if col_idx < num_cols:
                            row_cells[col_idx].text = str(cell_value)
                    current_row_idx += 1

                # Spacing paragraph after table
                spacer = doc.add_paragraph()
                spacer.paragraph_format.space_after = Pt(6)

    doc.save(file_path)
    return file_path.replace("\\", "/")
