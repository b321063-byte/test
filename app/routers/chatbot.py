import json
import logging

from fastapi import APIRouter, HTTPException, Depends
from app.schemas.chatbot import (
    ChatBotRequest,
    ChatBotResponse,
    ChatHistoryResponse,
    ChatMessage,
)
from app.middlewares.auth import get_current_user
from app.agents.ChatbotAgent import ChatbotAgent
from app.services.chat_service import chat_service
from app.utils.token_tracker import TokenTracker

logger = logging.getLogger(__name__)
router = APIRouter()


# ── POST / – send a message ───────────────────────────────────────────────────

@router.post("/", response_model=ChatBotResponse)
async def get_chatbot_response(
    request: ChatBotRequest,
    current_user=Depends(get_current_user),
):
    user_id = current_user["id"]
    tenant_id = current_user["tenant_id"]
    
    # Start token tracking session
    token_session = TokenTracker.start_session(
        lifecycle_type="chatbot",
        lifecycle_id=request.draft_id,
        user_id=user_id,
        tenant_id=tenant_id,
        metadata={"has_context": len(request.document_ids or []) > 0}
    )

    try:
        # 1. Fetch recent history from Redis (falls back to Mongo)
        history = await chat_service.get_history(
            tenant_id=tenant_id,
            user_id=user_id,
            draft_id=request.draft_id,
        )

        # 2. Run agent
        agent_message = {
            "user_query": request.user_query,
            "current_draft": request.current_draft,
            "document_ids": request.document_ids,
            "user_id": user_id,
            "tenant_id": tenant_id,
            "use_enhanced_search": request.use_enhanced_search,
            "jurisdiction": request.jurisdiction or "",
            "conversation_history": history,
        }

        chatbot_agent = ChatbotAgent()
        agent_response = await chatbot_agent.on_message(agent_message)
        response_payload = agent_response.get("payload", {})

        # 3. Persist the turn
        await chat_service.append_messages(
            tenant_id=tenant_id,
            user_id=user_id,
            draft_id=request.draft_id,
            user_message=request.user_query or "",
            assistant_message=json.dumps(response_payload),
        )

        # Finalize token tracking session
        TokenTracker.finalize_session()

        return ChatBotResponse(
            draft_id=request.draft_id,
            response=response_payload,
        )

    except HTTPException:
        TokenTracker.finalize_session()
        raise
    except Exception as e:
        TokenTracker.finalize_session()
        logger.exception("Chatbot error: %s", e)
        raise HTTPException(status_code=500, detail=f"Chatbot error: {e}")


# ── GET /history/{draft_id} – full message history ────────────────────────────

@router.get("/history/{draft_id}", response_model=ChatHistoryResponse)
async def get_chat_history(
    draft_id: str,
    current_user=Depends(get_current_user),
):
    record = await chat_service.get_full_history(
        draft_id=draft_id,
        user_id=current_user["id"],
        tenant_id=current_user["tenant_id"],
    )
    if not record:
        # No chat yet for this draft — return empty history (not a 404)
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        return ChatHistoryResponse(
            draft_id=draft_id,
            messages=[],
            message_count=0,
            created_at=now,
            last_active=now,
        )

    return ChatHistoryResponse(
        draft_id=record.draft_id,
        messages=[ChatMessage(**m) for m in record.messages],
        message_count=record.message_count,
        created_at=record.created_at,
        last_active=record.last_active,
    )


# ── DELETE /history/{draft_id} – clear history ───────────────────────────────

@router.delete("/history/{draft_id}")
async def clear_chat_history(
    draft_id: str,
    current_user=Depends(get_current_user),
):
    await chat_service.clear_history(
        draft_id=draft_id,
        user_id=current_user["id"],
        tenant_id=current_user["tenant_id"],
    )
    # Return success even if no history existed (idempotent)
    return {"success": True, "draft_id": draft_id}