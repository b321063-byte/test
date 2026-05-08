from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any
import uuid


class DocumentReviewRequest(BaseModel):
    draft_content: str
    document_ids: Optional[List[str]] = []
    input:str
    num_alternatives:Optional[int]= None