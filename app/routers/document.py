import os
from fastapi import APIRouter, Query, HTTPException, UploadFile, File, Depends
from typing import Optional
import logging

from app.agents.DocumentUnderstandingAgent import DocumentUnderstandingAgent
from app.services.document_service import document_service
from app.schemas.document import (
    DocumentUploadResponse,
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentDownloadResponse
)
from app.middlewares.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/list", response_model=DocumentListResponse)
async def list_user_documents(
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    search: Optional[str] = Query(None, description="Search in filenames"),
    current_user: dict = Depends(get_current_user)
):
    try:
        user_id = current_user.get('id')
        tenant_id = current_user.get('tenant_id')

        skip = (page - 1) * limit

        result = await document_service.get_user_documents(
            user_id=user_id,
            tenant_id=tenant_id,
            skip=skip,
            limit=limit,
            search_query=search
        )

        total_pages = (result['total_count'] + limit - 1) // limit

        return DocumentListResponse(
            documents=result['documents'],
            total_count=result['total_count'],
            current_page=page,
            total_pages=total_pages
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list documents: {str(e)}")


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_user_document(
    file: UploadFile = File(..., description="Document file to upload"),
    current_user: dict = Depends(get_current_user)
):
    try:
        document_understanding_agent = DocumentUnderstandingAgent()

        allowed_extensions = {'.txt', '.pdf', '.docx', '.doc'}
        file_ext = os.path.splitext(file.filename)[1].lower()

        if file_ext not in allowed_extensions:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format. Allowed formats: {', '.join(allowed_extensions)}"
            )

        file_content = await file.read()

        if len(file_content) == 0:
            raise HTTPException(status_code=400, detail="File is empty")

        user_id = current_user.get('id')
        tenant_id = current_user.get('tenant_id')

        result = await document_service.upload_user_document(
            file_content=file_content,
            filename=file.filename,
            user_id=user_id,
            tenant_id=tenant_id,
            content_type=file.content_type,
            metadata={
                'original_filename': file.filename,
                'content_type': file.content_type,
                'uploaded_by': user_id
            }
        )

        return DocumentUploadResponse(**result)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload document: {str(e)}")


@router.delete("/{document_id}", response_model=DocumentDeleteResponse)
async def delete_user_document(
    document_id: str,
    current_user: dict = Depends(get_current_user)
):
    try:
        user_id = current_user.get('id')
        tenant_id = current_user.get('tenant_id')

        success = await document_service.delete_user_document(
            user_id=user_id,
            tenant_id=tenant_id,
            document_id=document_id,
        )

        if not success:
            raise HTTPException(status_code=404, detail="Document not found or already deleted")

        return DocumentDeleteResponse(
            message="Document deleted successfully",
            document_id=document_id,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete document: {str(e)}")


@router.get("/{document_id}/download", response_model=DocumentDownloadResponse)
async def get_download_url(
    document_id: str,
    expiry_hours: int = Query(24, ge=1, le=168, description="URL expiry in hours (max 7 days)"),
    current_user: dict = Depends(get_current_user)
):
    try:
        user_id = current_user.get('id')
        tenant_id = current_user.get('tenant_id')

        download_url = await document_service.get_download_url(
            user_id=user_id,
            tenant_id=tenant_id,
            document_id=document_id,
            expiry_hours=expiry_hours
        )

        if not download_url:
            raise HTTPException(status_code=404, detail="Document not found")

        metadata = await document_service.get_document_metadata(
            user_id=user_id,
            tenant_id=tenant_id,
            document_id=document_id
        )

        return DocumentDownloadResponse(
            filename=metadata['name'],
            download_url=download_url,
            expires_in_hours=expiry_hours
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate download URL: {str(e)}")