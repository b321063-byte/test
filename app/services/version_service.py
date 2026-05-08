from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
from beanie import PydanticObjectId
from difflib import SequenceMatcher

from app.models.draft import DraftVersion
from app.schemas.draft import DraftContent, FormField
from app.schemas.version import VersionCreate
from app.services.draft_service import draft_service
from bs4 import BeautifulSoup

async def create_version(data: VersionCreate, user_id: str, tenant_id: str) -> DraftVersion:

    latest = (
        await DraftVersion.find(
            DraftVersion.draft_id == data.draft_id,
            DraftVersion.user_id == user_id,
            DraftVersion.tenant_id == tenant_id
        )
        .sort([("version_number", -1)])
        .first_or_none()
    )

    new_version = 1 if not latest else latest.version_number + 1

    draft_title = data.draft_title
    if not draft_title:
        draft_meta = await draft_service.get_draft_metadata(
            data.draft_id, user_id, tenant_id
        )
        draft_title = draft_meta.draft_title if draft_meta else "Untitled Draft"

    content_dict = data.content.dict() if isinstance(data.content, DraftContent) else data.content
    
    fields_dict = [
        f.dict() if isinstance(f, FormField) else f 
        for f in data.active_fields
    ]

    version = DraftVersion(
        draft_id=data.draft_id,
        version_number=new_version,
        content=content_dict,  
        active_fields=fields_dict, 
        draft_title=draft_title,
        user_id=user_id,
        tenant_id=tenant_id
    )

    await version.insert()
    
    await draft_service.update_version_count(
        data.draft_id, new_version, user_id, tenant_id
    )
    
    return version


async def list_versions(
    draft_id: str,
    user_id: str,
    tenant_id: str, 
    page: int,
    limit: int,
) -> Tuple[List[DraftVersion], int]:
    
    query = {
        "draft_id": draft_id,
        "user_id": user_id,
        "tenant_id": tenant_id
    }

    total = await DraftVersion.find(query).count()

    versions = (
        await DraftVersion.find(query)
        .sort([("version_number", -1)])
        .skip((page - 1) * limit)
        .limit(limit)
        .to_list()
    )

    return versions, total


async def get_version(
    draft_id: str, 
    version_number: int,
    user_id: str,
    tenant_id: str  
) -> Optional[DraftVersion]:
    
    return await DraftVersion.find_one(
        DraftVersion.draft_id == draft_id,
        DraftVersion.version_number == version_number,
        DraftVersion.user_id == user_id,
        DraftVersion.tenant_id == tenant_id
    )


async def get_latest_version(
    draft_id: str,
    user_id: str,
    tenant_id: str 
) -> Optional[DraftVersion]:
    
    return (
        await DraftVersion.find(
            DraftVersion.draft_id == draft_id,
            DraftVersion.user_id == user_id,
            DraftVersion.tenant_id == tenant_id
        )
        .sort([("version_number", -1)])
        .first_or_none()
    )



async def get_document_stats(
    draft_id: str,
    user_id: str,
    tenant_id: str 
) -> Optional[Dict[str, Any]]:
    
    versions = await DraftVersion.find(
        DraftVersion.draft_id == draft_id,
        DraftVersion.user_id == user_id,
        DraftVersion.tenant_id == tenant_id
    ).to_list()
    
    if not versions:
        return None
    
    total_versions = len(versions)
    latest_version = max(v.version_number for v in versions)
    
    first_version = min(versions, key=lambda v: v.created_at)
    last_version = max(versions, key=lambda v: v.created_at)
    
    total_length = 0
    for v in versions:
        if isinstance(v.content, dict):
            content_str = v.content.get('html', '') or v.content.get('markdown', '')
        else:
            content_str = str(v.content)
        total_length += len(content_str)
    
    avg_length = total_length // total_versions if total_versions > 0 else 0
    
    return {
        "total_versions": total_versions,
        "latest_version_number": latest_version,
        "first_created": first_version.created_at.isoformat(),
        "last_modified": last_version.created_at.isoformat(),
        "average_content_length": avg_length
    }


 
# async def update_latest_version_content(
#     draft_id: str,
#     content,          # DraftContent | dict
#     active_fields,    # List[FormField | dict]
#     user_id: str,
#     tenant_id: str,
# ) -> Optional[DraftVersion]:
#     """
#     Overwrite the latest version's content and active_fields in-place.
#     Does NOT increment version_number or create a new document.
#     """
#     latest = (
#         await DraftVersion.find(
#             DraftVersion.draft_id == draft_id,
#             DraftVersion.user_id == user_id,
#             DraftVersion.tenant_id == tenant_id,
#         )
#         .sort([("version_number", -1)])
#         .first_or_none()
#     )
 
