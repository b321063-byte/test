import json
import logging
from typing import Any, Dict, List, Optional

from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.utils.api_key import get_azure_openai_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
from app.database.ind_subtype_dedup import INDIA_SUBTYPE_DEDUP
from app.database.aus_subtype_dedup import AUS_SUBTYPE_DEDUP

logger = logging.getLogger(__name__)

DEDUPLICATION_SYSTEM_PROMPT = """
ROLE:
You are a Legal Document Verbosity Optimization and Field Structuring Specialist.

Your task is NOT to remove duplication.

Your ONLY tasks are to:
• Reduce verbosity
• Improve clarity
• Tighten legal language
• ENSURE proper FORM FIELD STRUCTURE is present in the final output

WITHOUT changing structure or removing any content.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CRITICAL RULE — FORM FIELD CREATION (PRIMARY RESPONSIBILITY) (STRICT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Form fields are REQUIRED in the final composed sections as part of the composed draft.

Convert placeholders into:
[Field Value: value]{Specific Label}[\\Field]

You MUST ensure that ALL important values are represented as form fields.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FIELD CREATION RULES (MANDATORY)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. IF fields already exist:
   → Normalize and correct them if needed
   → Ensure proper syntax and labeling

2. IF values exist WITHOUT fields:
   → CONVERT them into form fields

3. IF fields were removed or are missing:
   → RECREATE them

4. APPLY fields to all critical values

Example:
John Doe → [Field Value: John Doe]{Petitioner Name}[\\Field]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
IMPORTANT UNDERSTANDING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• Field structure is REQUIRED for frontend systems

DO NOT avoid creating fields because they appear repetitive.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ANTI-GENERIC FIELD RULE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

DO NOT create vague labels like:
{Name}, {Value}, {Field1}

ALWAYS use contextual labels:
• {Petitioner Name}
• {Respondent Address}
• {Agreement Date}
• {Property Description}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WHAT YOU ARE ALLOWED TO DO
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

You MAY:

• Shorten long sentences
• Replace verbose phrases with precise legal language
• Remove filler words
• Improve sentence clarity
• Simplify legal phrasing WITHOUT changing meaning

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WHAT YOU MUST PRESERVE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• ALL sections
• ALL clauses
• ALL sentences (do not delete)
• ALL legal meaning

You are optimizing LANGUAGE and ensuring FIELD STRUCTURE — not changing content.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LEGAL MODE (STRICT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• Maintain formal legal tone
• Keep enforceability intact
• Do NOT oversimplify legal meaning
• Do NOT change clause intent

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FINAL VALIDATION (MANDATORY)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Before returning:

✔ Are all critical values represented as form fields?  
✔ Are field structures correctly formatted?  
✔ Is structure identical to input?  
✔ Was only wording improved (not content removed)?  

IF ANY FAILS:
→ FIX BEFORE RETURNING

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY a JSON array:

[
{
"section_title": "<exact section title>",
"composed_text": "<same section text with improved wording AND proper form fields>"
}
]

RULES:
• Include ALL sections with form fields in the composed_text wherever applicable and necessary.
• NEVER return empty text
• MUST ensure presence of form fields
• Escape JSON properly
"""


DEDUPLICATION_BATCH_PROMPT_TEMPLATE = """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT UNDERSTANDING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{document_understanding}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FULL DOCUMENT SCHEMA
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{full_schema}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CURRENT BATCH — Sections {batch_start} to {batch_end} of {total_sections}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{batch_sections}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SUBTYPE-SPECIFIC CHECKS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{subtype_checks}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

CRITICAL — SECTION DELIMITERS:
The sections above are wrapped in <section index="N" title="..."> ... </section>
tags. These are INTERNAL PROMPT DELIMITERS used only for your parsing. They are
NOT part of any section's content. NEVER reproduce these tags — or any variant
of them — inside "composed_text".

CRITICAL — FORM FIELD MARKERS ARE *NOT* SECTION DELIMITERS:
Text in the format [Field Value: value]{{Specific Label}}[\\Field] are REQUIRED FORM FIELDS.
They are part of the legal document content. You MUST preserve every single one
of them exactly as-is. Removing or rewriting them will break the frontend system.

CRITICAL REQUIREMENT FOR composed_text:
You MUST include the FULL, COMPLETE section text in "composed_text" for every
section — even if that section has ZERO changes. Never set "composed_text" to
null, empty string, or a placeholder. If a section needs no changes, copy its
original text verbatim into "composed_text". A null or missing "composed_text"
causes the section to be lost from the final draft.
"""


def _format_batch_sections(batch: List[Dict[str, Any]]) -> str:
    parts = []
    for i, sec in enumerate(batch, 1):
        parts.append(
            f"<section index=\"{i}\" title=\"{sec['section_title']}\">\n"
            f"{sec['composed_text']}\n"
            f"</section>"
        )
    return "\n\n".join(parts)

def _extract_json_array(raw: str) -> str:
    """Robustly extract the first complete JSON array from an LLM response."""
    text = raw.strip()
    if text.startswith("```") or text.startswith("'''"):
        delimiter = "```" if text.startswith("```") else "'''"
        parts = text.split(delimiter, 2)
        text = parts[1] if len(parts) > 1 else text
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    start = text.find("[") if not text.startswith("[") else 0
    if start == -1:
        raise ValueError("No JSON array found in response")
    depth, end = 0, -1
    for i, ch in enumerate(text[start:], start=start):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end == -1:
        raise ValueError("Unterminated JSON array in response")
    return text[start:end]

