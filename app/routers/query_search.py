from fastapi import APIRouter, Query, HTTPException, Depends
from typing import List, Optional
import json, re
 
from app.services.template_service import template_manager
from app.services.draft_service import draft_service
from app.schemas.query_search import (
    DocumentReviewRequest
)
from app.middlewares.auth import get_current_user
 
# from app.agents.FormFieldAgent import FormFieldAgent
from app.agents.ParaphrasingAgent import ParaphrasingAgent 
from app.services.version_service import create_version
from app.schemas.version import VersionCreate
 
router = APIRouter()
 
@router.post("/", summary="Review a legal document for grammar, legal wording, and improvements")
async def review_document(request: DocumentReviewRequest, current_user = Depends(get_current_user)):
    
    try:
       composer_message = {
           "selected_text": request.input,
           "draft_content": request.draft_content,
           "document_ids": request.document_ids,
           "num_alternatives": request.num_alternatives,
           "user_id": current_user["id"],
           "tenant_id": current_user["tenant_id"]
       }
       paraphrasingAgent = ParaphrasingAgent()
       composer_response = await paraphrasingAgent.on_message(composer_message)
       print("Composer Response:",composer_response)
       response_text = composer_response.get("payload", "")
       print("Response Text:", response_text)
      
       return response_text

    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating draft: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error updating draft: {str(e)}")
