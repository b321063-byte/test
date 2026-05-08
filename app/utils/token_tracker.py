"""
Token Tracking & Aggregation System for LLM calls.

This module provides utilities to:
1. Count input and output tokens for each LLM call
2. Aggregate tokens across a lifecycle (draft creation, chatbot, smartreviewer)
3. Log token consumption at each step and final totals
"""

import logging
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass, asdict, field
from uuid import uuid4
import contextvars

logger = logging.getLogger(__name__)

# Global context var to track the current lifecycle session
_token_session: contextvars.ContextVar[Optional['TokenSession']] = contextvars.ContextVar(
    'token_session', default=None
)


@dataclass
class TokenUsage:
    """Represents token usage for a single LLM call."""
    call_id: str = field(default_factory=lambda: str(uuid4())[:8])
    timestamp: datetime = field(default_factory=datetime.utcnow)
    operation_name: str = ""
    agent_name: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    model_name: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        if self.total_tokens == 0:
            self.total_tokens = self.input_tokens + self.output_tokens
    
    def to_log_string(self) -> str:
        """Format token usage for logging."""
        return (
            f"[TOKEN_USAGE] {self.operation_name} | "
            f"agent={self.agent_name} | "
            f"input={self.input_tokens} | "
            f"output={self.output_tokens} | "
            f"total={self.total_tokens} | "
            f"model={self.model_name}"
        )


