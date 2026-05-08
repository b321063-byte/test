from beanie import Document, Indexed
from pydantic import Field
from datetime import datetime
from typing import Optional


class TemplateCache(Document):
    template_id: str = Indexed(unique=True)
    blob_path: str = Indexed(unique=True)
    extracted_content: str
    category: Optional[str] = None
    subcategory: Optional[str] = None
    jurisdiction: Optional[str] = None
    user_id: Optional[str] = Indexed(index_type="text")
    tenant_id: Optional[str] = Indexed(index_type="text")
    original_filename: str
    file_extension: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_accessed: datetime = Field(default_factory=datetime.utcnow)
    
    class Settings:
        name = "template_cache"
        indexes = [
            [("template_id", 1)],
            [("blob_path", 1)],
            [("tenant_id", 1), ("user_id", 1)],
            [("tenant_id", 1), ("user_id", 1), ("category", 1)],
            [("tenant_id", 1), ("user_id", 1), ("jurisdiction", 1), ("category", 1)],
            [("category", 1)],
            [("last_accessed", 1)],
        ]
    
    