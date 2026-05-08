# """
# preview_router.py
# ─────────────────
# Secure server-side proxy for inline file preview.

# Two endpoints:

#   GET /preview/template?url=<sas_url>
#       • For templates (platform + user-uploaded).
#       • Validates the SAS URL belongs to our Azure container (SSRF guard).
#       • Requires auth.
#       • Streams the blob back with Content-Disposition: inline.

#   GET /preview/document/{document_id}
#       • For supporting documents.
#       • Looks up blob_path from DocumentMetadata (no URL ever leaves the server).
#       • Ownership check: only the document owner can preview.
#       • Streams the blob back with Content-Disposition: inline.

# Neither endpoint exposes raw Azure URLs or SAS tokens to the browser.
# """

# import os
# import logging
# from urllib.parse import urlparse

# import httpx
# from fastapi import APIRouter, Depends, HTTPException, Query
# from fastapi.responses import StreamingResponse

# from app.middlewares.auth import get_current_user
# from app.models.document import DocumentMetadata
# from app.services.azure_document_service import AzureDocumentService

# logger = logging.getLogger(__name__)

# router = APIRouter()


# # ── Config ────────────────────────────────────────────────────────────────────

# def _parse_account_name() -> str:
#     """Derive the storage account name from the connection string at import time."""
#     conn_str = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")
#     for segment in conn_str.split(";"):
#         if segment.startswith("AccountName="):
#             return segment.split("=", 1)[1]
#     return "marketplace1storage"   # safe fallback


# _AZURE_ACCOUNT_NAME = os.getenv("AZURE_ACCOUNT_NAME") or _parse_account_name()
# _ALLOWED_TEMPLATE_HOST = f"{_AZURE_ACCOUNT_NAME}.blob.core.windows.net"
# _ALLOWED_TEMPLATE_CONTAINER = "templates"
# _DOCS_CONTAINER = os.getenv("AZURE_BLOB_DOCS_CONTAINER", "docs")

# # Only these extensions can be streamed inline
# _INLINE_MIME: dict[str, str] = {
#     "pdf":  "application/pdf",
#     "txt":  "text/plain; charset=utf-8",
#     "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
#     "doc":  "application/msword",
# }


# # ── Helpers ───────────────────────────────────────────────────────────────────

# def _ext(name_or_path: str) -> str:
#     return os.path.splitext(name_or_path.split("?")[0])[-1].lstrip(".").lower()


# def _streaming_response(content: bytes, filename: str, mime: str) -> StreamingResponse:
#     return StreamingResponse(
#         content=iter([content]),
#         media_type=mime,
#         headers={
#             # 'inline' tells the browser to render, not download
#             "Content-Disposition": f'inline; filename="{filename}"',
#             "Content-Length": str(len(content)),
#             # Reuse for 5 min in the user's browser only
#             "Cache-Control": "private, max-age=300",
#             # Don't leak the internal SAS URL via Referer
#             "Referrer-Policy": "no-referrer",
#         },
#     )


# # ── Endpoint 1: Template preview (SAS URL proxy) ──────────────────────────────

# def _validate_template_sas_url(url: str) -> None:
#     """
#     SSRF guard — ensure the URL points only at our own Azure container.
#     Raises HTTPException(400) on any violation.
#     """
#     try:
#         parsed = urlparse(url)
#     except Exception:
#         raise HTTPException(status_code=400, detail="Malformed URL.")

#     if parsed.scheme != "https":
#         raise HTTPException(status_code=400, detail="Only HTTPS URLs are allowed.")

#     if parsed.netloc != _ALLOWED_TEMPLATE_HOST:
#         raise HTTPException(
#             status_code=400,
#             detail="URL does not point to the expected storage account.",
#         )

#     if not parsed.path.startswith(f"/{_ALLOWED_TEMPLATE_CONTAINER}/"):
#         raise HTTPException(
#             status_code=400,
#             detail="URL does not point to the expected container.",
#         )


# @router.get("/template")
# async def preview_template(
#     url: str = Query(..., description="SAS URL of the template blob"),
#     current_user: dict = Depends(get_current_user),
# ):
#     """
#     Proxy a template blob to the browser with Content-Disposition: inline.