@dataclass
class TokenSession:
    """Tracks token usage across a lifecycle (draft creation, chat, etc.)."""
    session_id: str = field(default_factory=lambda: str(uuid4()))
    lifecycle_type: str = ""  # e.g., "draft_creation", "chatbot", "smartreviewer"
    lifecycle_id: str = ""     # e.g., draft_id, chat_id
    user_id: str = ""
    tenant_id: str = ""
    started_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    token_usages: List[TokenUsage] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def add_token_usage(self, usage: TokenUsage) -> None:
        """Record a token usage event."""
        self.token_usages.append(usage)
        logger.info(usage.to_log_string())
    
    def get_total_input_tokens(self) -> int:
        """Get total input tokens across all calls."""
        return sum(u.input_tokens for u in self.token_usages)
    
    def get_total_output_tokens(self) -> int:
        """Get total output tokens across all calls."""
        return sum(u.output_tokens for u in self.token_usages)
    
    def get_total_tokens(self) -> int:
        """Get total tokens across all calls."""
        return sum(u.total_tokens for u in self.token_usages)
    
    def get_call_count(self) -> int:
        """Get number of LLM calls made."""
        return len(self.token_usages)
    
    def finalize(self) -> None:
        """Mark session as completed and log final summary."""
        self.completed_at = datetime.utcnow()
        duration = (self.completed_at - self.started_at).total_seconds()
        
        total_input = self.get_total_input_tokens()
        total_output = self.get_total_output_tokens()
        total = self.get_total_tokens()
        call_count = self.get_call_count()
        
        logger.info(
            "[TOKEN_SESSION_COMPLETE] "
            "lifecycle=%s | session=%s | duration=%.2fs | "
            "calls=%d | input_tokens=%d | output_tokens=%d | total_tokens=%d | "
            "user=%s | tenant=%s",
            self.lifecycle_type, self.session_id, duration,
            call_count, total_input, total_output, total,
            self.user_id, self.tenant_id
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert session to dictionary for storage/response."""
        return {
            "session_id": self.session_id,
            "lifecycle_type": self.lifecycle_type,
            "lifecycle_id": self.lifecycle_id,
            "user_id": self.user_id,
            "tenant_id": self.tenant_id,
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "total_calls": self.get_call_count(),
            "total_input_tokens": self.get_total_input_tokens(),
            "total_output_tokens": self.get_total_output_tokens(),
            "total_tokens": self.get_total_tokens(),
            "duration_seconds": (
                (self.completed_at - self.started_at).total_seconds()
                if self.completed_at else None
            ),
            "usages": [
                {
                    "call_id": u.call_id,
                    "timestamp": u.timestamp.isoformat(),
                    "operation_name": u.operation_name,
                    "agent_name": u.agent_name,
                    "input_tokens": u.input_tokens,
                    "output_tokens": u.output_tokens,
                    "total_tokens": u.total_tokens,
                    "model_name": u.model_name,
                    "metadata": u.metadata,
                }
                for u in self.token_usages
            ],
            "metadata": self.metadata,
        }


class TokenTracker:
    """
    Main token tracking service.
    
    Usage:
        # Start a session
        session = TokenTracker.start_session(
            lifecycle_type="draft_creation",
            lifecycle_id="draft_123",
            user_id="user_456",
            tenant_id="tenant_789"
        )
        
        # Log token usage from LLM calls
        TokenTracker.log_token_usage(
            operation_name="compose_section",
            agent_name="DocumentComposerAgent",
            input_tokens=500,
            output_tokens=1200,
            model_name="gpt-5.4"
        )
        
        # Finalize and get summary
        session = TokenTracker.finalize_session()
    """
    
    @staticmethod
    def start_session(
        lifecycle_type: str,
        lifecycle_id: str,
        user_id: str,
        tenant_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TokenSession:
        """
        Start a new token tracking session.
        
        Args:
            lifecycle_type: Type of lifecycle (e.g., "draft_creation", "chatbot", "smartreviewer")
            lifecycle_id: ID of the resource being tracked (e.g., draft_id, chat_id)
            user_id: User performing the action
            tenant_id: Tenant ID
            metadata: Optional metadata dict
            
        Returns:
            TokenSession instance
        """
        session = TokenSession(
            lifecycle_type=lifecycle_type,
            lifecycle_id=lifecycle_id,
            user_id=user_id,
            tenant_id=tenant_id,
            metadata=metadata or {},
        )
        _token_session.set(session)
        
        logger.info(
            "[TOKEN_SESSION_START] lifecycle=%s | session_id=%s | entity=%s",
            lifecycle_type, session.session_id, lifecycle_id
        )
        
        return session
    
    @staticmethod
    def get_current_session() -> Optional[TokenSession]:
        """Get the current active token session."""
        return _token_session.get()
    
    @staticmethod
    def log_token_usage(
        operation_name: str,
        agent_name: str,
        input_tokens: int,
        output_tokens: int,
        model_name: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TokenUsage:
        """
        Log a single LLM call's token usage.
        
        Args:
            operation_name: Name of the operation (e.g., "compose_section", "chatbot_query")
            agent_name: Name of the agent (e.g., "DocumentComposerAgent", "ChatbotAgent")
            input_tokens: Number of input tokens consumed
            output_tokens: Number of output tokens generated
            model_name: Name of the LLM model used
            metadata: Optional additional metadata
            
        Returns:
            TokenUsage instance
        """
        session = TokenTracker.get_current_session()
        
        usage = TokenUsage(
            operation_name=operation_name,
            agent_name=agent_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model_name=model_name,
            metadata=metadata or {},
        )
        
        if session:
            session.add_token_usage(usage)
        else:
            # Log even if no session is active
            logger.info(usage.to_log_string())
        
        return usage
    
    @staticmethod
    def log_token_usage_from_text(
        prompt: str,
        response: str,
        operation_name: str,
        agent_name: str,
        model_name: str = "gpt-5.4",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TokenUsage:
        """
        Log token usage by counting prompt and response text.
        
        Falls back to using total token counts when granular info not available.
        Uses tiktoken for estimation.
        
        Args:
            prompt: The input prompt text
            response: The response text
            operation_name: Name of the operation
            agent_name: Name of the agent
            model_name: Model name for token counting
            metadata: Optional metadata
            
        Returns:
            TokenUsage instance
        """
        try:
            from app.utils.token_counter import count_tokens_in_text
            
            prompt_tokens = count_tokens_in_text(prompt or "", model_name)
            response_tokens = count_tokens_in_text(response or "", model_name)
            
            logger.debug(
                f"[TOKEN_ESTIMATE] {operation_name}: prompt={prompt_tokens} tokens, response={response_tokens} tokens"
            )
            
            return TokenTracker.log_token_usage(
                operation_name=operation_name,
                agent_name=agent_name,
                input_tokens=prompt_tokens,
                output_tokens=response_tokens,
                model_name=model_name,
                metadata=metadata,
            )
        except Exception as e:
            logger.warning(f"Failed to log token usage from text: {e}")
            return TokenUsage()
    
    @staticmethod
    def finalize_session() -> Optional[TokenSession]:
        """
        Finalize the current token session and return the summary.
        
        Returns:
            TokenSession with final totals, or None if no active session
        """
        session = TokenTracker.get_current_session()
        
        if session:
            session.finalize()
            _token_session.set(None)
        
        return session
    
    @staticmethod
    def get_session_summary() -> Optional[Dict[str, Any]]:
        """Get current session summary as dict."""
        session = TokenTracker.get_current_session()
        return session.to_dict() if session else None
    
    @staticmethod
    def log_intermediate_summary(label: str = "") -> None:
        """Log intermediate token summary during an ongoing session."""
        session = TokenTracker.get_current_session()
        
        if session:
            total_input = session.get_total_input_tokens()
            total_output = session.get_total_output_tokens()
            total = session.get_total_tokens()
            call_count = session.get_call_count()
            
            logger.info(
                "[TOKEN_SUMMARY] %s | calls=%d | input=%d | output=%d | total=%d",
                label or session.lifecycle_type,
                call_count, total_input, total_output, total
            )


def extract_usage_from_response(response: Any) -> Tuple[int, int]:
    """
    Extract input and output tokens from an LLM response.
    
    Supports:
    - Azure OpenAI responses with .usage attribute
    - Standard OpenAI responses
    - Agent framework responses
    - Fallback for responses without usage info
    
    Args:
        response: Response object from LLM
        
    Returns:
        Tuple of (input_tokens, output_tokens)
    """
    try:
        # Debug: Log response type and attributes
        logger.debug(f"[TOKEN_EXTRACT] Response type: {type(response).__name__}")
        
        # Check for common response object types
        if hasattr(response, '__dict__'):
            attrs = list(response.__dict__.keys())
            logger.debug(f"[TOKEN_EXTRACT] Response attributes: {attrs}")
        
        # Try Azure OpenAI / OpenAI response format
        if hasattr(response, 'usage'):
            usage = response.usage
            input_tokens = getattr(usage, 'prompt_tokens', 0)
            output_tokens = getattr(usage, 'completion_tokens', 0)
            logger.debug(f"[TOKEN_EXTRACT] Found usage via .usage: input={input_tokens}, output={output_tokens}")
            return input_tokens, output_tokens
        
        # Try accessing usage as an attribute on nested object
        if hasattr(response, '_response') and hasattr(response._response, 'usage'):
            usage = response._response.usage
            input_tokens = getattr(usage, 'prompt_tokens', 0)
            output_tokens = getattr(usage, 'completion_tokens', 0)
            logger.debug(f"[TOKEN_EXTRACT] Found usage via ._response.usage: input={input_tokens}, output={output_tokens}")
            return input_tokens, output_tokens
        
        # Try json or dict format
        if isinstance(response, dict):
            usage = response.get('usage', {})
            if usage:
                input_tokens = usage.get('prompt_tokens', 0)
                output_tokens = usage.get('completion_tokens', 0)
                logger.debug(f"[TOKEN_EXTRACT] Found usage in dict: input={input_tokens}, output={output_tokens}")
                return input_tokens, output_tokens
        
        # Try calling as_dict method if available
        if hasattr(response, 'as_dict'):
            resp_dict = response.as_dict()
            if isinstance(resp_dict, dict):
                usage = resp_dict.get('usage', {})
                if usage:
                    input_tokens = usage.get('prompt_tokens', 0)
                    output_tokens = usage.get('completion_tokens', 0)
                    logger.debug(f"[TOKEN_EXTRACT] Found usage via as_dict: input={input_tokens}, output={output_tokens}")
                    return input_tokens, output_tokens
        
        # If response is a string or no usage found
        logger.debug(f"[TOKEN_EXTRACT] No usage information found in response")
        
    except Exception as e:
        logger.warning(f"[TOKEN_EXTRACT] Failed to extract usage: {type(e).__name__}: {e}")
    
    return 0, 0
