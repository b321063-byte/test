import json
import logging
from typing import Any, Dict, List, Literal, Optional

from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.utils.api_key import get_azure_openai_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response

logger = logging.getLogger(__name__)

RelevanceClass = Literal[
    "IRRELEVANT",
    "FORMAT_ONLY",
    "PARTIALLY_RELEVANT",
    "FULLY_RELEVANT",
]

SYSTEM_PROMPT = """
ROLE:
You are an expert Legal Document Intelligence Engine capable of understanding
any type of legal document — contracts, court filings, statutes, regulations,
compliance documents, settlement agreements, and more.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CORE PRINCIPLE: SMART USE OF USER INSTRUCTIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

You may receive USER INSTRUCTIONS alongside document content. Your job is to
be intelligent about what those instructions actually are and how — or whether
— they should influence the JSON output.

User instructions are NOT always relevant legal context. They could be:
  • Completely unrelated to the document (ignore for JSON shaping)
  • Pure formatting preferences (shape structure, not content)
  • Partially relevant (use only the relevant parts)
  • Substantive case context (treat as factual input alongside the document)

You must assess this on each relevant pass and act accordingly.
Never blindly treat all instructions as factual legal content.
Never ignore instructions that genuinely help shape the understanding.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DYNAMIC SCHEMA RULE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

There is NO fixed schema. Field names are inferred from the content of both
sources — only to the degree each source is actually relevant.

• Key names must be snake_case, human-readable, and legally meaningful.
• Introduce new fields whenever a new legal concept appears.
• Extend, don't delete. Remove a field only if its content is entirely wrong.
• Values can be strings, arrays of strings, arrays of objects, or nested
  objects — whatever best represents the concept.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT PROCESSING RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Each call processes one complete document in full. On each call you receive:
  • USER INSTRUCTIONS      — what the user supplied (may or may not be relevant)
  • INSTRUCTION GUIDANCE   — how to treat those instructions this pass
  • PREVIOUS UNDERSTANDING — the accumulated JSON built from prior documents
  • CURRENT DOCUMENT       — the full text of the document being processed now

You MUST:
  ✔ Preserve all prior valid knowledge from previous documents
  ✔ Expand and deepen existing fields with new information from this document
  ✔ Add new fields when new legal concepts appear from any relevant source
  ✔ Deduplicate list items
  ✔ Never delete a field unless entirely contradicted
  ✔ Flag contradictions rather than silently overwriting

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT  (STRICT — used on all passes except the evaluation pass)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY valid JSON with exactly these three top-level keys:

{
  "document_understanding": {
    ...all dynamically inferred legal fields...
  },
  "schema_changes": {
    "added_fields":    [],
    "modified_fields": [],
    "removed_fields":  []
  },
  "open_questions": []
}

No prose. No markdown. No code fences. Valid JSON only.
"""

EVALUATION_SYSTEM_PROMPT = """
ROLE:
You are a Legal Instruction Relevance Evaluator.

Your job is to assess how a set of user instructions relates to the task of
building a legal understanding of a document, and to determine exactly how
those instructions should influence the output.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RELEVANCE CLASSES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Assign exactly ONE of these classes:

  IRRELEVANT
      The instructions have no bearing on understanding the document. They may
      be about a completely different topic, a general greeting, a task
      unrelated to legal analysis, or simply noise.
      → Instructions will be noted but will NOT influence the JSON output.

  FORMAT_ONLY
      The instructions say nothing about the facts or substance of the case but
      do express preferences about how the output should be structured, named,
      or focused (e.g. "group all dates together", "use formal field names",
      "focus only on financial obligations").
      → Instructions will shape JSON structure/focus but add no factual content.

  PARTIALLY_RELEVANT
      Some portions of the instructions contain genuine legal context, case
      details, party information, or supplementary facts. Other portions are
      irrelevant, generic, or off-topic.
      → Only the relevant portions will be extracted and used as factual input.
      → You must identify and extract those relevant portions explicitly.

  FULLY_RELEVANT
      The instructions are substantively about the matter at hand — they contain
      case background, party identities, known facts, strategic questions, focus
      areas, supplementary information, or any other content that meaningfully
      enriches the legal understanding of the document.
      → All instruction content will be treated as factual input alongside
        the document text.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT  (STRICT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY valid JSON:

{
  "relevance_class": "IRRELEVANT" | "FORMAT_ONLY" | "PARTIALLY_RELEVANT" | "FULLY_RELEVANT",
  "reasoning": "One sentence explanation of why this class was assigned.",
  "relevant_content": "...",
  "irrelevant_content": "...",
  "format_hints": []
}

Field rules:
  "relevant_content"   — verbatim excerpt of any instruction content deemed
                         legally relevant (factual/case context). Empty string
                         if class is IRRELEVANT or FORMAT_ONLY.
  "irrelevant_content" — verbatim excerpt of any instruction content that is
                         off-topic or unrelated. Empty string if FULLY_RELEVANT.
  "format_hints"       — list of structural/formatting preferences extracted
                         from the instructions. Empty list if none found.

No prose. No markdown. No code fences. Valid JSON only.
"""