#     Security:
#     - SSRF guard: URL must point to our own Azure container
#     - Auth required via get_current_user
#     - SAS token stays server-side, never forwarded to client
#     """
#     _validate_template_sas_url(url)

#     ext = _ext(url)
#     if ext not in _INLINE_MIME:
#         raise HTTPException(
#             status_code=415,
#             detail=f"Preview not supported for '.{ext}' files.",
#         )

#     try:
#         async with httpx.AsyncClient(timeout=30) as client:
#             resp = await client.get(url)
#     except httpx.RequestError as exc:
#         logger.error(f"Template proxy fetch error: {exc}")
#         raise HTTPException(status_code=502, detail="Failed to reach storage.")

#     if resp.status_code != 200:
#         raise HTTPException(
#             status_code=502,
#             detail=f"Storage returned {resp.status_code}.",
#         )

#     filename = os.path.basename(urlparse(url).path)
#     return _streaming_response(resp.content, filename, _INLINE_MIME[ext])


# # ── Endpoint 2: Document preview (ID-based, no URL in request) ────────────────

# _azure_docs = AzureDocumentService()


# @router.get("/document/{document_id}")
# async def preview_document(
#     document_id: str,
#     current_user: dict = Depends(get_current_user),
# ):
#     """
#     Stream a supporting document to the browser with Content-Disposition: inline.

#     Security:
#     - No Azure URL or SAS token is ever sent to or from the browser
#     - Ownership enforced: users can only preview their own documents
#     - blob_path is read from the DB, never supplied by the caller
#     - Returns 404 (not 403) to avoid leaking document existence to other users
#     """
#     user_id   = current_user.get("id")
#     tenant_id = current_user.get("tenant_id")

#     # ── 1. Ownership check via DB ─────────────────────────────────────────────
#     doc = await DocumentMetadata.find_one(
#         DocumentMetadata.document_id == document_id,
#         DocumentMetadata.user_id    == user_id,
#         DocumentMetadata.tenant_id  == tenant_id,
#     )

#     if not doc:
#         raise HTTPException(status_code=404, detail="Document not found.")

#     ext = doc.file_extension.lstrip(".").lower()
#     if ext not in _INLINE_MIME:
#         raise HTTPException(
#             status_code=415,
#             detail=f"Preview not supported for '.{ext}' files.",
#         )

#     # ── 2. Generate a minimal short-lived SAS URL server-side only ────────────
#     try:
#         sas_url = await _azure_docs.generate_sas_url(
#             container=_DOCS_CONTAINER,
#             blob_path=doc.blob_path,
#             expiry_hours=1,    # Minimal window — only used for this single request
#         )
#     except Exception as exc:
#         logger.error(f"SAS generation failed for {document_id}: {exc}")
#         raise HTTPException(status_code=502, detail="Could not access document storage.")

#     # ── 3. Fetch from Azure server-side ───────────────────────────────────────
#     try:
#         async with httpx.AsyncClient(timeout=30) as client:
#             resp = await client.get(sas_url)
#     except httpx.RequestError as exc:
#         logger.error(f"Document proxy fetch error for {document_id}: {exc}")
#         raise HTTPException(status_code=502, detail="Failed to reach storage.")

#     if resp.status_code != 200:
#         raise HTTPException(
#             status_code=502,
#             detail=f"Storage returned {resp.status_code}.",
#         )

#     return _streaming_response(
#         resp.content,
#         doc.original_filename,
#         _INLINE_MIME[ext],
#     )




# """
# preview_router.py
# ─────────────────
# Secure server-side proxy for inline file preview.

#   GET /preview/template?blob_path=user/petition/<uid>/file.pdf
#   GET /preview/document/{document_id}

# File type handling:
#   • PDF  → streamed as application/pdf       → browser renders inline
#   • TXT  → streamed as text/plain            → browser renders inline
#   • DOCX → converted to HTML via mammoth     → browser renders inline
#   • DOC  → converted to HTML via mammoth     → browser renders inline

# DOCX/DOC are never sent as raw binary to the browser — mammoth converts
# them server-side to clean HTML which is safe to render in a <div>.
# Neither endpoint exposes any Azure URL or SAS token to the browser.
# """

# import io
# import os
# import logging

# import httpx
# import mammoth
# from fastapi import APIRouter, Depends, HTTPException, Query
# from fastapi.responses import StreamingResponse, HTMLResponse

