from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

from app.models.draft import DraftMetadata, DraftVersion
from app.schemas.draft import (
    GenerateDraftRequest, 
    UpdateDraftRequest,
    DraftListResponse,
    DraftMetadataSchema
)


class DraftService:
    
    @staticmethod
    def generate_draft_id() -> str:
        return f"draft_{uuid.uuid4().hex[:8]}"
    
    async def create_draft_metadata(
        self, 
        request: GenerateDraftRequest,
        user_id: str,
        tenant_id: str ,
        jurisdiction: str,
        category: str,
        sub_category: str
    ) -> DraftMetadata:
        
        draft_id = self.generate_draft_id()
        
        draft = DraftMetadata(
            draft_id=draft_id,
            draft_title=request.draft_title or "Untitled Draft",
            template_id=request.template_id,
            created_at=datetime.utcnow(),
            last_modified=datetime.utcnow(),
            user_id=user_id,
            tenant_id=tenant_id,  
            version_count=0,
            latest_version_number=0,
            category=category,           
        sub_category=sub_category,
        jurisdiction=jurisdiction,
        )
        
        await draft.insert()
        return draft
    
    async def update_draft_metadata(
        self, 
        draft_id: str, 
        request: UpdateDraftRequest,
        user_id: str,
        tenant_id: str  
    ) -> Optional[DraftMetadata]:
        
        draft = await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id  
        )
        
        if not draft:
            return None
        
        if request.draft_title:
            draft.draft_title = request.draft_title
        
       
        
        draft.last_modified = datetime.utcnow()
        await draft.save()
        
        return draft
    
    async def get_draft_metadata(
        self, 
        draft_id: str,
        user_id: str,
        tenant_id: str  
    ) -> Optional[DraftMetadata]:
        return await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id 
        )
    
    async def list_drafts(
        self,
        user_id: str,
        tenant_id: str,  
        page: int = 1,
        limit: int = 20,
        search: Optional[str] = None,
    ) -> DraftListResponse:
        
       
        query = {
            "user_id": user_id,
            "tenant_id": tenant_id
        }
        
        if search:
            
            drafts_query = DraftMetadata.find(
                {"$and": [
                    {"user_id": user_id},
                    {"tenant_id": tenant_id},
                    {"$text": {"$search": search}}
                ]}
            )
        else:
            drafts_query = DraftMetadata.find(
                DraftMetadata.user_id == user_id,
                DraftMetadata.tenant_id == tenant_id
            )
        
       
        
        # Get total count
        total = await drafts_query.count()

        drafts = await (
            drafts_query
            .sort([("created_at", -1)])
            .skip((page - 1) * limit)
            .limit(limit)
            .to_list()
        )
        
        draft_metadatas = [
            DraftMetadataSchema(
                draft_id=draft.draft_id,
                draft_title=draft.draft_title,
                created_at=draft.created_at,
                last_modified=draft.last_modified,
                template_id=draft.template_id,
                version_count=draft.version_count,
                latest_version_number=draft.latest_version_number
            )
            for draft in drafts
        ]
        
        return DraftListResponse(
            drafts=draft_metadatas,
            total_count=total,
            current_page=page,
            total_pages=(total + limit - 1) // limit
        )
    
    async def touch_last_modified(
        self,
        draft_id: str,
        user_id: str,
        tenant_id: str,
    ) -> None:
        draft = await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id,
        )
        if draft:
            draft.last_modified = datetime.utcnow()
            await draft.save()


    async def delete_draft(
        self, 
        draft_id: str,
        user_id: str,
        tenant_id: str  
    ) -> bool:
        
       
        draft = await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id 
        )
        
        if not draft:
            return False
        
        await draft.delete()
        
        
        await DraftVersion.find(
            DraftVersion.draft_id == draft_id,
            DraftVersion.user_id == user_id,
            DraftVersion.tenant_id == tenant_id
        ).delete()
        
        return True
    
    async def update_version_count(
        self, 
        draft_id: str, 
        version_number: int,
        user_id: str,
        tenant_id: str  
    ) -> None:
        
        draft = await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id 
        )
        
        if draft:
            draft.version_count += 1
            draft.latest_version_number = version_number
            draft.last_modified = datetime.utcnow()
            await draft.save()
    
    async def get_latest_draft_version(
        self,
        draft_id: str,
        user_id: str,
        tenant_id: str
    ) -> Optional[DraftVersion]:
        """Fetch the latest version of a draft."""
        draft_metadata = await DraftMetadata.find_one(
            DraftMetadata.draft_id == draft_id,
            DraftMetadata.user_id == user_id,
            DraftMetadata.tenant_id == tenant_id
        )
        
        if not draft_metadata:
            return None
        
        # Get the latest version
        latest_version = await DraftVersion.find(
            DraftVersion.draft_id == draft_id,
            DraftVersion.user_id == user_id,
            DraftVersion.tenant_id == tenant_id
        ).sort([("version_number", -1)]).limit(1).to_list()
        
        return latest_version[0] if latest_version else None


draft_service = DraftService()