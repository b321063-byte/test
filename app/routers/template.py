# from fastapi import APIRouter, Query, HTTPException, UploadFile, File, Depends
# from typing import List, Optional
# import os
# from app.services.template_service import template_manager
# from app.schemas.template import TemplateMetadata, TemplateUploadResponse, TemplateDeleteResponse
# from app.middlewares.auth import get_current_user  

# router = APIRouter()


# @router.get("/platform", response_model=List[TemplateMetadata])
# async def get_platform_templates(
#     category: str = Query(..., description="Template category (deed, affidavit, etc.)")
# ):
   
#     templates = await template_manager.get_templates(
#         category=category,
#         user_id=None,  # No user_id for platform templates
#         include_platform=True
#     )

#     if not templates:
#         raise HTTPException(
#             status_code=404, 
#             detail=f"No platform templates found for category: {category}"
#         )

#     return templates


# @router.get("/user", response_model=List[TemplateMetadata])
# async def get_user_templates(
#     category: str = Query(..., description="Template category (deed, affidavit, etc.)"),
#     current_user: dict = Depends(get_current_user)
# ):
#     user_id = current_user.get('id')
    
#     templates = await template_manager.get_templates(
#         category=category,
#         user_id=user_id,
#         include_platform=False  # Only user templates
#     )

#     return templates


# @router.post("/upload", response_model=TemplateUploadResponse)
# async def upload_user_template(
#     file: UploadFile = File(..., description="Template file to upload"),
#     category: str = Query(..., description="Template category (deed, affidavit, etc.)"),
#     current_user: dict = Depends(get_current_user)
# ):
#     # Validate file extension
#     allowed_extensions = {'.txt', '.pdf', '.docx', '.doc'}
#     file_ext = os.path.splitext(file.filename)[1].lower()
    
#     if file_ext not in allowed_extensions:
#         raise HTTPException(
#             status_code=400,
#             detail=f"Unsupported file format. Allowed formats: {', '.join(allowed_extensions)}"
#         )
    
#     # Read file content
#     file_content = await file.read()
    
#     # max_size = 10 * 1024 * 1024  # 10MB
#     # if len(file_content) > max_size:
#     #     raise HTTPException(
#     #         status_code=400,
#     #         detail="File size exceeds 10MB limit"
#     #     )
    
#     # Validate file is not empty
#     if len(file_content) == 0:
#         raise HTTPException(
#             status_code=400,
#             detail="File is empty"
#         )
    
#     try:
#         user_id = current_user.get('id')
#         tenant_id = current_user.get('tenant_id')
        
#         # Upload template
#         result = await template_manager.upload_user_template(
#             file_content=file_content,
#             filename=file.filename,
#             category=category,
#             user_id=user_id,
#             tenant_id=tenant_id,
#             metadata={
#                 'original_filename': file.filename,
#                 'content_type': file.content_type,
#                 'uploaded_by': user_id,
#                 'category': category
#             }
#         )
        
#         return result
    
#     except Exception as e:
#         raise HTTPException(
#             status_code=500,
#             detail=f"Failed to upload template: {str(e)}"
#         )


# @router.delete("/delete", response_model=TemplateDeleteResponse)
# async def delete_user_template(
#     category: str = Query(..., description="Template category"),
#     filename: str = Query(..., description="Template filename to delete"),
#     current_user: dict = Depends(get_current_user)
# ):
#     user_id = current_user.get('id')
    
#     try:
#         success = await template_manager.delete_user_template(
#             category=category,
#             user_id=user_id,
#             filename=filename
#         )
        
#         if not success:
#             raise HTTPException(
#                 status_code=404,
#                 detail="Template not found or already deleted"
#             )
        
#         return TemplateDeleteResponse(
#             message="Template deleted successfully",
#             category=category,
#             filename=filename
#         )
    
#     except HTTPException:
#         raise
#     except Exception as e:
#         raise HTTPException(
#             status_code=500,
#             detail=f"Failed to delete template: {str(e)}"
#         )