# from app.middlewares.auth import get_current_user
# from app.models.document import DocumentMetadata
# from app.services.azure_template_service import AzureTemplateService
# from app.services.azure_document_service import AzureDocumentService

# logger = logging.getLogger(__name__)

# router = APIRouter()

# # ── Config ────────────────────────────────────────────────────────────────────

# _TEMPLATES_CONTAINER = "templates"
# _DOCS_CONTAINER      = os.getenv("AZURE_BLOB_DOCS_CONTAINER", "docs")

# # PDF and TXT are streamed inline; DOCX/DOC are converted to HTML
# _STREAM_MIME: dict[str, str] = {
#     "pdf": "application/pdf",
#     "txt": "text/plain; charset=utf-8",
# }
# _DOCX_EXTS = {"docx", "doc"}
# _ALL_SUPPORTED = _STREAM_MIME.keys() | _DOCX_EXTS

# _azure_templates = AzureTemplateService()
# _azure_docs      = AzureDocumentService()


# # ── Helpers ───────────────────────────────────────────────────────────────────

# def _ext(filename: str) -> str:
#     return os.path.splitext(filename)[-1].lstrip(".").lower()


# def _validate_blob_path(blob_path: str) -> None:
#     """Path traversal guard — blob_path must be a safe relative path."""
#     if not blob_path:
#         raise HTTPException(status_code=400, detail="blob_path is required.")
#     if blob_path.startswith("/") or blob_path.startswith("\\"):
#         raise HTTPException(status_code=400, detail="blob_path must be relative.")
#     if ".." in blob_path.split("/"):
#         raise HTTPException(status_code=400, detail="Path traversal is not allowed.")


# def _stream_response(content: bytes, filename: str, mime: str) -> StreamingResponse:
#     return StreamingResponse(
#         content=iter([content]),
#         media_type=mime,
#         headers={
#             "Content-Disposition": f'inline; filename="{filename}"',
#             "Content-Length": str(len(content)),
#             "Cache-Control": "private, max-age=300",
#             "Referrer-Policy": "no-referrer",
#         },
#     )


# def _docx_to_html_response(content: bytes, filename: str) -> HTMLResponse:
#     """
#     Convert DOCX/DOC bytes to a self-contained HTML page using mammoth.
#     The result is a full HTML page with minimal styling so it renders
#     cleanly inside the frontend's preview <div>.
#     """
#     try:
#         result = mammoth.convert_to_html(io.BytesIO(content))
#         # Return only the HTML fragment (no <html>/<head>/<body> tags).
#         # The frontend wraps it in a styled container div.
#         fragment = result.value  # already a clean HTML fragment from mammoth

#         return HTMLResponse(
#             content=fragment,
#             headers={
#                 "Content-Disposition": f'inline; filename="{filename}.html"',
#                 "Cache-Control": "private, max-age=300",
#                 "Referrer-Policy": "no-referrer",
#             },
#         )
#     except Exception as exc:
#         logger.error(f"mammoth conversion failed for {filename}: {exc}")
#         raise HTTPException(
#             status_code=422,
#             detail="Failed to convert document for preview. Try downloading the file."
#         )


# async def _fetch_from_azure(sas_url: str, label: str) -> bytes:
#     """Fetch blob bytes from Azure via a server-side SAS URL."""
#     try:
#         async with httpx.AsyncClient(timeout=30) as client:
#             resp = await client.get(sas_url)
#     except httpx.RequestError as exc:
#         logger.error(f"{label} fetch error: {exc}")
#         raise HTTPException(status_code=502, detail="Failed to reach storage.")

#     if resp.status_code != 200:
#         raise HTTPException(
#             status_code=502,
#             detail=f"Storage returned {resp.status_code}.",
#         )
#     return resp.content


# def _build_preview_response(content: bytes, filename: str, ext: str):
#     """Route to the correct response type based on file extension."""
#     if ext in _DOCX_EXTS:
#         return _docx_to_html_response(content, filename)
#     return _stream_response(content, filename, _STREAM_MIME[ext])


# # ── Endpoint 1: Template preview ──────────────────────────────────────────────

