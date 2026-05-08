"""
Integration examples and guide for adding token tracking to agents.

This module provides examples of how to integrate token tracking into 
different types of agents that make LLM calls through various mechanisms.
"""

# ============================================================================
# EXAMPLE 1: DocumentComposerAgent with manual token logging
# ============================================================================
# 
# In your agent's __init__, capture the Azure OpenAI client and wrap 
# the chat completion calls:
#
# from app.utils.token_tracker import TokenTracker
#
# class DocumentComposerAgent:
#     def __init__(self):
#         # ... existing initialization ...
#         self._raw_oa_client = AzureOpenAI(...)
#         self._token_model = "gpt-5.4"  # Store for logging
#     
#     async def compose(self, ...):
#         # Your composition logic...
#         for section in sections:
#             # Make LLM call
#             response = self._raw_oa_client.chat.completions.create(
#                 messages=[...],
#                 model="gpt-5.4",
#                 # ... other params
#             )
#             
#             # Log token usage
#             if hasattr(response, 'usage'):
#                 TokenTracker.log_token_usage(
#                     operation_name="compose_section",
#                     agent_name="DocumentComposerAgent",
#                     input_tokens=response.usage.prompt_tokens,
#                     output_tokens=response.usage.completion_tokens,
#                     model_name="gpt-5.4",
#                     metadata={"section": section_id}
#                 )
#             
#             # Process response...


# ============================================================================
# EXAMPLE 2: ChatbotAgent using agent_framework 
# ============================================================================
#
# For agents using agent_framework's ChatAgent, wrap the run() method:
#
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
#
# class ChatbotAgent:
#     def __init__(self):
#         # ... existing code ...
#         self._chat_agent = ChatAgent(...)
#         self._scope_agent = ChatAgent(...)
#         
#         # Wrap the run method to capture tokens
#         self._original_scope_run = self._scope_agent.run
#         self._scope_agent.run = self._wrap_scope_run()
#     
#     def _wrap_scope_run(self):
#         async def wrapped_run(prompt):
#             response = await self._original_scope_run(prompt)
#             
#             # Extract tokens
#             input_tokens, output_tokens = extract_usage_from_response(response)
#             
#             if input_tokens > 0 or output_tokens > 0:
#                 TokenTracker.log_token_usage(
#                     operation_name="scope_check",
#                     agent_name="ChatbotAgent",
#                     input_tokens=input_tokens,
#                     output_tokens=output_tokens,
#                     model_name="gpt-5.4"
#                 )
#             
#             return response
#         
#         return wrapped_run


# ============================================================================
# EXAMPLE 3: SmartReviewerAgent making multiple concurrent calls
# ============================================================================
#
# For agents making multiple concurrent LLM calls:
#
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
# 
# class SmartReviewerAgent:
#     async def on_message(self, message):
#         # Make multiple concurrent review calls
#         tasks = [
#             self._compliance_review(message),
#             self._style_review(message),
#             self._strength_review(message),
#             self._bias_review(message),
#         ]
#         
#         results = await asyncio.gather(*tasks, return_exceptions=True)
#         
#         # Process results...
#     
#     async def _compliance_review(self, message):
#         # Make LLM call
#         response = await self._review_agent.run(prompt)
#         
#         # Log tokens
#         input_tokens, output_tokens = extract_usage_from_response(response)
#         if input_tokens > 0:
#             TokenTracker.log_token_usage(
#                 operation_name="compliance_review",
#                 agent_name="SmartReviewerAgent",
#                 input_tokens=input_tokens,
#                 output_tokens=output_tokens,
#                 model_name="gpt-5.4"
#             )
#         
#         # Process and return...


# ============================================================================
# COMMON PATTERNS
# ============================================================================

# Pattern 1: Direct Azure OpenAI client calls
# ──────────────────────────────────────────
#     response = self.client.chat.completions.create(...)
#     if hasattr(response, 'usage'):
#         input_tokens = response.usage.prompt_tokens
#         output_tokens = response.usage.completion_tokens

# Pattern 2: Agent framework async runs  
# ─────────────────────────────────────────
#     response = await self.agent.run(prompt)
#     from app.utils.token_tracker import extract_usage_from_response
#     input_tokens, output_tokens = extract_usage_from_response(response)

# Pattern 3: Multiple concurrent calls
# ──────────────────────────────────────
#     results = await asyncio.gather(
#         self.agent1.run(prompt1),
#         self.agent2.run(prompt2),
#     )
#     for result in results:
#         input_tokens, output_tokens = extract_usage_from_response(result)

# ============================================================================
# TOKEN AGGREGATION & REPORTING
# ============================================================================
#
# The TokenTracker automatically aggregates all token usage within a session.
# Logs are output automatically with details like:
#   - Per-call token counts
#   - Cumulative totals
#   - Duration
#   - Call count
#   - Lifecycle type and IDs
#
# Example log output:
#   [TOKEN_USAGE] compose_section | agent=DocumentComposerAgent | 
#       input=245 | output=1850 | total=2095 | model=gpt-5.4
#
#   [TOKEN_SESSION_COMPLETE] lifecycle=draft_creation | session=abc123 | 
#       duration=45.23s | calls=5 | input_tokens=1200 | output_tokens=9150 | 
#       total_tokens=10350 | user=user123 | tenant=tenant456
#
# To get session data programmatically:
#   session = TokenTracker.get_current_session()
#   summary = session.to_dict()  # Full details
#   total = session.get_total_tokens()  # Just total


# ============================================================================
# GUIDELINES FOR IMPLEMENTATION
# ============================================================================
#
# 1. Start token session in the router/entry point (already done)
# 2. Log tokens immediately after each LLM call in agents
# 3. Finalize session in the router before returning response
# 4. Use consistent operation names to track specific actions
# 5. Include metadata for debugging (section_id, mode, etc.)
# 6. Don't worry aboutmissed calls - they'll be logged at 0 tokens
# 7. Use extract_usage_from_response helper for agent_framework responses
# 8. For custom clients, access response.usage.prompt_tokens directly

print("Integration guide loaded. See examples above for implementation patterns.")