from fastapi import APIRouter, Query, HTTPException, UploadFile, File, Depends
from typing import List, Optional
import os
from app.services.template_service import template_manager
from app.schemas.template import TemplateMetadata, TemplateUploadResponse, TemplateDeleteResponse
from app.middlewares.auth import get_current_user

router = APIRouter()

SUPPORTED_JURISDICTIONS = {"india", "australia"}


def _validate_jurisdiction(jurisdiction: str) -> str:
    j = jurisdiction.lower()
    if j not in SUPPORTED_JURISDICTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported jurisdiction '{jurisdiction}'. Allowed: {', '.join(sorted(SUPPORTED_JURISDICTIONS))}"
        )
    return j


# ── Platform templates (no jurisdiction — correct blob account is pre-wired) ──

@router.get("/platform", response_model=List[TemplateMetadata])
async def get_platform_templates(
    category: str = Query(..., description="Template category (deed, affidavit, etc.)"),
    subcategory: Optional[str] = Query(None, description="Template subcategory (sale, gift, etc.)"),
    jurisdiction: str = Query(..., description="Legal jurisdiction (india, australia)")
):
    templates = await template_manager.get_platform_templates(
        category=category,
        subcategory=subcategory,
        jurisdiction=jurisdiction
    )

    if not templates:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No platform templates found for category='{category}'"
                + (f", subcategory='{subcategory}'" if subcategory else "")
            )
        )

    return templates


# ── User templates (jurisdiction required) ──

@router.get("/user", response_model=List[TemplateMetadata])
async def get_user_templates(
    jurisdiction: str = Query(..., description="Legal jurisdiction (india, australia)"),
    category: str = Query(..., description="Template category (deed, affidavit, etc.)"),
    subcategory: Optional[str] = Query(None, description="Template subcategory (sale, gift, etc.)"),
    current_user: dict = Depends(get_current_user)
):
    jurisdiction = _validate_jurisdiction(jurisdiction)

    return await template_manager.get_user_templates(
        jurisdiction=jurisdiction,
        category=category,
        subcategory=subcategory,
        user_id=current_user.get("id"),
    )


@router.post("/upload", response_model=TemplateUploadResponse)
async def upload_user_template(
    file: UploadFile = File(..., description="Template file to upload"),
    jurisdiction: str = Query(..., description="Legal jurisdiction (india, australia)"),
    category: str = Query(..., description="Template category (deed, affidavit, etc.)"),
    subcategory: Optional[str] = Query(None, description="Template subcategory (sale, gift, etc.)"),
    current_user: dict = Depends(get_current_user)
):
    jurisdiction = _validate_jurisdiction(jurisdiction)

    allowed_extensions = {".txt", ".pdf", ".docx", ".doc"}
    file_ext = os.path.splitext(file.filename)[1].lower()

    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format. Allowed: {', '.join(allowed_extensions)}"
        )

    file_content = await file.read()

    if len(file_content) == 0:
        raise HTTPException(status_code=400, detail="File is empty")

    # max_size = 10 * 1024 * 1024  # 10MB
    # if len(file_content) > max_size:
    #     raise HTTPException(status_code=400, detail="File size exceeds 10MB limit")

    user_id = current_user.get("id")
    tenant_id = current_user.get("tenant_id")

    try:
        result = await template_manager.upload_user_template(
            file_content=file_content,
            filename=file.filename,
            jurisdiction=jurisdiction,
            category=category,
            subcategory=subcategory,
            user_id=user_id,
            tenant_id=tenant_id,
            metadata={
                "original_filename": file.filename,
                "content_type": file.content_type,
                "uploaded_by": user_id,
                "jurisdiction": jurisdiction,
                "category": category,
                "subcategory": subcategory,
            }
        )
        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload template: {str(e)}")


@router.delete("/delete", response_model=TemplateDeleteResponse)
async def delete_user_template(
    template_id: str = Query(..., description="Template ID to delete"),
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user.get("id")

    try:
        success = await template_manager.delete_user_template(
            template_id=template_id,
            user_id=user_id,
        )

        if not success:
            raise HTTPException(
                status_code=404,
                detail="Template not found or already deleted"
            )

        return TemplateDeleteResponse(
            message="Template deleted successfully",
            template_id=template_id,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete template: {str(e)}")