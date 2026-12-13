import io
import re
from datetime import datetime, timezone
from typing import Literal

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from fpdf import FPDF
from fpdf.fonts import FontFace

from app.schemas.analysis import AnalysisResponse, QuestionOut, RequirementOut

ExportFormat = Literal["pdf", "docx", "md"]

_PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}


def build_export_filename(project_name: str, version_number: int, fmt: ExportFormat) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (project_name or "").lower()).strip("-") or "brief"
    return f"{slug}-v{version_number}-brief.{fmt}"


def _sorted_questions(questions: list[QuestionOut]) -> list[QuestionOut]:
    return sorted(questions, key=lambda q: _PRIORITY_RANK.get(q.priority, 99))


def _format_evidence_summary(req: RequirementOut) -> str:
    decision_suffix = (
        f" | Decision: {req.decision_note.strip()}"
        if req.decision_note and req.decision_note.strip()
        else ""
    )

    if req.status == "out_of_scope":
        base = "Out of scope"
        reason_part = f" -- {req.reason}" if req.reason else ""
        return f"{base}{reason_part}{decision_suffix}"

    if req.status == "missing":
        base = "Missing from client request"
        return f"{base} -- {req.reason}{decision_suffix}" if req.reason else f"{base}{decision_suffix}"

    if req.evidence_verified and req.evidence_spans:
        span = req.evidence_spans[0]
        offset = f"[{span.start}:{span.end}]" if span.start is not None and span.end is not None else ""
        multi = " (multiple matches)" if any(s.multiple_matches for s in req.evidence_spans) else ""
        quote_part = f'"{req.source_quote}"' if req.source_quote else ""
        reason_part = f" | Note: {req.reason}" if req.reason else ""
        manual_part = " [Manually confirmed]" if req.manually_confirmed else ""
        return f"Verified {offset}{multi}{manual_part}: {quote_part}{reason_part}{decision_suffix}".strip()

    if req.manually_confirmed:
        quote_part = f' (unverified quote: "{req.source_quote}")' if req.source_quote else ""
        return f"Manually confirmed (not verbatim in source){quote_part}{decision_suffix}"

    if req.source_quote:
        reason_part = f" | {req.reason}" if req.reason else ""
        return f'Unverified quote: "{req.source_quote}"{reason_part}{decision_suffix}'

    return (req.reason or "No verbatim quote matched") + decision_suffix


def _format_question_text(q: QuestionOut) -> str:
    if q.answer and q.answer.strip():
        return f"{q.question} | Client answer: {q.answer.strip()}"
    return q.question


