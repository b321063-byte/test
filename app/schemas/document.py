from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class DocumentListItem(BaseModel):
    id: str
    name: str
    size: int
    created_at: str
    document_type: str


class DocumentListResponse(BaseModel):
    documents: List[DocumentListItem]
    total_count: int = Field(..., description="Total number of documents")
    current_page: int = Field(..., description="Current page number")
    total_pages: int = Field(..., description="Total number of pages")


class DocumentUploadResponse(BaseModel):
    id: str = Field(..., description="Document UUID")
    filename: str = Field(..., description="Original filename")
    text_content: Optional[str] = Field(None, description="Extracted text content")
    created_at: str = Field(..., description="Upload timestamp")


class DocumentDeleteResponse(BaseModel):
    message: str = Field(..., description="Success message")
    document_id: str = Field(..., description="Deleted document ID")


class DocumentDownloadResponse(BaseModel):
    filename: str = Field(..., description="Document filename")
    download_url: str = Field(..., description="Temporary SAS URL")
    expires_in_hours: int = Field(..., description="URL expiry time in hours")