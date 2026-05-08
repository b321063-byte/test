from fastapi import APIRouter, HTTPException, Depends, status
import logging
import time

from app.schemas.language_tool import (
    GrammarCheckRequest,
    GrammarCheckResponse,
)
from app.services.grammar_service import grammar_service
from app.middlewares.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/grammar-check", response_model=GrammarCheckResponse)
async def check_grammar(
    request: GrammarCheckRequest,
    current_user=Depends(get_current_user)
):
    
    try:
        user_id = current_user.get("id")
        tenant_id = current_user.get("tenant_id")
        
        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User ID not found"
            )
        
        if not request.draft_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="draft_id is required"
            )
        
        if not request.paragraphs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="paragraphs list cannot be empty"
            )

        logger.info(
            f"Grammar check - User: {user_id}, Draft: {request.draft_id}, "
            f"Paragraphs: {len(request.paragraphs)}"
        )

        # Process grammar check
        result = await grammar_service.check_grammar(
            paragraphs=request.paragraphs,
            draft_id=request.draft_id,
            user_id=user_id,
            tenant_id=tenant_id
        )

        return GrammarCheckResponse(
            success=True,
            draft_id=request.draft_id,
            corrections=result["corrections"],
            total_corrections=result["total_corrections"],
            paragraphs_processed=result["paragraphs_processed"],
            paragraphs_cached=result["paragraphs_cached"],
            total_paragraphs=result["total_paragraphs"],
            message=f"Found {result['total_corrections']} suggestions"
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in grammar check: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing grammar check: {str(e)}"
        )