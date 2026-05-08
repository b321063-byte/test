# from pydantic import BaseModel
# from typing import Optional


# class TemplateMetadata(BaseModel):
#     name: str
#     blob_path: str          # replaces 'url' — relative path inside 'templates' container
#     category: str
#     source: str             # 'platform' | 'user'
#     user_id: Optional[str] = None

#     class Config:
#         # Allow population from dict keys
#         populate_by_name = True


# class TemplateUploadResponse(BaseModel):
#     blob_path: str          # replaces 'url'
#     filename: str
#     category: str


# class TemplateDeleteResponse(BaseModel):
#     message: str
#     category: str
#     filename: str




from pydantic import BaseModel
from typing import Optional


class TemplateMetadata(BaseModel):
    template_id: str        # stable opaque ID — SHA-256 of blob_path
    blob_path: str          # blob storage path for preview functionality
    name: str
    category: str
    subcategory: Optional[str] = None
    source: str             # 'platform' | 'user'
    user_id: Optional[str] = None
    jurisdiction: Optional[str] = None   # None for platform templates

    class Config:
        populate_by_name = True


class TemplateUploadResponse(BaseModel):
    template_id: str        # use this for all future references
    blob_path: str          # blob storage path for preview functionality
    filename: str
    jurisdiction: str
    category: str
    subcategory: Optional[str] = None


class TemplateDeleteResponse(BaseModel):
    message: str
    template_id: str