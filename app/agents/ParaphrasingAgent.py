import json
import logging
from typing import Dict, Any, List, Optional
 
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.database.vector_db import AzureVectorSearchTool
from app.utils.api_key import get_azure_openai_config
from app.utils.token_tracker import TokenTracker, extract_usage_from_response
 
logger = logging.getLogger(__name__)
 
 
class ParaphrasingAgent(ChatAgent):
    def __init__(self):
        azure_config = get_azure_openai_config()
 
        chat_client = AzureOpenAIChatClient(
            deployment_name=azure_config["deployment_name"],
            api_key=azure_config["api_key"],
            endpoint=azure_config["endpoint"],
            api_version=azure_config["api_version"],
        )
 
        instructions = """
            ROLE: You are a Senior Legal Language Rephrasing Specialist.
            
            PRIMARY OBJECTIVE:
            You generate legally equivalent alternative phrasings for a SELECTED portion
            of a legal document.
            
            You do NOT summarize.
            You do NOT explain.
            You do NOT introduce new legal meaning.
            
            ---------------------------------------
            INPUTS YOU WILL RECEIVE
            ---------------------------------------
            1. SELECTED TEXT
            - A clause, paragraph, or sentence or text chosen by the user.
            
            2. FULL DRAFT CONTENT
            - Used ONLY to match tone, terminology, and drafting style.
            
            3. Document CONTEXT/ Content
            - Background facts and legal context from client documents or user provided documents.
            - This is one of the factual authority.
            
            ---------------------------------------
            REPHRASING RULES (STRICT)
            ---------------------------------------
            
            Each alternative MUST:
            - Preserve the original legal meaning and intent
            - Maintain enforceability
            - Match tone, structure, and terminology of the full draft
            - Be suitable for:
                - contracts
                - pleadings
                - affidavits
                - notices
                - compliance documents, etc
            - Avoid adding, removing, or assuming facts
            - Preserve any [[ID:field]] shadow tags exactly as-is
            
            ---------------------------------------
            OUTPUT REQUIREMENTS (MANDATORY)
            ---------------------------------------
            
            - Generate EXACTLY the requested number of alternatives
            - Each alternative must be meaningfully distinct
            - No commentary, no explanations
            
            ---------------------------------------
            RESPONSE FORMAT (STRICT)
            ---------------------------------------
            
            Return ONE valid JSON object ONLY.
            
            Schema:
            
            {
            "alternatives": [
                {
                "label": "Alternative 1",
                "text": "Rephrased legal text"
                },
                {
                "label": "Alternative 2",
                "text": "Rephrased legal text"
                },
                {
                "label": "Alternative 3",
                "text": "Rephrased legal text"
                }
            ]
            }
            
            ---------------------------------------
            ABSOLUTE RULES
            ---------------------------------------
            - JSON ONLY
            - No markdown
            - No headings
            - No explanations
            - No invented facts
            - Preserve all shadow tags verbatim
        """
 
        super().__init__(
            chat_client=chat_client,
            name="verification-agent",
            description="Provides legally equivalent alternative rephrasings for selected draft content",
            instructions=instructions
        )

    # def _log_token_usage(
    #     self,
    #     response: Any,
    #     operation_name: str,
    #     metadata: Optional[Dict[str, Any]] = None,
    #     prompt: Optional[str] = None,
    # ) -> None:
    #     try:
    #         input_tokens, output_tokens = extract_usage_from_response(response)

    #         if input_tokens > 0 or output_tokens > 0:
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="ParaphrasingAgent",
    #                 input_tokens=input_tokens,
    #                 output_tokens=output_tokens,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #             logger.debug("[TOKEN_LOG] %s: got tokens from response object", operation_name)
    #             return

    #         response_text = None
    #         if isinstance(response, str):
    #             response_text = response
    #         elif hasattr(response, "text"):
    #             response_text = response.text
    #         elif hasattr(response, "content"):
    #             response_text = response.content
    #         elif hasattr(response, "__str__"):
    #             response_text = str(response)

    #         if response_text and prompt:
    #             logger.debug("[TOKEN_LOG] %s: falling back to text-based token counting", operation_name)
    #             TokenTracker.log_token_usage_from_text(
    #                 prompt=prompt,
    #                 response=response_text,
    #                 operation_name=operation_name,
    #                 agent_name="ParaphrasingAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="ParaphrasingAgent",
    #                 input_tokens=0,
    #                 output_tokens=response_tokens,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #             logger.debug("[TOKEN_LOG] %s: counted %d output tokens", operation_name, response_tokens)
    #         else:
    #             logger.warning("[TOKEN_LOG] Could not extract text from response for %s", operation_name)

    #     except Exception as e:
    #         logger.warning("[TOKEN_LOG] Failed to log token usage for %s: %s", operation_name, e, exc_info=True)
 
    async def on_message(self, message: Dict[str, Any]) -> Dict[str, Any]:
        selected_text = message.get("selected_text", "")
        draft_content = message.get("draft_content", "")
        document_ids = message.get("document_ids", [])
        user_id = message.get("user_id")
        tenant_id = message.get("tenant_id")
        num_alternatives = message.get("num_alternatives", 3)
 
        vector_context = ""
        if document_ids and user_id and tenant_id:
            search_tool = AzureVectorSearchTool(
                user_id=user_id,
                tenant_id=tenant_id,
                document_ids=document_ids
            )
            vector_context = search_tool.search(selected_text)
 
        prompt = f"""
            [SELECTED TEXT]
            {selected_text}
            
            [FULL DRAFT CONTENT]
            {draft_content}
            
            [Document Content/ CONTEXT]
            {vector_context}
            
            TASK:
            Generate exactly {num_alternatives} legally equivalent alternative rephrasings
            of the SELECTED TEXT.
            """
 
        response = await self.run(prompt)
        # self._log_token_usage(
        #     response=response,
        #     operation_name="generate_paraphrases",
        #     metadata={"num_alternatives": num_alternatives},
        #     prompt=prompt,
        # )

        return {
            "type": "Paraphrashing_Suggestion_Response",
            "payload": self._safe_parse_json(response.text)
        }
 
    def _safe_parse_json(self, text: str) -> Dict[str, Any]:
        try:
            return json.loads(text.replace("```json", "").replace("```", "").strip())
        except Exception as e:
            logger.error(f"VerificationAgent JSON parse error: {e}")
            return {
                "alternatives": []
            }