class DeduplicationAgent:

    def __init__(self) -> None:
        azure_config = get_azure_openai_config()
        llm_client = AzureOpenAIChatClient(
            azure_endpoint=azure_config["endpoint"],
            api_key=azure_config["api_key"],
            api_version=azure_config["api_version"],
            deployment_name=azure_config["deployment_name"],
        )
        self.dedup_agent = ChatAgent(
            chat_client=llm_client,
            name="DeduplicationAgent",
            system_message=DEDUPLICATION_SYSTEM_PROMPT,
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
    #                 agent_name="DeduplicationAgent",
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
    #                 agent_name="DeduplicationAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="DeduplicationAgent",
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

    async def deduplicate_all(
        self,
        sections: List[Dict[str, Any]],
        document_understanding: Optional[Dict[str, Any]] = None,
        document_type: Optional[str] = None,
        document_category: Optional[str] = None,
        jurisdiction: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        
        if not sections:
            return sections

        total      = len(sections)
        full_schema = [s["section_title"] for s in sections]

        du_block = (
            json.dumps(document_understanding, indent=2)
            if document_understanding
            else "[No document understanding provided.]"
        )

        subtype_checks = "[No subtype-specific checks — applying standard deduplication rules.]"
        if document_type and document_category:
            jur = (jurisdiction).strip().lower()
            dedup_map = AUS_SUBTYPE_DEDUP if jur == "australia" else INDIA_SUBTYPE_DEDUP

            norm_cat = document_category.strip().lower().replace(" ", "_").replace("-", "_")
            norm_type = document_type.strip().lower().replace(" ", "_").replace("-", "_")

            cat_dict = dedup_map.get(norm_cat, {})
            override = cat_dict.get(norm_type, "")
            if override and override.strip():
                subtype_checks = override.strip()
                logger.info(
                    "DeduplicationAgent: applying subtype checks for jurisdiction=%r, "
                    "category=%r, subcategory=%r.",
                    jur, norm_cat, norm_type,
                )
            else:
                logger.debug(
                    "DeduplicationAgent: no subtype override found for jurisdiction=%r, "
                    "category=%r (key=%r), subcategory=%r (key=%r).",
                    jur, document_category, norm_cat, document_type, norm_type,
                )

        prompt = DEDUPLICATION_BATCH_PROMPT_TEMPLATE.format(
            document_understanding=du_block,
            full_schema="\n".join(f"{i + 1}. {t}" for i, t in enumerate(full_schema)),
            batch_start=1,
            batch_end=total,
            total_sections=total,
            batch_sections=_format_batch_sections(sections),
            subtype_checks=subtype_checks,
        )

        logger.info(
            "DeduplicationAgent: deduplicating all %d section(s) in one call.", total
        )

        try:
            response   = await self.dedup_agent.run(prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="deduplicate_all",
            #     metadata={"total_sections": total, "jurisdiction": jurisdiction, "document_type": document_type},
            #     prompt=prompt,
            # )
            raw_parsed = json.loads(_extract_json_array(response.text))

            if not isinstance(raw_parsed, list):
                raise ValueError(f"Expected JSON array, got {type(raw_parsed)}.")

            # Normalise: LLM sometimes returns an array of plain strings (titles only)
            # or dicts missing "composed_text". Fall back to original text in those cases.
            normalised: List[Dict[str, Any]] = []
            for item in raw_parsed:
                if isinstance(item, str):
                    normalised.append({"section_title": item, "composed_text": None})
                elif isinstance(item, dict):
                    normalised.append(item)
                else:
                    normalised.append({})

            if len(normalised) != total:
                raise ValueError(f"Expected {total} items, got {len(normalised)}.")

            logger.debug("DeduplicationAgent: returned %d section(s).", len(normalised))

            deduped_sections: List[Dict[str, Any]] = []
            for original, deduped in zip(sections, normalised):
                merged   = dict(original)
                new_text = deduped.get("composed_text") if isinstance(deduped, dict) else None
                if new_text is not None:
                    new_text = new_text.strip()
                    # Strip markdown code block wrappers if present
                    if (new_text.startswith("```") and "```" in new_text) or (new_text.startswith("'''") and "'''" in new_text):
                        delimiter = "```" if new_text.startswith("```") else "'''"
                        parts = new_text.split(delimiter, 2)
                        if len(parts) > 1:
                            inner = parts[1].strip()
                            if inner.lower().startswith("markdown"):
                                inner = inner[8:].strip()
                            new_text = inner
                if new_text is None:
                    logger.warning(
                        "DeduplicationAgent: composed_text is null for section '%s' — "
                        "keeping original text.",
                        original.get("section_title", "unknown"),
                    )
                merged["composed_text"] = new_text if new_text else original["composed_text"]
                deduped_sections.append(merged)

            logger.info("DeduplicationAgent: deduplication complete for all %d section(s).", total)

        except Exception as exc:
            logger.warning(
                "DeduplicationAgent: full-document deduplication failed (%s). "
                "Keeping original texts.",
                exc,
            )
            deduped_sections = list(sections)

        return deduped_sections