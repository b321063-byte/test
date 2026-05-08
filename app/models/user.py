from beanie import Document, Indexed
from pydantic import Field, EmailStr
from datetime import datetime
from typing import Optional


class User(Document):
    azure_oid: str = Indexed(unique=True)  
    email: EmailStr = Indexed(unique=True)
    name: str
    tenant_id: str = Indexed()  
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    draft_include:int=0
    draft_used:int=0
    draft_cycle_start: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_login: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "users"
        indexes = [
            [("azure_oid", 1)],
            [("email", 1)],
            [("tenant_id", 1), ("email", 1)],
            [("tenant_id", 1), ("draft_used", -1)],
        ]

    class Config:
        json_schema_extra = {
            "example": {
                "azure_oid":        "12345678-1234-1234-1234-123456789abc",
                "email":            "user@example.com",
                "name":             "John Doe",
                "tenant_id":        "87654321-4321-4321-4321-987654321abc",
                "first_name":       "John",
                "last_name":        "Doe",
                "draft_include":    30,
                "draft_used":       5,
                "draft_cycle_start":"2026-05-01T00:00:00",
                "created_at":       "2026-05-01T10:30:00",
                "last_login":       "2026-05-06T08:00:00",
            }
        }