#     if not latest:
#         return None
 
#     latest.content = (
#         content.dict() if hasattr(content, "dict") else content
#     )
#     latest.active_fields = [
#         f.dict() if hasattr(f, "dict") else f for f in active_fields
#     ]
 
#     await latest.save()
 
#     # Touch last_modified on the parent draft metadata
#     await draft_service.touch_last_modified(draft_id, user_id, tenant_id)
 
#     return latest


async def update_version_content_by_number(
    draft_id: str,
    version_number: int,          # ← the version actually open in the editor
    content,                       # DraftContent | dict
    active_fields,                 # List[FormField | dict]
    user_id: str,
    tenant_id: str,
) -> Optional[DraftVersion]:
    """
    Overwrite a specific version's content in-place.
    Uses version_number (not sort order) so editing v2 never clobbers v3.
    """
    target = await DraftVersion.find_one(
        DraftVersion.draft_id    == draft_id,
        DraftVersion.version_number == version_number,
        DraftVersion.user_id     == user_id,
        DraftVersion.tenant_id   == tenant_id,
    )
 
    if not target:
        return None
 
    target.content = (
        content.dict() if hasattr(content, "dict") else content
    )
    target.active_fields = [
        f.dict() if hasattr(f, "dict") else f for f in active_fields
    ]
 
    await target.save()
    await draft_service.touch_last_modified(draft_id, user_id, tenant_id)
 
    return target
 


async def delete_version(
    version_id: str,
    user_id: str,
    tenant_id: str  
) -> bool:
    
    try:
        version = await DraftVersion.get(PydanticObjectId(version_id))
        if (not version or 
            version.user_id != user_id or
            version.tenant_id != tenant_id):
            return False
        
        await version.delete()
        return True
    except Exception as e:
        print(f"Error deleting version: {e}")
        return False


async def delete_all_versions_for_draft(
    draft_id: str,
    user_id: str,
    tenant_id: str  
) -> bool:
    
    try:
        result = await DraftVersion.find(
            DraftVersion.draft_id == draft_id,
            DraftVersion.user_id == user_id,
            DraftVersion.tenant_id == tenant_id
        ).delete()
        return result.deleted_count > 0
    except Exception as e:
        print(f"Error deleting versions for draft {draft_id}: {e}")
        return False




def calculate_diff_summary(content1: str, content2: str) -> Dict[str, Any]:
    def extract_text(html_or_text):
        if not html_or_text:
            return ""
        try:
            soup = BeautifulSoup(html_or_text, 'html.parser')
            return soup.get_text(separator=' ', strip=True)
        except:
            return str(html_or_text)
    
    text1 = extract_text(content1)
    text2 = extract_text(content2)
    
    words1 = text1.split()
    words2 = text2.split()

    # Use SequenceMatcher to find actual additions and deletions
    matcher = SequenceMatcher(None, words1, words2)
    
    words_added = 0
    words_removed = 0
    
    # Iterate through opcodes to count actual additions and removals
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'insert':
            # Words added in version2
            words_added += (j2 - j1)
        elif tag == 'delete':
            # Words removed from version1
            words_removed += (i2 - i1)
        elif tag == 'replace':
            # Both removed and added in replacements
            words_removed += (i2 - i1)
            words_added += (j2 - j1)

    return {
        "words_added": words_added,
        "words_removed": words_removed,
        "characters_changed": abs(len(text2) - len(text1)),
        "length_change_percentage": round(
            ((len(text2) - len(text1)) / max(len(text1), 1)) * 100, 2
        ),
    }


async def compare_versions(
    v1_id: str, 
    v2_id: str,
    user_id: str,
    tenant_id: str  
) -> Optional[Dict[str, Any]]:
    
    try:
        version1 = await DraftVersion.get(PydanticObjectId(v1_id))
        version2 = await DraftVersion.get(PydanticObjectId(v2_id))
    except Exception as e:
        print(f"Error getting versions for comparison: {e}")
        return None

    if not version1 or not version2:
        return None
    
    if (version1.user_id != user_id or 
        version2.user_id != user_id or
        version1.tenant_id != tenant_id or
        version2.tenant_id != tenant_id):
        return None

    def get_html(content_dict):
        if isinstance(content_dict, dict):
            return content_dict.get('html', '') or content_dict.get('markdown', '')
        return str(content_dict)
    
    html1 = get_html(version1.content)
    html2 = get_html(version2.content)

    return {
        "version1": version1,
        "version2": version2,
        "diff_summary": calculate_diff_summary(html1, html2),
    }