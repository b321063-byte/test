import os
from typing import Optional, Dict, Any
from enum import Enum
import tempfile
from pathlib import Path

from app.utils.pdfplumber_extractor import PDFPlumberExtractor
from app.utils.docling_extractor import DoclingExtractor


# ── Switch levers ─────────────────────────────────────────────────────────────
# Supporting doc upload  → change these two to switch libraries
#   PDF_EXTRACTOR  : "azure_di" | "pdfplumber" | "docling"
#   DOCX_EXTRACTOR : "python_docx" | "azure_di" | "docling" | "pdfplumber"
#
# Templates always use Docling (hardcoded below).

PDF_EXTRACTOR  = "azure_di"
DOCX_EXTRACTOR = "python_docx"
# ─────────────────────────────────────────────────────────────────────────────


class ExtractionMethod(str, Enum):
    PDFPLUMBER  = "pdfplumber"
    DOCLING     = "docling"
    AZURE_DI    = "azure_di"
    PYTHON_DOCX = "python_docx"


class ExtractionContext(str, Enum):
    DOCUMENT_UPLOAD = "document_upload"   # supporting docs
    TEMPLATE        = "template"          # always Docling
    EXISTING_DRAFT  = "existing_draft"    # always Docling


class ExtractionResult:
    def __init__(
        self,
        content: str,
        method_used: ExtractionMethod,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.content         = content
        self.method_used     = method_used
        self.metadata        = metadata or {}
        self.character_count = len(content)
        self.line_count      = len(content.splitlines())

    def __repr__(self) -> str:
        return (
            f"ExtractionResult(method={self.method_used}, "
            f"chars={self.character_count}, lines={self.line_count})"
        )


class DocumentExtractionService:

    def __init__(self):
        self.pdfplumber_extractor = PDFPlumberExtractor()
        self.docling_extractor    = DoclingExtractor()
        self._azure_di_extractor  = None   # lazy — avoids startup crash if env vars missing

    # ── Lazy Azure DI client ──────────────────────────────────────────────────

    @property
    def azure_di(self):
        if self._azure_di_extractor is None:
            from app.utils.azure_di_extractor import AzureDocumentIntelligenceExtractor
            self._azure_di_extractor = AzureDocumentIntelligenceExtractor()
        return self._azure_di_extractor

    # ── Public API ────────────────────────────────────────────────────────────

    def extract_from_file(
        self,
        file_path: str,
        context: ExtractionContext,
        force_method: Optional[ExtractionMethod] = None,
    ) -> ExtractionResult:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = Path(file_path).suffix.lower()

        if ext == ".pdf":
            method = force_method or self._pdf_method(context)
            return self._extract_pdf(file_path, method)

        elif ext in (".docx", ".doc"):
            method = force_method or self._docx_method(context)
            return self._extract_docx(file_path, method)

        elif ext == ".txt":
            return self._extract_txt(file_path)

        else:
            raise ValueError(f"Unsupported file format: {ext}")

    def extract_from_bytes(
        self,
        file_content: bytes,
        filename: str,
        context: ExtractionContext,
        force_method: Optional[ExtractionMethod] = None,
    ) -> ExtractionResult:
        ext = Path(filename).suffix.lower()

        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(file_content)
            tmp_path = tmp.name

        try:
            return self.extract_from_file(tmp_path, context, force_method)
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    # ── Method routing ────────────────────────────────────────────────────────

    def _pdf_method(self, context: ExtractionContext) -> ExtractionMethod:
        if context == ExtractionContext.DOCUMENT_UPLOAD:
            return ExtractionMethod(PDF_EXTRACTOR)
        # TEMPLATE / EXISTING_DRAFT → always Docling
        return ExtractionMethod.DOCLING

    def _docx_method(self, context: ExtractionContext) -> ExtractionMethod:
        if context == ExtractionContext.DOCUMENT_UPLOAD:
            return ExtractionMethod(DOCX_EXTRACTOR)
        # TEMPLATE / EXISTING_DRAFT → always Docling
        return ExtractionMethod.DOCLING

    # ── PDF extractors ────────────────────────────────────────────────────────

    def _extract_pdf(self, file_path: str, method: ExtractionMethod) -> ExtractionResult:

        if method == ExtractionMethod.AZURE_DI:
            print(f"[PDF] Azure DI: {file_path}")
            content  = self.azure_di.extract(file_path)
            metadata = {"extractor": "azure_di", "features": ["ocr", "tables", "layout"]}

        elif method == ExtractionMethod.PDFPLUMBER:
            print(f"[PDF] pdfplumber: {file_path}")
            content  = self.pdfplumber_extractor.extract(file_path)
            metadata = {"extractor": "pdfplumber", "features": ["tables", "basic_formatting"]}

        elif method == ExtractionMethod.DOCLING:
            print(f"[PDF] Docling: {file_path}")
            content  = self.docling_extractor.extract(file_path)
            metadata = {"extractor": "docling", "features": ["advanced_formatting", "fonts"]}

        else:
            raise ValueError(f"Unknown PDF extraction method: {method}")

        return ExtractionResult(content, method, metadata)

    # ── DOCX extractors ───────────────────────────────────────────────────────

    def _extract_docx(self, file_path: str, method: ExtractionMethod) -> ExtractionResult:

        if method == ExtractionMethod.PYTHON_DOCX:
            print(f"[DOCX] python-docx: {file_path}")
            content  = self.pdfplumber_extractor.extract_docx(file_path)
            metadata = {"extractor": "python_docx", "features": ["formatting", "tables", "headers_footers"]}

        elif method == ExtractionMethod.AZURE_DI:
            print(f"[DOCX] Azure DI: {file_path}")
            content  = self.azure_di.extract(file_path)
            metadata = {"extractor": "azure_di", "features": ["markdown", "tables", "layout"]}

        elif method == ExtractionMethod.DOCLING:
            print(f"[DOCX] Docling: {file_path}")
            content  = self.docling_extractor.extract(file_path)
            metadata = {"extractor": "docling", "features": ["advanced_formatting"]}

        elif method == ExtractionMethod.PDFPLUMBER:
            print(f"[DOCX] pdfplumber fallback: {file_path}")
            content  = self.pdfplumber_extractor.extract_docx(file_path)
            metadata = {"extractor": "pdfplumber", "features": ["basic_formatting"]}

        else:
            raise ValueError(f"Unknown DOCX extraction method: {method}")

        return ExtractionResult(content, method, metadata)

    # ── TXT ───────────────────────────────────────────────────────────────────

    def _extract_txt(self, file_path: str) -> ExtractionResult:
        print(f"[TXT] plain text: {file_path}")
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        return ExtractionResult(
            content,
            ExtractionMethod.PDFPLUMBER,
            {"extractor": "plain_text", "features": []}
        )

    # ── Stats ─────────────────────────────────────────────────────────────────

    def get_extraction_stats(self, result: ExtractionResult) -> Dict[str, Any]:
        lines = result.content.split("\n")
        return {
            "method_used":      result.method_used.value,
            "total_characters": result.character_count,
            "total_lines":      result.line_count,
            "non_empty_lines":  len([l for l in lines if l.strip()]),
            "markdown_headers": result.content.count("#"),
            "tables":           result.content.count("|"),
            "metadata":         result.metadata,
        }


extraction_service = DocumentExtractionService()