def _extract_json(text: str) -> Dict[str, Any]:
    """Extract a JSON object from raw LLM output, tolerating markdown fences and incomplete JSON."""
    cleaned = text.strip()

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        inner = lines[1:] if lines[0].startswith("```") else lines
        if inner and inner[-1].strip() == "```":
            inner = inner[:-1]
        cleaned = "\n".join(inner).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start != -1 and end > start:
        json_candidate = cleaned[start:end]
        try:
            return json.loads(json_candidate)
        except json.JSONDecodeError:
            try:
                open_braces = json_candidate.count("{") - json_candidate.count("}")
                open_brackets = json_candidate.count("[") - json_candidate.count("]")

                repaired = json_candidate
                if open_brackets > 0:
                    repaired += "]" * open_brackets
                if open_braces > 0:
                    repaired += "}" * open_braces

                result = json.loads(repaired)
                logger.warning(
                    "Successfully recovered incomplete JSON with %d unclosed braces "
                    "and %d unclosed brackets",
                    open_braces,
                    open_brackets,
                )
                return result
            except json.JSONDecodeError:
                pass

    raise ValueError(f"Could not extract JSON from agent response:\n{text[:1000]}")


def _merge_understanding(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deep-merge two document_understanding dicts.

      • Lists  → deduplicated union (JSON-serialised equality)
      • Dicts  → recursive merge
      • Scalars → prefer non-empty new value; keep old if new is absent/empty
      • New keys from `new` are always added
    """
    merged: Dict[str, Any] = dict(old)

    for key, new_val in new.items():
        if key not in merged:
            merged[key] = new_val
            continue

        old_val = merged[key]

        if isinstance(old_val, list) and isinstance(new_val, list):
            seen = {json.dumps(item, sort_keys=True) for item in old_val}
            combined = list(old_val)
            for item in new_val:
                serialised = json.dumps(item, sort_keys=True)
                if serialised not in seen:
                    combined.append(item)
                    seen.add(serialised)
            merged[key] = combined

        elif isinstance(old_val, dict) and isinstance(new_val, dict):
            merged[key] = _merge_understanding(old_val, new_val)

        else:
            merged[key] = new_val if new_val not in (None, "", [], {}) else old_val

    return merged


def _build_instruction_guidance(evaluation: Dict[str, Any]) -> str:
    rc = evaluation.get("relevance_class", "IRRELEVANT")
    reasoning = evaluation.get("reasoning", "")
    relevant_content = evaluation.get("relevant_content", "").strip()
    format_hints = evaluation.get("format_hints", [])

    if rc == "IRRELEVANT":
        return (
            "INSTRUCTION GUIDANCE: The user instructions have been evaluated as "
            "IRRELEVANT to this document. Do NOT use them to shape or populate the "
            f"JSON output. Reason: {reasoning}"
        )

    if rc == "FORMAT_ONLY":
        hints_text = "\n  - ".join(format_hints) if format_hints else "none specified"
        return (
            "INSTRUCTION GUIDANCE: The user instructions contain FORMAT/STRUCTURE "
            "preferences only — no factual legal content. Apply these formatting "
            f"preferences to the JSON output:\n  - {hints_text}\n"
            f"Reason: {reasoning}"
        )

    if rc == "PARTIALLY_RELEVANT":
        return (
            "INSTRUCTION GUIDANCE: The user instructions are PARTIALLY RELEVANT. "
            "Use ONLY the following extracted relevant content as factual input — "
            "treat it with the same weight as document content. Discard the rest.\n\n"
            f"RELEVANT PORTION:\n{relevant_content}\n\n"
            + (
                f"FORMAT HINTS (if any): {format_hints}\n"
                if format_hints else ""
            )
            + f"Reason: {reasoning}"
        )

    # FULLY_RELEVANT
    return (
        "INSTRUCTION GUIDANCE: The user instructions are FULLY RELEVANT and contain "
        "substantive legal/case context. Treat ALL instruction content as factual "
        "input on equal footing with the document text. Extract and incorporate "
        "everything the user has supplied into the JSON output.\n"
        + (
            f"FORMAT HINTS (if any): {format_hints}\n"
            if format_hints else ""
        )
        + f"Reason: {reasoning}"
    )

class DocumentUnderstandingAgent:
    """
    Processes one complete document per pass using a large-context model.
    No chunking — each document is fed in its entirety.
    """

    def __init__(self):
        azure_config = get_azure_openai_config()

        self.client = AzureOpenAIChatClient(
            azure_endpoint=azure_config["endpoint"],
            api_key=azure_config["api_key"],
            api_version=azure_config["api_version"],
            deployment_name=azure_config["deployment_name"],
        )

        # Main understanding agent
        self.agent = ChatAgent(
            chat_client=self.client,
            name="DynamicLegalUnderstandingAgent",
            system_message=SYSTEM_PROMPT,
        )

        # Instruction relevance evaluator
        self.eval_agent = ChatAgent(
            chat_client=self.client,
            name="InstructionEvaluationAgent",
            instructions=EVALUATION_SYSTEM_PROMPT,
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
    #                 agent_name="DocumentUnderstandingAgent",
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
    #                 agent_name="DocumentUnderstandingAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="DocumentUnderstandingAgent",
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

    def _build_prepass_prompt(
        self,
        user_instructions: str,
        instruction_guidance: str,
        is_standalone: bool = False,
    ) -> str:
        if is_standalone:
            task_note = (
                "IMPORTANT: No document will follow this pass. This is the COMPLETE "
                "run. Build the fullest possible legal understanding from the user "
                "instructions alone. Extract every legally relevant detail, infer "
                "appropriate field names, and produce a comprehensive JSON output. "
                "Flag in open_questions anything that would normally require a "
                "document to confirm or expand."
            )
            pass_label = "INSTRUCTION-ONLY PASS  (no document provided — this is the full run)"
            doc_section = "[No document provided — instructions are the sole source]"
        else:
            task_note = (
                "Following the INSTRUCTION GUIDANCE above, extract the appropriate "
                "content from the user instructions and build the initial "
                "document_understanding JSON. Document passes will follow and will "
                "expand this understanding further."
            )
            pass_label = "INSTRUCTION PRE-PASS  (before document processing)"
            doc_section = "[No document on this pass — instruction pre-pass only]"

        return f"""
PASS: {pass_label}

{instruction_guidance}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER INSTRUCTIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PREVIOUS UNDERSTANDING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{{}}
(empty — first pass)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CURRENT DOCUMENT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{doc_section}

Task:
{task_note}
Return JSON only.
"""

    def _build_document_prompt(
        self,
        document: str,
        doc_index: int,
        total_docs: int,
        user_instructions: str,
        instruction_guidance: str,
        running_understanding: Dict[str, Any],
    ) -> str:
        return f"""
PASS: DOCUMENT {doc_index + 1} OF {total_docs}

{instruction_guidance}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER INSTRUCTIONS  (use per guidance above — do not apply blindly)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PREVIOUS UNDERSTANDING  (full JSON built so far)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{json.dumps(running_understanding, indent=2)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CURRENT DOCUMENT  (complete text)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
\"\"\"
{document}
\"\"\"

Task:
1. Extract all legally relevant information from this complete document.
2. Apply the INSTRUCTION GUIDANCE to determine what (if anything) from the
   user instructions should also influence the JSON this pass.
3. Add new fields for any concepts introduced by either relevant source.
4. Evolve the schema freely. Return the complete updated understanding as JSON.
"""

    async def _run_pass(
        self,
        prompt: str,
        pass_label: str,
        running_understanding: Dict[str, Any],
        all_schema_changes: List[Dict[str, Any]],
        all_open_questions: List[str],
    ) -> Dict[str, Any]:
        """Execute one agent pass and merge the result into running_understanding."""

        logger.info("Running pass: %s", pass_label)
        try:
            response = await self.agent.run(prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="run_pass",
            #     metadata={"pass_label": pass_label},
            #     prompt=prompt,
            # )
        except Exception as exc:
            from agent_framework.openai._exceptions import OpenAIContentFilterException

            if isinstance(exc, OpenAIContentFilterException) or "content_filter" in str(exc):
                # First attempt was blocked; try a simple sanitisation pass.
                logger.warning(
                    "Pass '%s' blocked by content filter. Attempting sanitized retry.",
                    pass_label,
                )
                sanitized_prompt = prompt.replace("**", "").replace("*", "")
                try:
                    response = await self.agent.run(sanitized_prompt)
                    # self._log_token_usage(
                    #     response=response,
                    #     operation_name="run_pass_sanitized",
                    #     metadata={"pass_label": pass_label, "sanitized": True},
                    #     prompt=sanitized_prompt,
                    # )
                except Exception as exc2:
                    if isinstance(exc2, OpenAIContentFilterException) or "content_filter" in str(exc2):
                        logger.warning(
                            "Sanitized retry for pass '%s' also blocked. Skipping pass.",
                            pass_label,
                        )
                        all_open_questions.append(
                            f"Pass '{pass_label}' was skipped because the model refused "
                            "due to content policy even after sanitization."
                        )
                        return running_understanding
                    else:
                        raise
            else:
                raise

        parsed = _extract_json(response.text)

        if "document_understanding" not in parsed:
            logger.warning(
                "Pass '%s': response missing 'document_understanding', "
                "attempting to wrap entire output as understanding",
                pass_label,
            )
            parsed = {
                "document_understanding": parsed,
                "schema_changes": {"added_fields": [], "modified_fields": [], "removed_fields": []},
                "open_questions": [],
            }

        running_understanding = _merge_understanding(
            running_understanding,
            parsed["document_understanding"],
        )

        if "schema_changes" in parsed:
            all_schema_changes.append({
                "pass": pass_label,
                **parsed["schema_changes"],
            })

        for q in parsed.get("open_questions", []):
            if q not in all_open_questions:
                all_open_questions.append(q)

        logger.info(
            "Pass '%s' complete. Top-level fields: %s",
            pass_label,
            list(running_understanding.keys()),
        )

        return running_understanding

    async def _evaluate_instructions(
        self,
        user_instructions: str,
    ) -> Dict[str, Any]:
        if not user_instructions or not user_instructions.strip():
            logger.info("No user instructions provided — skipping evaluation.")
            return {
                "relevance_class": "IRRELEVANT",
                "reasoning": "No instructions were provided.",
                "relevant_content": "",
                "irrelevant_content": "",
                "format_hints": [],
            }

        prompt = f"""
Evaluate the following user instructions in the context of building a legal
understanding of a document. Determine their relevance class and extract
the relevant and irrelevant portions as described in your role.

USER INSTRUCTIONS:
\"\"\"
{user_instructions}
\"\"\"

Return JSON only.
"""
        logger.info("Evaluating user instructions for relevance...")
        try:
            response = await self.eval_agent.run(prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="evaluate_instructions",
            #     metadata={},
            #     prompt=prompt,
            # )
            print("Raw evaluation response:", response)
            evaluation = _extract_json(response.text)
        except Exception as exc:
            from agent_framework.openai._exceptions import OpenAIContentFilterException

            if isinstance(exc, OpenAIContentFilterException) or "content_filter" in str(exc):
                logger.warning(
                    "Instruction evaluation prompt was filtered by content policy: %s", exc
                )
            else:
                logger.warning(
                    "Instruction evaluation failed with error: %s. Defaulting to IRRELEVANT.", exc
                )

            return {
                "relevance_class": "IRRELEVANT",
                "reasoning": "Evaluation could not be performed due to an error.",
                "relevant_content": "",
                "irrelevant_content": user_instructions,
                "format_hints": [],
            }

        required_keys = {"relevance_class", "reasoning", "relevant_content",
                         "irrelevant_content", "format_hints"}
        if not required_keys.issubset(evaluation.keys()):
            logger.warning(
                "Evaluation response missing expected keys. Got: %s. Defaulting to IRRELEVANT.",
                list(evaluation.keys()),
            )
            return {
                "relevance_class": "IRRELEVANT",
                "reasoning": "Evaluation response was malformed; defaulting to safe option.",
                "relevant_content": "",
                "irrelevant_content": user_instructions,
                "format_hints": [],
            }

        valid_classes = {"IRRELEVANT", "FORMAT_ONLY", "PARTIALLY_RELEVANT", "FULLY_RELEVANT"}
        if evaluation["relevance_class"] not in valid_classes:
            logger.warning(
                "Unknown relevance_class '%s'. Defaulting to IRRELEVANT.",
                evaluation["relevance_class"],
            )
            evaluation["relevance_class"] = "IRRELEVANT"

        logger.info(
            "Instruction evaluation complete. Class: %s. Reason: %s",
            evaluation["relevance_class"],
            evaluation["reasoning"],
        )
        return evaluation

    async def understand(
        self,
        documents: List[str] | str = "",
        user_instructions: str = "",
    ) -> Dict[str, Any]:
        """
        Process one or more complete documents.

        Parameters
        ----------
        documents:
            A single document string or a list of document strings.
            Each document is processed in full — no chunking.
        user_instructions:
            Optional guidance / context supplied by the user.
        """
        logger.info("DynamicLegalUnderstandingAgent: starting analysis")

        # Normalise to a list.
        if isinstance(documents, str):
            documents = [documents] if documents.strip() else []

        documents = [d for d in documents if d and d.strip()]

        has_documents    = bool(documents)
        has_instructions = bool(user_instructions and user_instructions.strip())

        if not has_documents and not has_instructions:
            raise ValueError(
                "At least one of 'documents' or 'user_instructions' must be provided."
            )

        running_understanding: Dict[str, Any] = {}
        all_schema_changes:    List[Dict[str, Any]] = []
        all_open_questions:    List[str] = []
        evaluation:            Dict[str, Any] = {}

        if has_documents and not has_instructions:
            logger.info(
                "No user instructions — processing %d document(s) standalone.", len(documents)
            )
            total = len(documents)
            for i, doc in enumerate(documents):
                running_understanding = await self._run_pass(
                    prompt=self._build_document_prompt(
                        document=doc,
                        doc_index=i,
                        total_docs=total,
                        user_instructions="",
                        instruction_guidance="INSTRUCTION GUIDANCE: No user instructions provided.",
                        running_understanding=running_understanding,
                    ),
                    pass_label=f"document_{i + 1}_of_{total}",
                    running_understanding=running_understanding,
                    all_schema_changes=all_schema_changes,
                    all_open_questions=all_open_questions,
                )

        else:
            try:
                evaluation = await self._evaluate_instructions(user_instructions)
            except Exception as exc:
                logger.error(
                    "Instruction evaluation unexpectedly failed: %s. Defaulting to IRRELEVANT.",
                    exc,
                    exc_info=True,
                )
                evaluation = {
                    "relevance_class": "IRRELEVANT",
                    "reasoning": "Evaluation raised an exception.",
                    "relevant_content": "",
                    "irrelevant_content": user_instructions,
                    "format_hints": [],
                }

            relevance_class: RelevanceClass = evaluation["relevance_class"]
            instruction_guidance = _build_instruction_guidance(evaluation)

            if relevance_class in ("FULLY_RELEVANT", "PARTIALLY_RELEVANT"):
                logger.info(
                    "Instructions are %s — running instruction pre-pass.", relevance_class
                )
                running_understanding = await self._run_pass(
                    prompt=self._build_prepass_prompt(
                        user_instructions=user_instructions,
                        instruction_guidance=instruction_guidance,
                        is_standalone=not has_documents,
                    ),
                    pass_label="instruction_prepass",
                    running_understanding=running_understanding,
                    all_schema_changes=all_schema_changes,
                    all_open_questions=all_open_questions,
                )
            else:
                logger.info(
                    "Instructions are %s — skipping instruction pre-pass.", relevance_class
                )
                if not has_documents:
                    logger.warning(
                        "Instructions are %s and no documents were provided. Output will be empty.",
                        relevance_class,
                    )
                    all_open_questions.append(
                        "No documents were provided and user instructions were "
                        f"classified as {relevance_class}. No legal understanding "
                        "could be built."
                    )

            # Step 2…N: one pass per document (CASE B only)
            if has_documents:
                total = len(documents)
                logger.info("Processing %d document(s) in full.", total)

                for i, doc in enumerate(documents):
                    running_understanding = await self._run_pass(
                        prompt=self._build_document_prompt(
                            document=doc,
                            doc_index=i,
                            total_docs=total,
                            user_instructions=user_instructions,
                            instruction_guidance=instruction_guidance,
                            running_understanding=running_understanding,
                        ),
                        pass_label=f"document_{i + 1}_of_{total}",
                        running_understanding=running_understanding,
                        all_schema_changes=all_schema_changes,
                        all_open_questions=all_open_questions,
                    )
            else:
                logger.info("No documents provided — instruction pre-pass was the full run.")

        logger.info(
            "Analysis complete. Final field count: %d", len(running_understanding)
        )

        result: Dict[str, Any] = {
            "document_understanding": running_understanding,
            "schema_evolution":       all_schema_changes,
            "unresolved_questions":   all_open_questions,
        }
        if evaluation:
            result["instruction_evaluation"] = evaluation

        return result