from fastapi import APIRouter, HTTPException, Query, Depends

from app.services import version_service
from app.schemas.version import (
    VersionCreate,
    VersionResponse,
    VersionListResponse,
    VersionCompareRequest,
    VersionCompareResponse,
    DocumentStats,
)
from app.middlewares.auth import get_current_user
from app.middlewares.trial_guard import check_editing_allowed

router = APIRouter()


@router.post("/save", response_model=VersionResponse, status_code=201)
async def save_version(
    data: VersionCreate,
    # ↓ free trial users who hit the cap cannot create new versions
    current_user=Depends(check_editing_allowed),
):
    """Save a new version of a draft."""
    try:
        created_version = await version_service.create_version(
            data,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        return VersionResponse.from_document(created_version)
    except Exception as exc:
        import traceback; traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error saving version: {exc}")


@router.get("/list/{draft_id}", response_model=VersionListResponse)
async def list_versions(
    draft_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user=Depends(get_current_user),   # read-only — no editing guard needed
):
    """List all versions of a draft."""
    try:
        versions_list, total = await version_service.list_versions(
            draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
            page=page,
            limit=limit,
        )
        return VersionListResponse(
            versions=[VersionResponse.from_document(v) for v in versions_list],
            total_count=total,
            current_page=page,
            total_pages=(total + limit - 1) // limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error listing versions: {exc}")


@router.get("/get/{draft_id}/{version_number}", response_model=VersionResponse)
async def get_version(
    draft_id: str,
    version_number: int,
    current_user=Depends(get_current_user),   # read-only
):
    """Get a specific version by number."""
    try:
        version_doc = await version_service.get_version(
            draft_id, version_number,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not version_doc:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version_number} not found for draft {draft_id}",
            )
        return VersionResponse.from_document(version_doc)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error getting version: {exc}")


@router.get("/latest/{draft_id}", response_model=VersionResponse)
async def get_latest_version(
    draft_id: str,
    current_user=Depends(get_current_user),   # read-only
):
    """Get the latest version of a draft."""
    try:
        version_doc = await version_service.get_latest_version(
            draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not version_doc:
            raise HTTPException(
                status_code=404,
                detail=f"No versions found for draft {draft_id}",
            )
        return VersionResponse.from_document(version_doc)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error getting latest version: {exc}")


@router.post("/compare", response_model=VersionCompareResponse)
async def compare_versions(
    data: VersionCompareRequest,
    current_user=Depends(get_current_user),   # read-only
):
    """Compare two versions."""
    try:
        result = await version_service.compare_versions(
            data.version1_id, data.version2_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not result:
            raise HTTPException(status_code=404, detail="One or both versions not found")
        return VersionCompareResponse(
            version1=VersionResponse.from_document(result["version1"]),
            version2=VersionResponse.from_document(result["version2"]),
            diff_summary=result["diff_summary"],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error comparing versions: {exc}")


@router.get("/stats/{draft_id}", response_model=DocumentStats)
async def get_draft_stats(
    draft_id: str,
    current_user=Depends(get_current_user),   # read-only
):
    """Get statistics about a draft."""
    try:
        stats = await version_service.get_document_stats(
            draft_id, current_user["id"], current_user["tenant_id"]
        )
        if not stats:
            raise HTTPException(status_code=404, detail="No versions found for this draft")
        return DocumentStats(
            draft_id=draft_id,
            total_versions=stats["total_versions"],
            latest_version_number=stats["latest_version_number"],
            first_created=stats["first_created"],
            last_modified=stats["last_modified"],
            average_content_length=stats["average_content_length"],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error getting stats: {exc}")


@router.put("/update-content/{draft_id}/{version_number}")
async def update_version_content(
    draft_id: str,
    version_number: int,
    data: VersionCreate,
    # ↓ free trial users who hit the cap cannot save edits
    current_user=Depends(check_editing_allowed),
):
    """
    Overwrite a specific version's content in-place (Save, no new version).
    The frontend passes the version_number of whichever version is currently
    loaded in the editor — not necessarily the latest one.
    """
    try:
        updated = await version_service.update_version_content_by_number(
            draft_id=draft_id,
            version_number=version_number,
            content=data.content,
            active_fields=data.active_fields,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not updated:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version_number} not found for draft {draft_id}",
            )
        return {
            "success":        True,
            "message":        "Draft content saved",
            "draft_id":       draft_id,
            "version_number": updated.version_number,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error saving draft: {exc}")


@router.delete("/delete/{version_id}")
async def delete_version(
    version_id: str,
    current_user=Depends(get_current_user),
):
    """Delete a specific version."""
    try:
        success = await version_service.delete_version(
            version_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not success:
            raise HTTPException(status_code=404, detail="Version not found")
        return {"success": True, "message": "Version deleted successfully", "version_id": version_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error deleting version: {exc}")