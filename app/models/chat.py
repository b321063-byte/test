from beanie import Document, Indexed
from pydantic import Field
from datetime import datetime
from typing import List, Dict, Any, Optional


class ChatHistory(Document):
    draft_id: str = Indexed(unique=True)        
    user_id: str = Indexed(index_type="text")
    tenant_id: str = Indexed(index_type="text")
    messages: List[Dict[str, Any]] = []
    message_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_active: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "chat_histories"
        indexes = [
            [("tenant_id", 1), ("user_id", 1), ("draft_id", 1)],
            [("tenant_id", 1), ("user_id", 1), ("last_active", -1)],
        ]