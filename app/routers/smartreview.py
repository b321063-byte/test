from fastapi import APIRouter, HTTPException, Depends
from typing import Optional
from app.middlewares.auth import get_current_user
from app.agents.SmartReviewerAgent import SmartReviewerAgent
from app.services.draft_service import draft_service
from app.utils.token_tracker import TokenTracker
import traceback

from app.schemas.smartreviewer import SmartReviewRequest, SmartReviewResponse

router = APIRouter()


@router.post("/review", response_model=SmartReviewResponse)
async def smart_review(
    request: SmartReviewRequest,
    current_user=Depends(get_current_user),
):
    """
    Run a full Smart Review across all four modes simultaneously:
      - Compliance  — jurisdiction rules, cross-border regulatory gaps, risky clauses
      - Style Guide — terminology, numbering, formatting, language clarity and flow
      - Strength    — missing clauses, weak/aggressive obligations, undefined terms
      - Bias        — clause-level fairness: balanced vs. biased toward either party

    Findings are categorised as necessary / recommended / optional.
    Compliance and Strength are grounded in judgements fetched via AI-generated
    query from the Azure master DB. Strength and Style are additionally grounded
    in similar historical drafts retrieved from the pipeline's chunks index.
    """
    # Start token tracking session
    token_session = TokenTracker.start_session(
        lifecycle_type="smartreviewer",
        lifecycle_id=request.draft_id,
        user_id=current_user["id"],
        tenant_id=current_user["tenant_id"],
        metadata={"review_modes": ["compliance", "style_guide", "strength", "bias"]}
    )
    
    try:
        # Fetch draft metadata
        draft_metadata = await draft_service.get_draft_metadata(
            draft_id=request.draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"]
        )
        
        if not draft_metadata:
            TokenTracker.finalize_session()
            raise HTTPException(
                status_code=404,
                detail=f"Draft '{request.draft_id}' not found"
            )
        
        # Fetch latest draft version
        draft_version = await draft_service.get_latest_draft_version(
            draft_id=request.draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"]
        )
        
        if not draft_version:
            TokenTracker.finalize_session()
            raise HTTPException(
                status_code=404,
                detail=f"No version found for draft '{request.draft_id}'"
            )
        
        # Extract document_draft from content
        document_draft = draft_version.content.get("html", "") or draft_version.content.get("text_content", "")
        
        agent = SmartReviewerAgent()
        agent_message = {
            "document_draft": document_draft,
            "jurisdiction": draft_metadata.jurisdiction,
            "category": draft_metadata.category,
            "sub_category": draft_metadata.sub_category,
            "document_understanding": {},
        }

        result = await agent.on_message(agent_message)

        if result.get("type") == "REVIEW_ERROR":
            TokenTracker.finalize_session()
            raise HTTPException(
                status_code=400,
                detail=result.get("error", "Smart review failed")
            )

        # Finalize token tracking session
        TokenTracker.finalize_session()

        return result

    except HTTPException:
        TokenTracker.finalize_session()
        raise

    except Exception as e:
        TokenTracker.finalize_session()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Error running smart review: {str(e)}"
        )