def _strip_inline_markdown(text: str) -> str:
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    cleaned = re.sub(r"\*(.+?)\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned


def _pdf_safe(text: str) -> str:
    replacements = {
        "\u201c": '"',
        "\u201d": '"',
        "\u2018": "'",
        "\u2019": "'",
        "\u2014": "--",
        "\u2013": "-",
        "\u2022": "*",
        "\u2026": "...",
        "\u2192": "->",
        "\u2190": "<-",
        "\u00b7": "|",
        "\u00a0": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def _md_cell(value: str) -> str:
    return " ".join(value.splitlines()).replace("|", "\\|").strip() or "-"


def export_brief_markdown(
    project_name: str,
    version_number: int,
    analysis: AnalysisResponse,
    brief_content: str,
    exported_at: datetime | None = None,
) -> bytes:
    """Render a client-ready Markdown document with brief, requirements table, and questions."""
    stamp = (exported_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    title = analysis.project_name or project_name
    questions = _sorted_questions(analysis.questions)
    verified_count = sum(1 for r in analysis.requirements if r.evidence_verified)

    lines: list[str] = [
        f"# {title} — Client Scope Brief",
        "",
        f"- **Version:** v{version_number} (`{analysis.version_id}`)",
        f"- **Analysis ID:** `{analysis.analysis_id}` ({analysis.status})",
        f"- **Readiness:** {analysis.readiness.upper()}",
        f"- **Exported:** {stamp}",
        (
            f"- **Summary:** {analysis.summary.confirmed} confirmed · "
            f"{analysis.summary.unclear} unclear · {analysis.summary.missing} missing · "
            f"{analysis.summary.out_of_scope} out of scope · {verified_count} verified quotes"
        ),
        "",
        "---",
        "",
        "## Finalized Brief",
        "",
        brief_content.strip(),
        "",
        "---",
        "",
        "## Verified Requirements Table",
        "",
        "| ID | Requirement | Category | Status | Evidence & Verification |",
        "| --- | --- | --- | --- | --- |",
    ]

    if analysis.requirements:
        for req in analysis.requirements:
            lines.append(
                f"| {_md_cell(req.id)} | {_md_cell(req.title)} | {_md_cell(req.category)} | "
                f"{_md_cell(req.status.replace('_', ' ').upper())} | {_md_cell(_format_evidence_summary(req))} |"
            )
    else:
        lines.append("| - | No requirements extracted yet. | - | - | - |")

    lines.extend(["", "---", "", "## Open Client Questions", ""])
    if questions:
        lines.extend(
            [
                "| ID | Priority | Requirement | Clarification Question |",
                "| --- | --- | --- | --- |",
            ]
        )
        for q in questions:
            lines.append(
                f"| {_md_cell(q.id)} | {_md_cell(q.priority.upper())} | "
                f"{_md_cell(q.requirement_id)} | {_md_cell(_format_question_text(q))} |"
            )
    else:
        lines.append("No open client questions for this version.")

    return ("\n".join(lines) + "\n").encode("utf-8")


def _set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _append_markdown_runs(paragraph, text: str, base_size: int = 10, color: RGBColor | None = None) -> None:
    tokens = re.split(r"(\*\*.*?\*\*|`[^`]+`)", text)
    for token in tokens:
        if not token:
            continue
        if token.startswith("**") and token.endswith("**") and len(token) > 4:
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`") and token.endswith("`") and len(token) > 2:
            run = paragraph.add_run(token[1:-1])
            run.font.name = "Consolas"
        else:
            run = paragraph.add_run(token.replace("*", ""))
        run.font.size = Pt(base_size)
        if color is not None:
            run.font.color.rgb = color


def export_brief_docx(
    project_name: str,
    version_number: int,
    analysis: AnalysisResponse,
    brief_content: str,
    exported_at: datetime | None = None,
) -> bytes:
    """Render a formatted Word (.docx) client brief, requirements table, and open questions."""
    stamp = (exported_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    title = analysis.project_name or project_name
    questions = _sorted_questions(analysis.questions)
    verified_count = sum(1 for r in analysis.requirements if r.evidence_verified)

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = RGBColor(0x1E, 0x24, 0x20)

    heading = doc.add_heading(title, level=0)
    heading.paragraph_format.space_after = Pt(2)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(0x18, 0x24, 0x1A)

    meta = doc.add_paragraph()
    meta.paragraph_format.space_after = Pt(10)
    meta_run = meta.add_run(
        f"Client Scope Brief  |  Version v{version_number} ({analysis.version_id})  |  "
        f"Readiness: {analysis.readiness.upper()}  |  Exported {stamp}"
    )
    meta_run.font.size = Pt(9.5)
    meta_run.font.color.rgb = RGBColor(0x55, 0x62, 0x58)

    # Summary cards row
    summary_cards = [
        ("CONFIRMED", str(analysis.summary.confirmed), "E8F5E9"),
        ("UNCLEAR", str(analysis.summary.unclear), "FFF4E0"),
        ("MISSING", str(analysis.summary.missing), "FDECEC"),
        ("VERIFIED QUOTES", str(verified_count), "EDF2FB"),
    ]
    if analysis.summary.out_of_scope > 0:
        summary_cards.insert(3, ("OUT OF SCOPE", str(analysis.summary.out_of_scope), "F0EEF6"))
    summary_table = doc.add_table(rows=1, cols=len(summary_cards))
    summary_table.autofit = False
    card_width = Inches(7.0 / len(summary_cards))
    for idx, (label, val, fill) in enumerate(summary_cards):
        cell = summary_table.rows[0].cells[idx]
        cell.width = card_width
        _set_cell_shading(cell, fill)
        _set_cell_margins(cell, top=90, bottom=90, left=120, right=120)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        r_lbl = p.add_run(f"{label}\n")
        r_lbl.bold = True
        r_lbl.font.size = Pt(8)
        r_lbl.font.color.rgb = RGBColor(0x4A, 0x54, 0x4D)
        r_val = p.add_run(val)
        r_val.bold = True
        r_val.font.size = Pt(14)
        r_val.font.color.rgb = RGBColor(0x14, 0x1B, 0x16)

    # Section 1: Finalized Brief
    sec1 = doc.add_heading("1. Finalized Brief", level=1)
    sec1.paragraph_format.space_before = Pt(14)
    sec1.paragraph_format.space_after = Pt(6)

    for raw_line in brief_content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("### "):
            p = doc.add_heading(_strip_inline_markdown(line[4:]), level=3)
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(2)
        elif line.startswith("## "):
            p = doc.add_heading(_strip_inline_markdown(line[3:]), level=2)
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(3)
        elif line.startswith("# "):
            p = doc.add_heading(_strip_inline_markdown(line[2:]), level=2)
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(4)
        elif line.startswith(("- ", "* ", "• ")):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
            _append_markdown_runs(p, line[2:].strip(), base_size=10)
        else:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            _append_markdown_runs(p, line, base_size=10)

    # Section 2: Verified Requirements Table
    sec2 = doc.add_heading("2. Verified Requirements Table", level=1)
    sec2.paragraph_format.space_before = Pt(14)
    sec2.paragraph_format.space_after = Pt(6)

    req_table = doc.add_table(rows=1, cols=5)
    req_table.style = "Table Grid"
    req_table.autofit = False
    req_widths = [Inches(0.8), Inches(1.7), Inches(0.95), Inches(0.85), Inches(2.7)]
    req_headers = ["ID", "Requirement", "Category", "Status", "Evidence & Verification"]

    for idx, heading_text in enumerate(req_headers):
        cell = req_table.rows[0].cells[idx]
        cell.width = req_widths[idx]
        _set_cell_shading(cell, "1E2923")
        _set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(heading_text)
        run.bold = True
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0xF2, 0xF5, 0xEE)

    if analysis.requirements:
        for r_idx, req in enumerate(analysis.requirements):
            row = req_table.add_row()
            values = [
                req.id,
                req.title,
                req.category.title(),
                req.status.replace("_", " ").upper(),
                _format_evidence_summary(req),
            ]
            row_fill = "F7F9F7" if r_idx % 2 == 1 else "FFFFFF"
            for c_idx, val in enumerate(values):
                cell = row.cells[c_idx]
                cell.width = req_widths[c_idx]
                _set_cell_shading(cell, row_fill)
                _set_cell_margins(cell)
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                run = p.add_run(val)
                run.font.size = Pt(9)
                if c_idx in (0, 3):
                    run.bold = True
    else:
        empty_row = req_table.add_row()
        empty_row.cells[0].merge(empty_row.cells[4])
        empty_row.cells[0].text = "No requirements extracted for this version."

    # Section 3: Open Client Questions
    sec3 = doc.add_heading("3. Open Client Questions", level=1)
    sec3.paragraph_format.space_before = Pt(14)
    sec3.paragraph_format.space_after = Pt(6)

    if questions:
        q_table = doc.add_table(rows=1, cols=4)
        q_table.style = "Table Grid"
        q_table.autofit = False
        q_widths = [Inches(0.75), Inches(0.85), Inches(0.95), Inches(4.45)]
        q_headers = ["ID", "Priority", "Req ID", "Clarification Question"]

        for idx, heading_text in enumerate(q_headers):
            cell = q_table.rows[0].cells[idx]
            cell.width = q_widths[idx]
            _set_cell_shading(cell, "1E2923")
            _set_cell_margins(cell)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(heading_text)
            run.bold = True
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0xF2, 0xF5, 0xEE)

        for q_idx, q in enumerate(questions):
            row = q_table.add_row()
            values = [q.id, q.priority.upper(), q.requirement_id, _format_question_text(q)]
            row_fill = "F7F9F7" if q_idx % 2 == 1 else "FFFFFF"
            for c_idx, val in enumerate(values):
                cell = row.cells[c_idx]
                cell.width = q_widths[c_idx]
                _set_cell_shading(cell, row_fill)
                _set_cell_margins(cell)
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                run = p.add_run(val)
                run.font.size = Pt(9)
                if c_idx in (0, 1):
                    run.bold = True
    else:
        p = doc.add_paragraph("No open client questions for this version.")
        p.paragraph_format.space_after = Pt(4)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class _BriefPDF(FPDF):
    def __init__(self, doc_title: str, version_number: int) -> None:
        super().__init__()
        self.doc_title = _pdf_safe(doc_title)
        self.version_number = version_number

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", size=8)
        self.set_text_color(110, 120, 112)
        self.cell(
            0,
            8,
            f"BriefReady  |  {self.doc_title} (v{self.version_number})  |  Page {self.page_no()} of {{nb}}",
            align="C",
        )


def export_brief_pdf(
    project_name: str,
    version_number: int,
    analysis: AnalysisResponse,
    brief_content: str,
    exported_at: datetime | None = None,
) -> bytes:
    """Render a formatted PDF client brief, verified requirements table, and open questions."""
    stamp = (exported_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    title = analysis.project_name or project_name
    questions = _sorted_questions(analysis.questions)
    verified_count = sum(1 for r in analysis.requirements if r.evidence_verified)

    pdf = _BriefPDF(title, version_number)
    pdf.alias_nb_pages()
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Header Banner
    pdf.set_fill_color(26, 32, 28)
    pdf.rect(15, 15, 180, 24, style="F")
    pdf.set_xy(20, 18)
    pdf.set_font("Helvetica", style="B", size=15)
    pdf.set_text_color(242, 245, 238)
    pdf.cell(170, 8, _pdf_safe(title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(20)
    pdf.set_font("Helvetica", size=9)
    pdf.set_text_color(217, 249, 157)
    pdf.cell(
        170,
        6,
        _pdf_safe(
            f"Client Scope Brief  |  Version v{version_number} ({analysis.version_id})  |  "
            f"Readiness: {analysis.readiness.upper()}  |  Exported {stamp}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Summary strip
    pdf.set_y(43)
    cards = [
        ("CONFIRMED", str(analysis.summary.confirmed), (232, 245, 233), (28, 94, 32)),
        ("UNCLEAR", str(analysis.summary.unclear), (255, 244, 224), (138, 90, 16)),
        ("MISSING", str(analysis.summary.missing), (253, 236, 236), (156, 43, 46)),
        ("VERIFIED QUOTES", str(verified_count), (237, 242, 251), (36, 72, 130)),
    ]
    if analysis.summary.out_of_scope > 0:
        cards.insert(3, ("OUT OF SCOPE", str(analysis.summary.out_of_scope), (240, 238, 246), (84, 56, 112)))
    gap = 2.66
    box_w = (180.0 - gap * (len(cards) - 1)) / len(cards)
    start_x = 15.0
    top_y = 43.0
    for idx, (lbl, val, bg, fg) in enumerate(cards):
        bx = start_x + idx * (box_w + gap)
        pdf.set_fill_color(*bg)
        pdf.set_draw_color(210, 218, 212)
        pdf.rect(bx, top_y, box_w, 16, style="DF")
        pdf.set_xy(bx + 3, top_y + 2)
        pdf.set_font("Helvetica", style="B", size=7)
        pdf.set_text_color(80, 90, 82)
        pdf.cell(box_w - 6, 4, lbl)
        pdf.set_xy(bx + 3, top_y + 7)
        pdf.set_font("Helvetica", style="B", size=12)
        pdf.set_text_color(*fg)
        pdf.cell(box_w - 6, 6, val)

    pdf.set_y(65)

    def section_heading(heading_text: str) -> None:
        if pdf.get_y() > 255:
            pdf.add_page()
        pdf.ln(3)
        pdf.set_font("Helvetica", style="B", size=12)
        pdf.set_text_color(24, 36, 26)
        pdf.cell(0, 7, _pdf_safe(heading_text), new_x="LMARGIN", new_y="NEXT")
        y = pdf.get_y()
        pdf.set_draw_color(205, 214, 207)
        pdf.line(15, y, 195, y)
        pdf.ln(3)

    def write_wrapped(font_style: str, size: float, text: str, line_h: float = 5.0) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", style=font_style, size=size)
        pdf.multi_cell(pdf.epw, line_h, _pdf_safe(text), new_x="LMARGIN", new_y="NEXT")

    # Section 1: Finalized Brief
    section_heading("1. Finalized Brief")
    pdf.set_text_color(34, 40, 36)
    for raw_line in brief_content.splitlines():
        line = raw_line.strip()
        if not line:
            pdf.ln(2)
            continue
        if line.startswith("# "):
            write_wrapped("B", 11, _strip_inline_markdown(line[2:]), line_h=5.5)
            pdf.ln(1)
        elif line.startswith(("## ", "### ")):
            prefix_len = 3 if line.startswith("## ") else 4
            pdf.set_text_color(38, 58, 42)
            write_wrapped("B", 10, _strip_inline_markdown(line[prefix_len:]), line_h=5.5)
            pdf.set_text_color(34, 40, 36)
        elif line.startswith(("- ", "* ", "• ")):
            bullet_text = "* " + _strip_inline_markdown(line[2:].strip())
            write_wrapped("", 9.5, bullet_text, line_h=5.0)
        else:
            write_wrapped("", 9.5, _strip_inline_markdown(line), line_h=5.0)

    # Section 2: Verified Requirements Table
    section_heading("2. Verified Requirements Table")
    headings_style = FontFace(emphasis="BOLD", color=(242, 245, 238), fill_color=(30, 41, 35), size_pt=8.5)
    body_style = FontFace(color=(30, 36, 32), size_pt=8)

    if analysis.requirements:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", size=8)
        with pdf.table(
            col_widths=(17, 42, 23, 25, 73),
            headings_style=headings_style,
            cell_fill_color=(247, 249, 247),
            cell_fill_mode="EVEN_ROWS",
            line_height=4.8,
            padding=2,
            borders_layout="ALL",
        ) as table:
            hdr = table.row()
            for col in ("ID", "Requirement", "Category", "Status", "Evidence & Verification"):
                hdr.cell(col)
            for req in analysis.requirements:
                row = table.row()
                row.cell(_pdf_safe(req.id), style=body_style)
                row.cell(_pdf_safe(req.title), style=body_style)
                row.cell(_pdf_safe(req.category.title()), style=body_style)
                row.cell(_pdf_safe(req.status.replace("_", " ").upper()), style=body_style)
                row.cell(_pdf_safe(_format_evidence_summary(req)), style=body_style)
    else:
        write_wrapped("", 9.5, "No requirements extracted for this version.")

    # Section 3: Open Client Questions
    section_heading("3. Open Client Questions")
    if questions:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", size=8.5)
        with pdf.table(
            col_widths=(18, 22, 24, 116),
            headings_style=headings_style,
            cell_fill_color=(247, 249, 247),
            cell_fill_mode="EVEN_ROWS",
            line_height=5,
            padding=2,
            borders_layout="ALL",
        ) as table:
            hdr = table.row()
            for col in ("ID", "Priority", "Req ID", "Clarification Question"):
                hdr.cell(col)
            for q in questions:
                row = table.row()
                row.cell(_pdf_safe(q.id), style=body_style)
                row.cell(_pdf_safe(q.priority.upper()), style=body_style)
                row.cell(_pdf_safe(q.requirement_id), style=body_style)
                row.cell(_pdf_safe(_format_question_text(q)), style=body_style)
    else:
        write_wrapped("", 9.5, "No open client questions for this version.")

    return bytes(pdf.output())
