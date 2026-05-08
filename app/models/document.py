# from beanie import Document, Indexed
# from pydantic import Field
# from datetime import datetime
# from typing import Optional, Dict, Any
# from enum import Enum



# class DocumentMetadata(Document):
#     document_id: str = Indexed(unique=True)  
#     user_id: str = Indexed(index_type="text")
#     tenant_id: str = Indexed(index_type="text")
#     extracted_content: Optional[str] = None
#     original_filename: str  
#     file_extension: str  
#     content_type: str  
#     file_size: int  
#     blob_path: str  
#     uploaded_at: datetime = Field(default_factory=datetime.utcnow)
#     deleted_at: Optional[datetime] = None

#     embedding_status: str = Field(
#         default=EmbeddingStatus.PENDING,
#         description="PENDING | PROCESSING | COMPLETED | FAILED",
#     )
#     embedding_error: Optional[str] = Field(
#         default=None,
#         description="Last error message if embedding_status == FAILED",
#     )
#     embeddings_generated_at: Optional[datetime] = Field(
#         default=None,
#         description="Timestamp when embeddings were successfully stored",
#     )  
    
#     class Settings:
#         name = "document_metadata"
#         indexes = [
#             [("tenant_id", 1), ("user_id", 1), ("uploaded_at", -1)],
#             [("document_id", 1)],
#             [("tenant_id", 1), ("user_id", 1), ("original_filename", "text")],
#             [("tenant_id", 1), ("user_id", 1)],
#             [("tenant_id", 1), ("user_id", 1), ("file_extension", 1)],
#             [("deleted_at", 1)],
#             [("embedding_status", 1)],
#         ]

#     class Config:
#         json_schema_extra = {
#             "example": {
#                 "document_id": "550e8400-e29b-41d4-a716-446655440000",
#                 "user_id": "user_123",
#                 "tenant_id": "tenant_456",
#                 "extracted_content": "This is the extracted text content of the uploaded document.",
#                 "original_filename": "Employment Contract.pdf",
#                 "file_extension": ".pdf",
#                 "content_type": "application/pdf",
#                 "file_size": 1048576,
#                 "blob_path": "user_123/550e8400-e29b-41d4-a716-446655440000",
#                 "uploaded_at": "2024-01-15T10:30:00",
#                 "embedding_status": "PENDING",
#                 "embedding_error": None,
#                 "embeddings_generated_at": None,
#             }
#         }





 
from __future__ import annotations
 
from datetime import datetime
from enum import Enum
from typing import Optional
 
from beanie import Document, Indexed
from pydantic import Field
 
 
class EmbeddingStatus(str, Enum):
    """Lifecycle of the background embedding job for a document."""
    PENDING    = "PENDING"      # upload complete, task not yet picked up
    PROCESSING = "PROCESSING"   # worker has started
    COMPLETED  = "COMPLETED"    # stored in Azure AI Search
    FAILED     = "FAILED"       # all retries exhausted
 
 
class DocumentMetadata(Document):
    # ── Identity ──────────────────────────────────────────────────────────────
    document_id: str = Indexed(unique=True)
    user_id: str     = Indexed(index_type="text")
    tenant_id: str   = Indexed(index_type="text")
 
    # ── File metadata ─────────────────────────────────────────────────────────
    original_filename: str
    file_extension: str
    content_type: str
    file_size: int
    blob_path: str
 
    # ── Extracted text ────────────────────────────────────────────────────────
    extracted_content: Optional[str] = None
 
    # ── Timestamps ────────────────────────────────────────────────────────────
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    deleted_at:  Optional[datetime] = None
 
    # ── Embedding tracking ────────────────────────────────────────────────────
    embedding_status: EmbeddingStatus = Field(
        default=EmbeddingStatus.PENDING,
        description="Background embedding job lifecycle state.",
    )
    embedding_error: Optional[str] = Field(
        default=None,
        description="Last error message when embedding_status == FAILED. "
                    "Capped at 1 000 chars.",
    )
    embeddings_generated_at: Optional[datetime] = Field(
        default=None,
        description="UTC timestamp when embeddings were successfully persisted.",
    )
    # Cumulative retry counter — survives Celery retries and lets ops query
    # documents that exhausted all attempts.
    embedding_retry_count: int = Field(default=0)
 
    class Settings:
        name = "document_metadata"
        # Keep use_enum_values so EmbeddingStatus is serialised as a plain
        # string in MongoDB ("PENDING") rather than the enum wrapper.
        use_enum_values = True
        indexes = [
            [("tenant_id", 1), ("user_id", 1), ("uploaded_at", -1)],
            [("document_id", 1)],
            [("tenant_id", 1), ("user_id", 1), ("original_filename", "text")],
            [("tenant_id", 1), ("user_id", 1)],
            [("tenant_id", 1), ("user_id", 1), ("file_extension", 1)],
            [("deleted_at", 1)],
            # Ops queries: find FAILED / PENDING docs for reprocessing
            [("embedding_status", 1)],
            [("embedding_status", 1), ("uploaded_at", -1)],
        ]
 
    class Config:
        use_enum_values = True
        json_schema_extra = {
            "example": {
                "document_id":            "550e8400-e29b-41d4-a716-446655440000",
                "user_id":                "user_123",
                "tenant_id":              "tenant_456",
                "extracted_content":      "Extracted text …",
                "original_filename":      "Employment Contract.pdf",
                "file_extension":         ".pdf",
                "content_type":           "application/pdf",
                "file_size":              1_048_576,
                "blob_path":              "user_123/550e8400-e29b-41d4-a716-446655440000",
                "uploaded_at":            "2024-01-15T10:30:00Z",
                "embedding_status":       "PENDING",
                "embedding_error":        None,
                "embeddings_generated_at": None,
                "embedding_retry_count":  0,
            }
        }