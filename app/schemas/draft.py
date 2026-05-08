from re import sub
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any

class DraftContent(BaseModel):
    html: Optional[str] = None
    format_version: str = "1.0"
    last_modified: datetime = Field(default_factory=datetime.utcnow)

class FormField(BaseModel):
    name: str
    label: str
    type: str = "text"
    placeholder: Optional[str] = None
    required: bool = False
    instanceId: str
    value: Optional[str] = None
    isUserAdded: bool = False
    isExtracted: bool = False

class GenerateDraftRequest(BaseModel):
    template_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    user_instructions: Optional[str] = ""
    draft_title: Optional[str] = "Untitled Draft"
    

class FormFieldsResponse(BaseModel):
    draft_id: str
    draft_title: str
    fields: List[FormField]
    initial_draft: DraftContent
    field_values: Dict[str, Optional[str]]

class UpdateDraftRequest(BaseModel):
    draft_title: Optional[str] = None

class DraftMetadataSchema(BaseModel):
    draft_id: str
    draft_title: str
    created_at: datetime
    last_modified: datetime
    template_id: Optional[str] = None
    version_count: int
    latest_version_number: int

class DraftListResponse(BaseModel):
    drafts: List[DraftMetadataSchema]
    total_count: int
    current_page: int
    total_pages: int

class PromptSuggestionRequest(BaseModel):
    jurisdiction: str
    category: str
    template_id: Optional[str]= None
    document_ids: Optional[List[str]] = None

class PromptSuggestion(BaseModel):
    instruction: str  
    suggestion: str

class PromptSuggestionResponse(BaseModel):
    suggestions: List[PromptSuggestion]