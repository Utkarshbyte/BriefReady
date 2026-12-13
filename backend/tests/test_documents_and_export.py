import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fpdf import FPDF
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from app.db.database import Base, get_db
from app.main import app
from app.schemas.analysis import (
    LLMExtractionResult,
    LLMQuestionItem,
    LLMRequirementItem,
)
from app.services.document_parser import DocumentParseError, extract_text_from_upload


def _make_sample_pdf_bytes(lines: list[str]) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in lines:
        pdf.multi_cell(pdf.epw, 7, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _make_sample_docx_bytes(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    if table_rows:
        cols = len(table_rows[0])
        tbl = doc.add_table(rows=len(table_rows), cols=cols)
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                tbl.rows[r_idx].cells[c_idx].text = val
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class TestDocumentParser(unittest.TestCase):
    def test_extracts_markdown_and_normalizes_bom_and_newlines(self) -> None:
        raw = "\ufeff# Client Spec\r\n\r\n\r\nBuild an invoice portal with role-based access.\r\n".encode("utf-8")
        text, ftype = extract_text_from_upload("spec.md", raw)
        self.assertEqual(ftype, "md")
        self.assertEqual(text, "# Client Spec\n\nBuild an invoice portal with role-based access.")

    def test_extracts_docx_paragraphs_and_tables_in_order(self) -> None:
        docx_bytes = _make_sample_docx_bytes(
            paragraphs=["Client Portal Overview", "Need email and password login."],
            table_rows=[["Feature", "Priority"], ["CSV Export", "High"]],
        )
        text, ftype = extract_text_from_upload("client-spec.docx", docx_bytes)
        self.assertEqual(ftype, "docx")
        self.assertIn("Client Portal Overview", text)
        self.assertIn("Need email and password login.", text)
        self.assertIn("CSV Export | High", text)
        self.assertLess(text.index("Client Portal Overview"), text.index("CSV Export | High"))

    def test_extracts_pdf_text(self) -> None:
        pdf_bytes = _make_sample_pdf_bytes(
            [
                "Project Northstar Specification",
                "We need SSO login and a fast analytics dashboard.",
            ]
        )
        text, ftype = extract_text_from_upload("northstar.pdf", pdf_bytes)
        self.assertEqual(ftype, "pdf")
        self.assertIn("Project Northstar Specification", text)
        self.assertIn("SSO login", text)

    def test_rejects_unsupported_empty_and_corrupt_files(self) -> None:
        with self.assertRaises(DocumentParseError) as ctx_ext:
            extract_text_from_upload("payload.exe", b"hello world")
        self.assertEqual(ctx_ext.exception.code, "UNSUPPORTED_FILE_TYPE")

        with self.assertRaises(DocumentParseError) as ctx_empty:
            extract_text_from_upload("empty.md", b"   \n ")
        self.assertEqual(ctx_empty.exception.code, "EMPTY_DOCUMENT")

        with self.assertRaises(DocumentParseError) as ctx_corrupt:
            extract_text_from_upload("broken.pdf", b"not-a-valid-pdf")
        self.assertEqual(ctx_corrupt.exception.code, "PARSE_ERROR")


class TestDocumentUploadAndExportAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        Base.metadata.create_all(bind=self.engine)

        def override_get_db():
            db = SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

        reg_a = self.client.post(
            "/api/auth/register",
            json={"email": "owner-a@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg_a.status_code, 201, reg_a.text)
        self.headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

        reg_b = self.client.post(
            "/api/auth/register",
            json={"email": "other-b@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(reg_b.status_code, 201, reg_b.text)
        self.headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
        self.client.cookies.clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_auth_and_workspace_isolation_for_upload_and_export(self) -> None:
        docx_bytes = _make_sample_docx_bytes(["Build an inventory app with barcode scanning."])
        # Unauthenticated rejected
        self.assertEqual(
            self.client.post(
                "/api/documents/parse",
                files={"file": ("spec.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).status_code,
            401,
        )

        proj_a = self.client.post("/api/projects", json={"name": "Owner A Project"}, headers=self.headers_a).json()

        # Other user cannot upload or export
        self.assertEqual(
            self.client.post(
                f"/api/projects/{proj_a['id']}/versions/upload",
                files={"file": ("spec.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                headers=self.headers_b,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/api/projects/{proj_a['id']}/export?format=pdf",
                headers=self.headers_b,
            ).status_code,
            404,
        )

    def test_upload_parse_analyze_quote_offsets_and_export_all_formats(self) -> None:
        docx_bytes = _make_sample_docx_bytes(
            [
                "Project Horizon Scope",
                "We need email and password login plus a fast client dashboard.",
                "Launch timeline is to be decided after design signoff.",
            ]
        )

        # 1. Parse endpoint preview
        parse_res = self.client.post(
            "/api/documents/parse",
            files={
                "file": (
                    "horizon-spec.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=self.headers_a,
        )
        self.assertEqual(parse_res.status_code, 200, parse_res.text)
        parsed = parse_res.json()
        self.assertEqual(parsed["file_type"], "docx")
        self.assertIn("email and password login", parsed["extracted_text"])

        # 2. Direct upload creates immutable RequestVersion
        proj = self.client.post("/api/projects", json={"name": "Horizon App"}, headers=self.headers_a).json()
        ver_res = self.client.post(
            f"/api/projects/{proj['id']}/versions/upload",
            files={
                "file": (
                    "horizon-spec.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=self.headers_a,
        )
        self.assertEqual(ver_res.status_code, 200, ver_res.text)
        version = ver_res.json()
        self.assertEqual(version["version_number"], 1)
        self.assertEqual(version["original_text"], parsed["extracted_text"])

        # Exporting before analysis returns 404
        pre_export = self.client.get(
            f"/api/projects/{proj['id']}/export?format=pdf",
            headers=self.headers_a,
        )
        self.assertEqual(pre_export.status_code, 404)

        # 3. Analyze uploaded RequestVersion and verify quote offsets match 1:1
        mock_llm_output = LLMExtractionResult(
            project_name="Project Horizon",
            requirements=[
                LLMRequirementItem(
                    title="Email and password authentication",
                    category="feature",
                    status="confirmed",
                    source_quote="email and password login",
                    reason=None,
                ),
                LLMRequirementItem(
                    title="Fast client dashboard",
                    category="constraint",
                    status="unclear",
                    source_quote="fast client dashboard",
                    reason="Latency SLA not specified.",
                ),
                LLMRequirementItem(
                    title="Target launch date",
                    category="deadline",
                    status="missing",
                    source_quote=None,
                    reason="Launch timeline depends on design signoff.",
                ),
            ],
            questions=[
                LLMQuestionItem(
                    requirement_index=1,
                    question="What target load time (ms) should the dashboard meet?",
                    priority="medium",
                ),
                LLMQuestionItem(
                    requirement_index=2,
                    question="What is the target launch date after design signoff?",
                    priority="high",
                ),
            ],
        )

        with patch("app.services.analysis_service.GeminiProvider") as MockProvider:
            instance = MockProvider.return_value
            instance.last_used_model = "mock-gemini"
            instance.extract_requirements.return_value = mock_llm_output

            anl_res = self.client.post(
                f"/api/versions/{version['id']}/analyze",
                json={"force_reanalysis": False},
                headers=self.headers_a,
            )
            self.assertEqual(anl_res.status_code, 200, anl_res.text)
            anl_data = anl_res.json()

        req0 = anl_data["requirements"][0]
        self.assertTrue(req0["evidence_verified"])
        span0 = req0["evidence_spans"][0]
        self.assertEqual(
            version["original_text"][span0["start"] : span0["end"]],
            "email and password login",
        )

        # 4. Generate & edit finalized brief (including Unicode punctuation to test PDF safety)
        brf_res = self.client.post(
            f"/api/projects/{proj['id']}/brief",
            json={"version_id": version["id"]},
            headers=self.headers_a,
        )
        self.assertEqual(brf_res.status_code, 200, brf_res.text)
        brief_id = brf_res.json()["id"]

        custom_brief = (
            "# Finalized Scope — Project Horizon\n\n"
            "- **Auth**: Deliver “email and password login” in Phase 1.\n"
            "- **Next step**: Confirm SLA → lock sprint dates.\n"
        )
        patch_res = self.client.patch(
            f"/api/briefs/{brief_id}",
            json={"content": custom_brief},
            headers=self.headers_a,
        )
        self.assertEqual(patch_res.status_code, 200, patch_res.text)

        # 5. Export Markdown
        md_res = self.client.get(
            f"/api/projects/{proj['id']}/export?format=md&version_id={version['id']}",
            headers=self.headers_a,
        )
        self.assertEqual(md_res.status_code, 200, md_res.text)
        self.assertIn("text/markdown", md_res.headers["content-type"])
        self.assertIn("project-horizon-v1-brief.md", md_res.headers["content-disposition"])
        md_text = md_res.content.decode("utf-8")
        self.assertIn("Finalized Scope — Project Horizon", md_text)
        self.assertIn("## Verified Requirements Table", md_text)
        self.assertIn("REQ-001", md_text)
        self.assertIn("email and password login", md_text)
        self.assertIn("## Open Client Questions", md_text)
        self.assertIn("What is the target launch date after design signoff?", md_text)

        # 6. Export DOCX
        docx_res = self.client.get(
            f"/api/projects/{proj['id']}/export?format=docx&version_id={version['id']}",
            headers=self.headers_a,
        )
        self.assertEqual(docx_res.status_code, 200, docx_res.text)
        self.assertIn("wordprocessingml.document", docx_res.headers["content-type"])
        self.assertIn("project-horizon-v1-brief.docx", docx_res.headers["content-disposition"])
        exported_doc = Document(io.BytesIO(docx_res.content))
        all_docx_text = "\n".join(p.text for p in exported_doc.paragraphs)
        for tbl in exported_doc.tables:
            for row in tbl.rows:
                all_docx_text += "\n" + " ".join(c.text for c in row.cells)
        self.assertIn("Email and password authentication", all_docx_text)
        self.assertIn("What is the target launch date after design signoff?", all_docx_text)
        self.assertIn("Deliver “email and password login” in Phase 1.", all_docx_text)

        # 7. Export PDF
        pdf_res = self.client.get(
            f"/api/projects/{proj['id']}/export?format=pdf&version_id={version['id']}",
            headers=self.headers_a,
        )
        self.assertEqual(pdf_res.status_code, 200, pdf_res.text)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")
        self.assertIn("project-horizon-v1-brief.pdf", pdf_res.headers["content-disposition"])
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))
        pdf_reader = PdfReader(io.BytesIO(pdf_res.content))
        pdf_text = "\n".join((page.extract_text() or "") for page in pdf_reader.pages)
        normalized_pdf_text = " ".join(pdf_text.split())
        self.assertIn("Project Horizon", normalized_pdf_text)
        self.assertIn("CONFIRMED", pdf_text)
        self.assertIn("Email and password authentication", normalized_pdf_text)
        self.assertIn("What is the target launch date", normalized_pdf_text)


if __name__ == "__main__":
    unittest.main()
