from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any


class ChatBotRequest(BaseModel):
    user_query: Optional[str] = ""
    current_draft: str
    document_ids: Optional[List[str]] = None
    use_enhanced_search: Optional[bool] = False
    jurisdiction: Optional[str] = ""
    draft_id: str                                  


class ChatMessage(BaseModel):
    role: str                                      
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ChatHistoryResponse(BaseModel):
    draft_id: str
    messages: List[ChatMessage]
    message_count: int
    created_at: datetime
    last_active: datetime


class ChatBotResponse(BaseModel):
    type: str = "CHATBOT_RESPONSE"
    draft_id: str
    response: Dict[str, Any]