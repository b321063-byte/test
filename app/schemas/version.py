from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from app.schemas.draft import DraftContent, FormField


class VersionCreate(BaseModel):
    draft_id: str = Field(..., description="Draft identifier")
    content: DraftContent  
    draft_title: str
    active_fields: List[FormField] = []

    class Config:
        json_schema_extra = {
            "example": {
                "draft_id": "draft_123",
                "content": {
                    "html": "<p>Document content...</p>",
                    "tiptap_json": None,
                    "markdown": None,
                    "format_version": "1.0"
                },
                "draft_title": "Employment Agreement",
                "active_fields": [
                    {
                        "name": "place_of_execution",
                        "label": "Place of Execution",
                        "type": "text",
                        "placeholder": "Enter place",
                        "required": True,
                        "instanceId": "123456_abc",
                        "value": None,
                        "isUserAdded": False,
                        "isExtracted": False
                    }
                ]
            }
        }


class VersionResponse(BaseModel):
    id: str
    draft_id: str
    version_number: int
    content: DraftContent  
    active_fields: List[FormField] = []
    created_at: str
    draft_title: Optional[str] = None

    @classmethod
    def from_document(cls, doc):
        """Convert MongoDB document to response schema"""
        
        # Convert content dict to DraftContent model
        if isinstance(doc.content, dict):
            content = DraftContent(**doc.content)
        else:
            # Fallback for old string-based content
            content = DraftContent(
                html=str(doc.content),
                tiptap_json=None,
                markdown=None,
                format_version="1.0"
            )
        
        # Convert active_fields dicts to FormField models
        fields = [
            FormField(**f) if isinstance(f, dict) else f 
            for f in (doc.active_fields or [])
        ]
        
        return cls(
            id=str(doc.id),
            draft_id=doc.draft_id,
            version_number=doc.version_number,
            content=content,
            active_fields=fields,
            created_at=doc.created_at.isoformat(),
            draft_title=getattr(doc, 'draft_title', None)
        )

    class Config:
        json_schema_extra = {
            "example": {
                "id": "507f1f77bcf86cd799439011",
                "draft_id": "draft_123",
                "version_number": 5,
                "content": {
                    "html": "<p>Document content...</p>",
                    "tiptap_json": None,
                    "markdown": None,
                    "format_version": "1.0"
                },
                "active_fields": [],
                "created_at": "2024-01-15T10:30:00",
                "draft_title": "Employment Agreement"
            }
        }


class VersionListResponse(BaseModel):
    versions: List[VersionResponse]
    total_count: int
    current_page: int
    total_pages: int


class VersionCompareRequest(BaseModel):
    version1_id: str = Field(..., description="MongoDB ObjectId of first version")
    version2_id: str = Field(..., description="MongoDB ObjectId of second version")


class VersionCompareResponse(BaseModel):
    version1: VersionResponse
    version2: VersionResponse
    diff_summary: Dict[str, Any]


class DocumentStats(BaseModel):
    draft_id: str
    total_versions: int
    latest_version_number: int
    first_created: str
    last_modified: str
    average_content_length: int