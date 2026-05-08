import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status , Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app.middlewares.auth import get_current_user
from app.services.download_service import (
    DownloadFormat,
    convert_html_to_format,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# Request / Response schemas

class ConvertRequest(BaseModel):
    """Payload for /download/convert."""

    html_content: str = Field(
        ...,
        min_length=1,
        max_length=5_000_000,   # 5 MB of HTML should be more than enough
        description="Raw HTML string to convert.",
    )
    format: DownloadFormat = Field(
        DownloadFormat.PDF,
        description="Target format: pdf | docx | odt | txt | html",
    )
    filename: str = Field(
        "document",
        max_length=200,
        description="Base name for the downloaded file (no extension).",
    )
    font_family: str = Field(
        "Times New Roman, Times, serif",
        max_length=200,
        description="CSS font-family string injected into the HTML wrapper.",
    )

    @field_validator("filename")
    @classmethod
    def sanitize_filename(cls, v: str) -> str:
        # Remove path separators and null bytes
        return v.replace("/", "_").replace("\\", "_").replace("\x00", "").strip() or "document"

    @field_validator("html_content")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("html_content must not be blank.")
        return v


class FormatInfo(BaseModel):
    value: str
    label: str
    mime_type: str
    extension: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

# @router.get(
#     "/formats",
#     summary="List supported download formats",
#     response_model=list[FormatInfo],
# )
# async def list_formats() -> list[FormatInfo]:
#     from app.services.download_service import _FORMAT_META, SOFFICE_BIN

#     infos = []
#     for fmt, (_, ext, mime) in _FORMAT_META.items():
#         # Mark non-HTML formats as unavailable when LO is missing
#         available = fmt == DownloadFormat.HTML or SOFFICE_BIN is not None
#         if available:
#             infos.append(
#                 FormatInfo(
#                     value=fmt.value,
#                     label=fmt.value.upper(),
#                     mime_type=mime,
#                     extension=ext,
#                 )
#             )
#     return infos


@router.post(
    "/convert",
    summary="Convert HTML document to the requested format",
    responses={
        200: {"description": "Binary file stream"},
        400: {"description": "Invalid request"},
        422: {"description": "Validation error"},
        503: {"description": "LibreOffice unavailable"},
        504: {"description": "Conversion timed out"},
    },
    
)
async def convert_document(body: ConvertRequest,current_user=Depends(get_current_user)) -> Response:
    
    logger.info(
        "Convert request: format=%s filename=%r size=%d chars",
        body.format.value,
        body.filename,
        len(body.html_content),
    )

    try:
        file_bytes, output_filename, mime_type = await convert_html_to_format(
            html_content=body.html_content,
            fmt=body.format,
            filename=body.filename,
            font_family=body.font_family,
        )
    except EnvironmentError as exc:
        logger.warning("LibreOffice unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except TimeoutError as exc:
        logger.error("Conversion timed out: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Document conversion timed out. Try a smaller document.",
        )
    except RuntimeError as exc:
        logger.error("Conversion failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Conversion failed: {exc}",
        )
    except Exception as exc:
        logger.exception("Unexpected error during conversion")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during document conversion.",
        )

    return Response(
        content=file_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{output_filename}"',
            "Content-Length": str(len(file_bytes)),
            "X-Filename": output_filename,
        },
    )