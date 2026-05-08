from beanie import Document, Indexed
from pydantic import Field
from datetime import datetime
from typing import List, Dict, Any, Optional


class DraftMetadata(Document):
    draft_id:              str      = Indexed(unique=True)
    draft_title:           str      = Indexed(index_type="text")
    template_id:           Optional[str]  = None
    created_at:            datetime = Field(default_factory=datetime.utcnow)
    last_modified:         datetime = Field(default_factory=datetime.utcnow)
    user_id:               str
    tenant_id:             str
    category:              str      = Field(..., description="Document category e.g. 'agreement_contract'")
    sub_category:          str      = Field(..., description="Document sub-category e.g. 'employment_agreement'")
    jurisdiction:          str      = Field(..., description="Primary jurisdiction e.g. 'India', 'Australia'")
    version_count:         int      = 0
    latest_version_number: int      = 0

    class Settings:
        name = "draft_metadata"
        indexes = [
            [("tenant_id", 1), ("user_id", 1), ("created_at", -1)],
            [("tenant_id", 1), ("user_id", 1), ("draft_title", "text")],
            [("tenant_id", 1), ("draft_id", 1)],
        ]


class DraftVersion(Document):
    draft_id:       str                  = Indexed()
    version_number: int
    content:        Dict[str, Any]
    active_fields:  List[Dict[str, Any]] = []
    created_at:     datetime             = Field(default_factory=datetime.utcnow)
    draft_title:    str
    user_id:        str
    tenant_id:      str

    class Settings:
        name = "draft_versions"
        indexes = [
            [("tenant_id", 1), ("user_id", 1), ("draft_id", 1), ("version_number", -1)],
            [("tenant_id", 1), ("user_id", 1), ("created_at", -1)],
            [("tenant_id", 1), ("user_id", 1), ("draft_title", "text")],
        ]