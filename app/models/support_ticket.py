from beanie import Document, Indexed
from pydantic import Field, EmailStr
from datetime import datetime
from typing import Optional


class SupportTicket(Document):
    name: str
    email: EmailStr = Indexed()
    subject: str
    message: str
    user_azure_oid: Optional[str] = None   # populated when user is authenticated
    status: str = "open"                    # open | in_progress | resolved | closed
    created_at: datetime = Field(default_factory=datetime.utcnow)
    resolved_at: Optional[datetime] = None

    class Settings:
        name = "support_tickets"
        indexes = [
            [("email", 1)],
            [("status", 1)],
            [("created_at", -1)],
        ]

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Jane Smith",
                "email": "jane@lawfirm.com",
                "subject": "Cannot download DOCX",
                "message": "When I click Download I get a 500 error.",
                "status": "open",
                "created_at": "2026-05-06T10:00:00",
            }
        }