# @router.get("/template")
# async def preview_template(
#     blob_path: str = Query(..., description="Relative blob path inside the templates container"),
#     current_user: dict = Depends(get_current_user),
# ):
#     """
#     Preview a template file inline.
#     - PDF/TXT: streamed with Content-Disposition: inline
#     - DOCX/DOC: converted to HTML via mammoth, no binary sent to browser
#     - Auth required, SAS generated server-side, never sent to browser
#     """
#     _validate_blob_path(blob_path)

#     filename = os.path.basename(blob_path)
#     ext = _ext(filename)

#     if ext not in _ALL_SUPPORTED:
#         raise HTTPException(
#             status_code=415,
#             detail=f"Preview not supported for '.{ext}' files.",
#         )

#     try:
#         sas_url = _azure_templates._generate_sas_url(blob_path)
#     except Exception as exc:
#         logger.error(f"Template SAS generation failed for {blob_path}: {exc}")
#         raise HTTPException(status_code=502, detail="Could not access template storage.")

#     content = await _fetch_from_azure(sas_url, f"template:{blob_path}")
#     return _build_preview_response(content, filename, ext)


# # ── Endpoint 2: Document preview ──────────────────────────────────────────────

# @router.get("/document/{document_id}")
# async def preview_document(
#     document_id: str,
#     current_user: dict = Depends(get_current_user),
# ):
#     """
#     Preview a supporting document inline.
#     - PDF/TXT: streamed with Content-Disposition: inline
#     - DOCX/DOC: converted to HTML via mammoth, no binary sent to browser
#     - Ownership enforced via DB lookup (user_id + tenant_id)
#     - Returns 404 (not 403) to avoid leaking document existence
#     - SAS generated server-side with 1-hour expiry, never sent to browser
#     """
#     user_id   = current_user.get("id")
#     tenant_id = current_user.get("tenant_id")

#     doc = await DocumentMetadata.find_one(
#         DocumentMetadata.document_id == document_id,
#         DocumentMetadata.user_id    == user_id,
#         DocumentMetadata.tenant_id  == tenant_id,
#     )
#     if not doc:
#         raise HTTPException(status_code=404, detail="Document not found.")

#     ext = doc.file_extension.lstrip(".").lower()
#     if ext not in _ALL_SUPPORTED:
#         raise HTTPException(
#             status_code=415,
#             detail=f"Preview not supported for '.{ext}' files.",
#         )

#     try:
#         sas_url = await _azure_docs.generate_sas_url(
#             container=_DOCS_CONTAINER,
#             blob_path=doc.blob_path,
#             expiry_hours=1,
#         )
#     except Exception as exc:
#         logger.error(f"Document SAS generation failed for {document_id}: {exc}")
#         raise HTTPException(status_code=502, detail="Could not access document storage.")

#     content = await _fetch_from_azure(sas_url, f"document:{document_id}")
#     return _build_preview_response(content, doc.original_filename, ext)






"""
preview_router.py
─────────────────
Secure server-side proxy for inline file preview.

  GET /preview/template?blob_path=user/petition/<uid>/file.pdf
  GET /preview/document/{document_id}

File type handling:
  • PDF      → streamed as application/pdf  → browser renders natively
  • TXT      → streamed as text/plain       → browser renders natively
  • DOCX/DOC → streamed as binary           → docx-preview renders client-side

Neither endpoint exposes any Azure URL or SAS token to the browser.
"""

import os
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.middlewares.auth import get_current_user
from app.models.document import DocumentMetadata
from app.services.azure_template_service import AzureTemplateService
from app.services.azure_document_service import AzureDocumentService

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Config ────────────────────────────────────────────────────────────────────

_TEMPLATES_CONTAINER = "templates"
_DOCS_CONTAINER      = os.getenv("AZURE_BLOB_DOCS_CONTAINER", "docs")

_MIME_TYPES: dict[str, str] = {
    "pdf":  "application/pdf",
    "txt":  "text/plain; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc":  "application/msword",
}

_ALL_SUPPORTED = set(_MIME_TYPES.keys())

_azure_templates = AzureTemplateService()
_azure_docs      = AzureDocumentService()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ext(filename: str) -> str:
    return os.path.splitext(filename)[-1].lstrip(".").lower()


