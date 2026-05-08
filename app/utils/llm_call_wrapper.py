"""
LLM Call Wrapper & Token Extraction for agent_framework.

Provides wrappers to capture token usage from LLM calls made through
the agent_framework (ChatAgent.run, etc.)
"""

import logging
from typing import Any, Callable, Optional, Dict, Coroutine, TypeVar
from functools import wraps
import asyncio

from app.utils.token_tracker import TokenTracker, extract_usage_from_response

logger = logging.getLogger(__name__)

T = TypeVar('T')


def wrap_agent_call(
    agent_instance: Any,
    method_name: str,
    operation_name: str,
    agent_name: str,
    model_name: str = "",
) -> Callable:
    """
    Wraps an agent method to capture token usage.
    
    Usage in an agent's __init__:
        self._chat_agent.run = wrap_agent_call(
            self._chat_agent,
            'run',
            operation_name='chatbot_response',
            agent_name='ChatbotAgent',
            model_name='gpt-5.4'
        )
    
    Args:
        agent_instance: The agent object
        method_name: Name of method to wrap (e.g., 'run')
        operation_name: Descriptive operation name for logging
        agent_name: Name of the agent
        model_name: LLM model name
        
    Returns:
        Wrapped method that logs token usage
    """
    original_method = getattr(agent_instance, method_name)
    
    # Check if method is async
    if asyncio.iscoroutinefunction(original_method):
        @wraps(original_method)
        async def async_wrapper(*args, **kwargs) -> Any:
            try:
                response = await original_method(*args, **kwargs)
                
                # Try to extract token usage
                input_tokens, output_tokens = extract_usage_from_response(response)
                
                if input_tokens > 0 or output_tokens > 0:
                    TokenTracker.log_token_usage(
                        operation_name=operation_name,
                        agent_name=agent_name,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        model_name=model_name,
                    )
                
                return response
            except Exception as e:
                logger.error(
                    f"Error in wrapped agent call {operation_name}: {e}",
                    exc_info=True
                )
                raise
        
        return async_wrapper
    else:
        @wraps(original_method)
        def sync_wrapper(*args, **kwargs) -> Any:
            try:
                response = original_method(*args, **kwargs)
                
                # Try to extract token usage
                input_tokens, output_tokens = extract_usage_from_response(response)
                
                if input_tokens > 0 or output_tokens > 0:
                    TokenTracker.log_token_usage(
                        operation_name=operation_name,
                        agent_name=agent_name,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        model_name=model_name,
                    )
                
                return response
            except Exception as e:
                logger.error(
                    f"Error in wrapped agent call {operation_name}: {e}",
                    exc_info=True
                )
                raise
        
        return sync_wrapper


def track_token_usage(
    operation_name: str,
    agent_name: str,
    model_name: str = "",
) -> Callable:
    """
    Decorator to track token usage for a function.
    
    Works with both sync and async functions.
    
    Usage:
        @track_token_usage(
            operation_name="extract_document",
            agent_name="DocumentExtractor",
            model_name="gpt-5.4"
        )
        async def extract_and_process(self, file_path):
            # Your code here
            pass
    
    Args:
        operation_name: Name of the operation
        agent_name: Name of the agent
        model_name: LLM model name
        
    Returns:
        Decorated function
    """
    def decorator(func: Callable) -> Callable:
        if asyncio.iscoroutinefunction(func):
            @wraps(func)
            async def async_wrapper(*args, **kwargs) -> Any:
                # Assume the decorated function returns (result, usage) or just result
                result = await func(*args, **kwargs)
                
                # Check if result is a tuple with usage info
                if isinstance(result, tuple) and len(result) == 2:
                    actual_result, response = result
                    input_tokens, output_tokens = extract_usage_from_response(response)
                    
                    if input_tokens > 0 or output_tokens > 0:
                        TokenTracker.log_token_usage(
                            operation_name=operation_name,
                            agent_name=agent_name,
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            model_name=model_name,
                        )
                    
                    return actual_result
                
                return result
            
            return async_wrapper
        else:
            @wraps(func)
            def sync_wrapper(*args, **kwargs) -> Any:
                result = func(*args, **kwargs)
                
                if isinstance(result, tuple) and len(result) == 2:
                    actual_result, response = result
                    input_tokens, output_tokens = extract_usage_from_response(response)
                    
                    if input_tokens > 0 or output_tokens > 0:
                        TokenTracker.log_token_usage(
                            operation_name=operation_name,
                            agent_name=agent_name,
                            input_tokens=input_tokens,
                            output_tokens=output_tokens,
                            model_name=model_name,
                        )
                    
                    return actual_result
                
                return result
            
            return sync_wrapper
    
    return decorator


async def capture_tokens_from_async_call(
    func: Callable[..., Coroutine],
    *args,
    operation_name: str = "",
    agent_name: str = "",
    model_name: str = "",
    **kwargs
) -> Any:
    """
    Helper to call an async function and capture tokens from its response.
    
    Args:
        func: Async function to call
        *args: Positional arguments
        operation_name: Operation name for logging
        agent_name: Agent name for logging
        model_name: Model name for logging
        **kwargs: Keyword arguments
        
    Returns:
        The actual result (not including response with usage info)
    """
    result = await func(*args, **kwargs)
    
    # If function returns (result, response), extract tokens from response
    if isinstance(result, tuple) and len(result) == 2:
        actual_result, response = result
        input_tokens, output_tokens = extract_usage_from_response(response)
        
        if input_tokens > 0 or output_tokens > 0:
            TokenTracker.log_token_usage(
                operation_name=operation_name,
                agent_name=agent_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model_name=model_name,
            )
        
        return actual_result
    
    return result
