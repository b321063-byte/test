"""
Token counting utility using tiktoken.

Provides methods to estimate token count for prompts and responses
when usage information is not available from the LLM response.
"""

import logging
import tiktoken
from typing import Optional

logger = logging.getLogger(__name__)

# Cache for encoding objects
_encoding_cache = {}


def get_encoding(model_name: str = "gpt-5.4"):
    """Get tiktoken encoding for a model."""
    if model_name not in _encoding_cache:
        try:
            _encoding_cache[model_name] = tiktoken.encoding_for_model(model_name)
        except KeyError:
            # Fall back to cl100k_base for unknown models
            _encoding_cache[model_name] = tiktoken.get_encoding("cl100k_base")
    return _encoding_cache[model_name]


def count_tokens_in_text(text: str, model_name: str = "gpt-5.4") -> int:
    """Count tokens in a text string using tiktoken."""
    try:
        encoding = get_encoding(model_name)
        return len(encoding.encode(text))
    except Exception as e:
        logger.warning(f"Failed to count tokens: {e}")
        # Rough estimate: ~4 chars per token
        return len(text) // 4


def count_tokens_in_messages(messages: list, model_name: str = "gpt-5.4") -> int:
    """
    Count tokens in a messages list (OpenAI format).
    
    Args:
        messages: List of message dicts with 'role' and 'content'
        model_name: The model name for token counting
        
    Returns:
        Approximate token count
    """
    try:
        encoding = get_encoding(model_name)
        
        # Tokens per message varies by model, but rough estimate:
        # - 2-4 tokens for message structure
        # - Tokens for content
        total = 0
        for message in messages:
            total += 4  # Message structure overhead
            if isinstance(message, dict):
                content = message.get('content', '')
                role = message.get('role', '')
                total += len(encoding.encode(content))
                total += len(encoding.encode(role))
            else:
                total += len(encoding.encode(str(message)))
        
        return total
    except Exception as e:
        logger.warning(f"Failed to count tokens in messages: {e}")
        # Fallback: sum of all content lengths
        return sum(len(str(m.get('content', m))) // 4 for m in messages)


def estimate_tokens_from_prompt_response(
    prompt: str,
    response: str,
    model_name: str = "gpt-5.4"
) -> tuple[int, int]:
    """
    Estimate token counts for prompt and response.
    
    Args:
        prompt: The input prompt
        response: The LLM response
        model_name: The model name
        
    Returns:
        Tuple of (prompt_tokens, response_tokens)
    """
    try:
        prompt_tokens = count_tokens_in_text(prompt, model_name)
        response_tokens = count_tokens_in_text(response, model_name)
        return prompt_tokens, response_tokens
    except Exception as e:
        logger.warning(f"Failed to estimate tokens: {e}")
        return 0, 0