def _validate_blob_path(blob_path: str) -> None:
    """Path traversal guard — blob_path must be a safe relative path."""
    if not blob_path:
        raise HTTPException(status_code=400, detail="blob_path is required.")
    if blob_path.startswith("/") or blob_path.startswith("\\"):
        raise HTTPException(status_code=400, detail="blob_path must be relative.")
    if ".." in blob_path.split("/"):
        raise HTTPException(status_code=400, detail="Path traversal is not allowed.")


def _stream_response(content: bytes, filename: str, mime: str) -> StreamingResponse:
    """
    Stream file bytes to the browser with Content-Disposition: inline.
    PDF/TXT  → browser renders natively.
    DOCX/DOC → raw bytes received by frontend; docx-preview renders client-side.
    """
    return StreamingResponse(
        content=iter([content]),
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Content-Length": str(len(content)),
            "Cache-Control": "private, max-age=300",
            "Referrer-Policy": "no-referrer",
        },
    )


async def _fetch_from_azure(sas_url: str, label: str) -> bytes:
    """Fetch blob bytes from Azure via a server-side SAS URL."""
    if not sas_url:
        logger.error(f"{label} SAS URL is None or empty")
        raise HTTPException(status_code=502, detail="Failed to access storage: invalid SAS URL.")
    
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(sas_url)
    except httpx.RequestError as exc:
        logger.error(f"{label} fetch error: {exc}")
        raise HTTPException(status_code=502, detail="Failed to reach storage.")

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Storage returned {resp.status_code}.",
        )
    return resp.content


# ── Endpoint 1: Template preview ──────────────────────────────────────────────

@router.get("/template")
async def preview_template(
    blob_path: str = Query(..., description="Relative blob path inside the templates container"),
    current_user: dict = Depends(get_current_user),
):
    """
    Preview a template file.

    Security:
    - Path traversal guard on blob_path
    - Auth required via get_current_user
    - SAS token generated server-side, never sent to browser
    """
    _validate_blob_path(blob_path)

    filename = os.path.basename(blob_path)
    ext = _ext(filename)

    if ext not in _ALL_SUPPORTED:
        raise HTTPException(
            status_code=415,
            detail=f"Preview not supported for '.{ext}' files.",
        )

    try:
        sas_url = _azure_templates._generate_sas_url(blob_path)
    except Exception as exc:
        logger.error(f"Template SAS generation failed for {blob_path}: {exc}")
        raise HTTPException(status_code=502, detail="Could not access template storage.")

    if not sas_url:
        logger.error(f"Template SAS generation returned None for {blob_path}")
        raise HTTPException(status_code=502, detail="Could not access template storage.")

    content = await _fetch_from_azure(sas_url, f"template:{blob_path}")
    return _stream_response(content, filename, _MIME_TYPES[ext])


# ── Endpoint 2: Document preview ──────────────────────────────────────────────

@router.get("/document/{document_id}")
async def preview_document(
    document_id: str,
    current_user: dict = Depends(get_current_user),
):
    """
    Preview a supporting document.

    Security:
    - No URL or path supplied by the caller — only document_id
    - Ownership enforced: user_id + tenant_id must match DB record
    - Returns 404 (not 403) to avoid leaking document existence
    - SAS token generated server-side with 1-hour expiry, never sent to browser
    """
    user_id   = current_user.get("id")
    tenant_id = current_user.get("tenant_id")

    doc = await DocumentMetadata.find_one(
        DocumentMetadata.document_id == document_id,
        DocumentMetadata.user_id    == user_id,
        DocumentMetadata.tenant_id  == tenant_id,
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    ext = doc.file_extension.lstrip(".").lower()
    if ext not in _ALL_SUPPORTED:
        raise HTTPException(
            status_code=415,
            detail=f"Preview not supported for '.{ext}' files.",
        )

    try:
        sas_url = await _azure_docs.generate_sas_url(
            container=_DOCS_CONTAINER,
            blob_path=doc.blob_path,
            expiry_hours=1,
        )
    except Exception as exc:
        logger.error(f"Document SAS generation failed for {document_id}: {exc}")
        raise HTTPException(status_code=502, detail="Could not access document storage.")

    if not sas_url:
        logger.error(f"Document SAS generation returned None for {document_id}")
        raise HTTPException(status_code=502, detail="Could not access document storage.")

    content = await _fetch_from_azure(sas_url, f"document:{document_id}")
    return _stream_response(content, doc.original_filename, _MIME_TYPES[ext])