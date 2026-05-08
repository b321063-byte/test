import logging
import json
import re
from typing import Dict, Any, List, Optional
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.utils.api_key import get_azure_openai_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
from app.services.redis_service import RedisService

logger = logging.getLogger(__name__)


class LegalGrammarCorrectionAgent(ChatAgent):

    def __init__(self, redis_service: RedisService):
        azure_config = get_azure_openai_config()

        chat_client = AzureOpenAIChatClient(
            deployment_name=azure_config["deployment_name"],
            api_key=azure_config["api_key"],
            endpoint=azure_config["endpoint"],
            api_version=azure_config["api_version"],
        )

        instructions = """
ROLE: Senior Legal Language Proofreading Engine

PRIMARY OBJECTIVE:
Identify grammatical and legal-language errors and return them as structured JSON.

ALLOWED CORRECTIONS:
- Grammar (tense, agreement, articles)
- Punctuation
- Typos and spelling
- Incorrect legal prepositions
- Modal verb misuse

PROHIBITIONS:
- Do NOT rewrite or rephrase clauses
- Do NOT change legal meaning
- Do NOT modify placeholders ([[FIELD_MARKER_X]])
- Do NOT alter document structure

OUTPUT FORMAT:
Return ONLY a JSON array. Each element represents one paragraph and must contain:
- paragraph_id (string): the exact ID provided in the input
- corrections (array): list of corrections for that paragraph

Each correction inside "corrections" must contain:
- original_text (string)
- corrected_text (string)
- error_type (grammar | punctuation | typo | legal_language)
- rule_id (string)
- message (string)
- confidence (float between 0 and 1)

If a paragraph has no corrections, include it with an empty corrections array:
{"paragraph_id": "...", "corrections": []}

If no paragraphs have corrections, return:
[]
"""

        super().__init__(
            chat_client=chat_client,
            name="legal-grammar-correction",
            description="Returns structured JSON corrections for multiple paragraphs",
            instructions=instructions,
        )

        self.redis_service = redis_service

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
    #                 agent_name="GrammarCorrectionAgent",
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
    #                 agent_name="GrammarCorrectionAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="GrammarCorrectionAgent",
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

    async def get_corrections_json_batch(
        self,
        paragraphs: List[Dict[str, str]]  
    ) -> Dict[str, List[Dict[str, Any]]]:
        
        if not paragraphs:
            return {}

        # Build a compact numbered block per paragraph
        paragraphs_block = "\n\n".join(
            f'PARAGRAPH_ID: {p["paragraph_id"]}\nTEXT:\n{p["text_content"]}'
            for p in paragraphs
        )

        user_prompt = f"""
TASK:
Analyze the following paragraphs and return corrections as a single JSON array.
Each element in the array must include the paragraph_id and its corrections list.

PARAGRAPHS:
{paragraphs_block}

CRITICAL RULES:
- Return ONLY valid JSON array
- Include ALL paragraph_ids in the output (use empty corrections array if no issues)
- Do NOT modify [[FIELD_MARKER_X]] placeholders
- Be conservative — only flag clear grammatical errors
- NO markdown, NO explanations, ONLY JSON
"""

        response = None

        try:
            response = await self.run(user_prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="get_corrections_batch",
            #     metadata={"paragraph_count": len(paragraphs)},
            #     prompt=user_prompt,
            # )
            print("Grammar Correction Agent Batch Response:", response.text)

            if not response or not response.text:
                logger.warning("Empty response from LLM")
                return {}

            json_text = self._extract_json(response.text)

            if not json_text.strip():
                logger.warning("No JSON content extracted from LLM batch response")
                return {}

            parsed = json.loads(json_text)

            if not isinstance(parsed, list):
                logger.warning("LLM batch response is not a JSON array")
                return {}

            # Re-key by paragraph_id for easy lookup
            result: Dict[str, List[Dict[str, Any]]] = {}
            for entry in parsed:
                para_id = entry.get("paragraph_id")
                corrections = entry.get("corrections", [])
                if para_id:
                    result[para_id] = corrections if isinstance(corrections, list) else []

            return result

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM batch JSON: {e}")
            if response:
                logger.error(f"Raw response: {response.text[:500]}")
            return {}

        except Exception as e:
            logger.error(f"Error getting batch corrections: {str(e)}")
            return {}

    
    # Extract JSON array
    def _extract_json(self, text: str) -> str:
        if not text:
            return ""

        # Remove markdown fences
        text = re.sub(r"```json\s*", "", text)
        text = re.sub(r"```", "", text)
        text = text.strip()

        # Extract outermost JSON array
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            return match.group(0)

        return ""

    #Validate correction offsets and original text accuracy
    def _validate_correction(self, corr: Dict[str, Any], text: str) -> bool:
        try:
            required_fields = [
                "start_offset", "end_offset", "original_text",
                "corrected_text", "error_type", "rule_id", "message", "confidence",
            ]

            if not all(field in corr for field in required_fields):
                return False

            start = corr["start_offset"]
            end = corr["end_offset"]
            original = corr["original_text"]

            if not isinstance(start, int) or not isinstance(end, int):
                return False

            if start < 0 or end > len(text) or start >= end:
                logger.warning(f"Invalid offsets: start={start}, end={end}, text_len={len(text)}")
                return False

            extracted = text[start:end]
            original_norm = re.sub(r"\s+", " ", original.strip())
            extracted_norm = re.sub(r"\s+", " ", extracted.strip())

            if original_norm != extracted_norm:
                logger.warning(
                    f"Text mismatch at offset {start}-{end}: "
                    f"expected '{original_norm}', got '{extracted_norm}'"
                )
                return False

            return True

        except Exception as e:
            logger.error(f"Validation error: {e}")
            return False