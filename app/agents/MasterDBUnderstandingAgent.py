import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Dict, List, Optional, Tuple
from pathlib import Path
from sentence_transformers import CrossEncoder, SentenceTransformer

from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.utils.api_key import get_azure_openai_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
from app.services.legal_search_service import hybrid_search, get_embedding

logger = logging.getLogger(__name__)

@dataclass
class LegalContextBlock:
    constitutional_provisions: List[str] = field(default_factory=list)
    statutory_obligations:     List[str] = field(default_factory=list)
    legal_principles:          List[str] = field(default_factory=list)
    applicable_grounds:        List[str] = field(default_factory=list)
    raw_statutes:              List[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any([
            self.constitutional_provisions,
            self.statutory_obligations,
            self.legal_principles,
            self.applicable_grounds,
        ])

_KEYWORD_GENERATOR_SYSTEM = """
ROLE:
You are a legal search specialist for Indian law. You receive a structured
description of a legal matter and produce KEYWORD SEARCH QUERIES optimised
for sparse (BM25) retrieval against a statute and case-law database.

OUTPUT RULES — CRITICAL:
- Return ONLY a valid JSON array of strings.
- Each string is a short keyword cluster (4–12 words maximum).
- Do NOT write full sentences or questions.
- Do NOT add any text before or after the JSON array.
- Produce EXACTLY 10 queries — no more, no less.
- Generate ONLY the 10 MOST IMPORTANT legal angles for this matter.
- Each query must target a DIFFERENT legal angle:
    constitutional provisions, specific statutes/acts, procedural rules,
    administrative law doctrines, scheme-specific obligations, penalties,
    liability frameworks, evidence rules, etc.
- QUALITY OVER QUANTITY: Every query must have high precision value.
  Do NOT generate exploratory or tangential queries. Focus on core issues.
- Queries must be specific enough to retrieve exact provisions relevant
  to this matter — not generic ("Indian law" is useless; "Article 226 writ
  High Court mandamus" is useful).
- Order queries by relevance/priority (most important first).

EXAMPLE OUTPUT (for a scholarship delay writ petition):
[
  "Article 226 writ petition High Court mandamus",
  "Article 21 right to education student scholarship",
  "natural justice audi alteram partem government delay",
  "legitimate expectation doctrine administrative law India",
  "Post-Matric Scholarship SC ST guidelines disbursement timeline",
  "Article 14 arbitrary administrative action equality",
  "Right to Education Act student financial assistance",
  "promissory estoppel government representation student",
  "interim relief High Court writ jurisdiction",
  "damages recovery government negligence administrative delay"
]
"""

_KEYWORD_GENERATOR_USER_TMPL = """DOCUMENT_CATEGORY: {category}

DOCUMENT_UNDERSTANDING:
{du_json}

USER_INSTRUCTIONS:
{user_instructions}

Generate keyword search queries to retrieve the statutes, constitutional
provisions, and legal principles most relevant to this matter.
Return ONLY the JSON array — no other text.
"""


_EXTRACTOR_SYSTEM = """
You are a legal intelligence extraction engine. You will receive STATUTE TEXTS
retrieved from a legal database and a DOCUMENT CATEGORY. Your only task is to
read those statute texts and extract four specific lists from them.

YOU ARE NOT COMPOSING A DOCUMENT.
YOU ARE NOT DRAFTING A PETITION.
YOU ARE NOT SUMMARISING THE CASE.
YOU ARE ONLY EXTRACTING WHAT IS ALREADY IN THE STATUTE TEXTS.

YOUR OUTPUT MUST BE EXACTLY THIS JSON STRUCTURE — NOTHING ELSE:

{
  "constitutional_provisions": [],
  "statutory_obligations": [],
  "legal_principles": [],
  "applicable_grounds": []
}

HOW TO FILL EACH LIST:

constitutional_provisions:
  For each constitutional Article mentioned or discussed in the statute texts,
  write one string: "Article [N] — [what it empowers or guarantees] — [how it
  applies to a matter of this category]."
  Example: "Article 226 — Confers power on High Courts to issue writs including
  mandamus against any person or authority — applicable where a public authority
  fails to perform a statutory duty owed to the petitioner."
  If no constitutional Articles appear in the statute texts, return [].

statutory_obligations:
  For each specific statutory duty, scheme obligation, or regulatory requirement
  mentioned in the statute texts, write one string naming the Act/Rule/Scheme
  and the obligation it imposes.
  Example: "Section 3, Right to Education Act, 2009 — imposes a duty on the
  appropriate Government to provide free and compulsory education."
  If no statutory obligations appear in the statute texts, return [].

legal_principles:
  For each named legal doctrine, principle, or rule discussed in the statute
  texts (e.g. natural justice, legitimate expectation, promissory estoppel,
  proportionality), write one string: "[Doctrine name] — [its content as stated
  in the texts] — [how it applies to this document category]."
  If no legal principles appear in the statute texts, return [].

applicable_grounds:
  Using ONLY the constitutional provisions and statutory obligations extracted
  above, draft BECAUSE-style ground paragraphs for a writ petition.
  Each ground: "BECAUSE [respondent conduct] [violates/breaches] [provision from
  constitutional_provisions or statutory_obligations above], [consequence for
  petitioner], [relief therefore justified]."
  Write one ground per provision. If constitutional_provisions and
  statutory_obligations are both empty, return [].

STRICT RULES:
- Output ONLY the JSON object. No text before it. No text after it.
- Do not wrap in markdown code fences.
- Do not add keys not listed above.
- Every string in every list must be grounded in the statute texts provided.
  If the statute texts are thin or irrelevant, the lists will be short or empty.
  That is correct behaviour — do not invent content.
- The JSON must be valid and parseable. No trailing commas.
"""

_EXTRACTOR_USER_TMPL = """DOCUMENT_CATEGORY: {category}

STATUTE_TEXTS_FROM_MASTERDB:
{statute_block}

Extract the four lists from the statute texts above.
Output ONLY the JSON object with keys: constitutional_provisions,
statutory_obligations, legal_principles, applicable_grounds.
No other text. No markdown. No explanation.
"""

class _CrossEncoderReranker:
    _instance: Optional["_CrossEncoderReranker"] = None

    def __init__(self, model_name: str):
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        local_ce_path = str(
            Path(__file__).resolve().parent.parent
            / "open_source_models"
            / "cross_encoder_ms_marco_minilm_l6_v2_dir"
        )

        if not Path(local_ce_path).exists():
            raise FileNotFoundError(
                f"CrossEncoder model directory not found: {local_ce_path}\n"
                "Run save_cross_encoder.py once to generate it."
            )

        self._model = CrossEncoder(local_ce_path, device=device)
        logger.info(
            "MasterDBUnderstandingAgent: CrossEncoder loaded '%s' on %s",
            model_name, device,
        )

    @classmethod
    def get(cls, model_name: str = "/app/open_source_models/cross-encoder-ms-marco-MiniLM-L-6-v2") -> "_CrossEncoderReranker":
        if cls._instance is None:
            cls._instance = cls(model_name)
        return cls._instance

    def rerank(
        self,
        query: str,
        documents: List[str],
        top_k: int,
    ) -> List[Tuple[int, float]]:
        if not documents:
            return []
        pairs  = [(query, doc) for doc in documents]
        scores = self._model.predict(pairs)
        ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]

class MasterDBUnderstandingAgent:
    _STATUTE_CHARS_FOR_RERANK: int = 1500
    _RERANK_QUERY_CHARS: int = 3200

    def __init__(
        self,
        reranker_model: str = "/app/open_source_models/cross-encoder-ms-marco-MiniLM-L-6-v2",
        retrieval_top_k: int = 10,
        rerank_top_k: int = 5,
    ):
        azure_config = get_azure_openai_config()
        llm_client = AzureOpenAIChatClient(
            azure_endpoint  = azure_config["endpoint"],
            api_key         = azure_config["api_key"],
            api_version     = azure_config["api_version"],
            deployment_name = azure_config["deployment_name"],
        )

        self._keyword_agent = ChatAgent(
            chat_client    = llm_client,
            name           = "MasterDBKeywordGeneratorAgent",
            system_message = _KEYWORD_GENERATOR_SYSTEM,
        )
        self._extractor_agent = ChatAgent(
            chat_client    = llm_client,
            name           = "MasterDBExtractorAgent",
            system_message = _EXTRACTOR_SYSTEM,
        )

        self._reranker       = _CrossEncoderReranker.get(reranker_model)
        self._retrieval_top_k = retrieval_top_k
        self._rerank_top_k    = rerank_top_k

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
    #                 agent_name="MasterDBUnderstandingAgent",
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
    #                 agent_name="MasterDBUnderstandingAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="MasterDBUnderstandingAgent",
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

    async def _generate_keyword_queries(
        self,
        category: str,
        document_understanding: Dict[str, Any],
        user_instructions: str,
    ) -> List[str]:
        prompt = _KEYWORD_GENERATOR_USER_TMPL.format(
            category        = category,
            du_json         = json.dumps(document_understanding, indent=2),
            user_instructions = user_instructions.strip() or "(none)",
        )
        try:
            response = await self._keyword_agent.run(prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="generate_keyword_queries",
            #     metadata={"category": category},
            #     prompt=prompt,
            # )
            raw = response.text.strip()

            if raw.startswith("```"):
                lines = raw.splitlines()
                start = 1
                end   = len(lines) - 1 if lines[-1].strip() == "```" else len(lines)
                raw   = "\n".join(lines[start:end]).strip()
            queries = json.loads(raw)

            if not isinstance(queries, list) or not queries:
                raise ValueError("Non-list or empty query response")
            queries = [str(q).strip() for q in queries if str(q).strip()]

            # ENFORCE: Limit to exactly 10 queries, no more no less
            MAX_QUERIES = 10
            if len(queries) > MAX_QUERIES:
                logger.warning(
                    "MasterDBUnderstandingAgent: LLM generated %d queries (max=%d). "
                    "Truncating to top %d to control cost/latency.",
                    len(queries), MAX_QUERIES, MAX_QUERIES
                )
                queries = queries[:MAX_QUERIES]
            elif len(queries) < MAX_QUERIES:
                logger.warning(
                    "MasterDBUnderstandingAgent: LLM generated only %d queries (expected %d). "
                    "Consider reducing template complexity.",
                    len(queries), MAX_QUERIES
                )

            logger.info(
                "MasterDBUnderstandingAgent: generated %d keyword queries (limit=%d)",
                len(queries), MAX_QUERIES
            )
            # Log individual queries for diagnostics
            for i, q in enumerate(queries, 1):
                logger.debug(f"  Query {i}/{len(queries)}: {q}")
            print(f"Generated keyword queries ({len(queries)}/{MAX_QUERIES}):\n{json.dumps(queries, indent=2)}")
            
            return queries
        
        except Exception as exc:
            logger.warning(
                "MasterDBUnderstandingAgent: keyword generation failed: %s. "
                "Using fallback query.", exc,
            )
            # Fallback: build a single query from the most content-rich
            # top-level fields without hardcoding any field names.
            return [self._fallback_query(category, document_understanding)]

    @staticmethod
    def _fallback_query(
        category: str,
        document_understanding: Dict[str, Any],
    ) -> str:
        """
        Build a single keyword query from the longest top-level string values
        in document_understanding — no field names hardcoded.
        """
        candidates = []
        for v in (document_understanding or {}).values():
            if isinstance(v, str) and len(v) > 10:
                candidates.append(v.strip())
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and len(item) > 10:
                        candidates.append(item.strip())
        # Sort by length descending (longer = more content)
        candidates.sort(key=len, reverse=True)
        selected = " ".join(c[:120] for c in candidates[:3])
        return f"{category} {selected}"[:400]

    # ── Stage 2: hybrid retrieval + cross-encoder reranking ──────────────────

    @staticmethod
    def _build_rerank_query(keyword_queries: List[str]) -> str:
        """
        Build the cross-encoder rerank query from the keyword queries themselves.

        The keyword queries are legal-angle-focused strings generated by the LLM
        (e.g. "Article 226 writ petition High Court mandamus", "legitimate
        expectation doctrine administrative law India"). Concatenating them
        produces a query that is dense with the exact legal concepts we want the
        cross-encoder to match against statute texts.

        This is deliberately NOT built from document_understanding because that
        contains case facts (party names, dates, procedural history) which would
        cause the cross-encoder to select statutes that mention Delhi HC procedure
        and party-name matches rather than statutes containing the substantive
        constitutional provisions and doctrines the extractor needs.
        """
        combined = " | ".join(q.strip() for q in keyword_queries if q.strip())
        return combined[:1200]

    def _retrieve_and_rerank(
        self,
        keyword_queries: List[str],
        category: str,
        document_understanding: Dict[str, Any],
        user_instructions: str,
        jurisdiction: str,
    ) -> List[str]:
        """
        Run hybrid_search() for each keyword query, deduplicate by id,
        cross-encoder rerank the pool against the keyword queries (not case
        facts), and return the top_k statute texts.
        
        OPTIMIZATION: Since we now enforce exactly 10 queries with retrieval_top_k=10,
        we expect ~100 documents before dedup. Set early-exit at 80 documents to avoid
        wasteful retrieval of remaining queries when we already have good coverage.
        The reranker will select top_k=5 from the pool anyway.
        """
        # ── Retrieval ─────────────────────────────────────────────────────────
        seen_ids: set        = set()
        all_hits: List[Dict] = []
        
        # Early-exit threshold: Stop after collecting enough documents
        # With 10 queries × 10 per query, we'd get ~100. Exit at 80 to save cost.
        EARLY_EXIT_THRESHOLD = 80

        for i, query in enumerate(keyword_queries, 1):
            # OPTIMIZATION: Early exit if pool is large enough
            if len(all_hits) >= EARLY_EXIT_THRESHOLD:
                logger.info(
                    "MasterDBUnderstandingAgent: early exit triggered at query %d/%d "
                    "(pool size=%d >= threshold=%d). Skipping remaining %d queries. "
                    "Cost saved: ~%d%%",
                    i, len(keyword_queries), len(all_hits), EARLY_EXIT_THRESHOLD,
                    len(keyword_queries) - i,
                    int((len(keyword_queries) - i) / len(keyword_queries) * 100)
                )
                break
            
            try:
                embedding = get_embedding(query)
                hits = hybrid_search(
                    user_query      = query,
                    query_embedding = embedding,
                    jurisdiction    = jurisdiction,
                    top_k           = self._retrieval_top_k,
                    use_filters     = False,   # want broad recall; reranker handles precision
                )
                for hit in hits:
                    hit_id = hit.get("id")
                    if hit_id and hit_id not in seen_ids:
                        seen_ids.add(hit_id)
                        all_hits.append(hit)
            except Exception as exc:
                logger.warning(
                    "MasterDBUnderstandingAgent: retrieval failed for query %d/%d '%s': %s",
                    i, len(keyword_queries), query[:80], exc,
                )

        if not all_hits:
            logger.warning(
                "MasterDBUnderstandingAgent: no results from any keyword query."
            )
            return []

        logger.info(
            "MasterDBUnderstandingAgent: %d deduplicated statute hits from %d queries executed",
            len(all_hits), min(i, len(keyword_queries)),
        )

        # ── Cross-encoder reranking ───────────────────────────────────────────
        # Rerank query is built from the keyword queries (legal concepts),
        # NOT from document_understanding (case facts).
        rerank_query = self._build_rerank_query(keyword_queries)

        statute_texts = [
            (hit.get("text") or "")[:self._STATUTE_CHARS_FOR_RERANK]
            for hit in all_hits
        ]

        ranked = self._reranker.rerank(
            query     = rerank_query,
            documents = statute_texts,
            top_k     = self._rerank_top_k,
        )

        selected = [statute_texts[idx] for idx, _score in ranked if statute_texts[idx].strip()]

        logger.info(
            "MasterDBUnderstandingAgent: %d statutes selected after reranking "
            "(top_k=%d, pool=%d)",
            len(selected), self._rerank_top_k, len(all_hits),
        )
        return selected

    # ── Stage 3: legal principle extraction ──────────────────────────────────

    async def _extract_legal_principles(
        self,
        category: str,
        document_understanding: Dict[str, Any],
        statute_texts: List[str],
    ) -> LegalContextBlock:
        statute_block = "\n\n---\n\n".join(
            f"[Statute {i + 1}]\n{text}"
            for i, text in enumerate(statute_texts)
        )
        prompt = _EXTRACTOR_USER_TMPL.format(
            category      = category,
            statute_block = statute_block,
        )
        try:
            response = await self._extractor_agent.run(prompt)
            # self._log_token_usage(
            #     response=response,
            #     operation_name="extract_legal_principles",
            #     metadata={"category": category, "statute_count": len(statute_texts)},
            #     prompt=prompt,
            # )
            print(f"Raw extractor response:\n{response.text[:10000]}")  # Debug log for raw response
            raw = response.text.strip()

            logger.debug(
                "MasterDBUnderstandingAgent extractor raw (first 300): %s", raw[:300]
            )

            # Strip markdown fences robustly — handle ```json, ``` json, ``` alone
            if raw.startswith("```"):
                lines = raw.splitlines()
                # First line is the fence opener (```json or just ```)
                # Last line is the fence closer (```) if present
                start = 1
                end   = len(lines) - 1 if lines[-1].strip() == "```" else len(lines)
                raw   = "\n".join(lines[start:end]).strip()
                # Some models write "json\n{..." on the first content line
                if raw.lower().startswith("json"):
                    raw = raw[4:].strip()

            # Guard: if the LLM still returned something that isn't a JSON
            # object, log it and return empty rather than crashing the pipeline.
            if not raw.startswith("{"):
                logger.warning(
                    "MasterDBUnderstandingAgent: extractor did not return a JSON "
                    "object. First 400 chars of response:\n%s",
                    raw[:400],
                )
                return LegalContextBlock(raw_statutes=statute_texts)

            data = json.loads(raw)

            # Validate keys exist and are lists; fall back to empty list if not.
            def _safe_list(key: str) -> List[str]:
                val = data.get(key)
                if isinstance(val, list):
                    return [str(v).strip() for v in val if str(v).strip()]
                return []

            block = LegalContextBlock(
                constitutional_provisions = _safe_list("constitutional_provisions"),
                statutory_obligations     = _safe_list("statutory_obligations"),
                legal_principles          = _safe_list("legal_principles"),
                applicable_grounds        = _safe_list("applicable_grounds"),
                raw_statutes              = statute_texts,
            )
            logger.info(
                "MasterDBUnderstandingAgent: extracted — "
                "%d constitutional | %d statutory | %d principles | %d grounds",
                len(block.constitutional_provisions),
                len(block.statutory_obligations),
                len(block.legal_principles),
                len(block.applicable_grounds),
            )
            return block

        except json.JSONDecodeError as exc:
            logger.warning(
                "MasterDBUnderstandingAgent: JSON parse failed: %s. "
                "Raw response (first 600):\n%s",
                exc, response.text[:600] if 'response' in dir() else "(no response)",
            )
            return LegalContextBlock(raw_statutes=statute_texts)
        except Exception as exc:
            logger.warning(
                "MasterDBUnderstandingAgent: extraction LLM call failed: %s. "
                "Returning partial block with raw statutes only.",
                exc,
            )
            return LegalContextBlock(raw_statutes=statute_texts)

    # ── Public API ────────────────────────────────────────────────────────────

    async def build_legal_context(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        jurisdiction: str,
        user_instructions: str = "",
    ) -> LegalContextBlock:
        """
        Full pipeline: keyword generation → retrieval → reranking → extraction.
        Returns a LegalContextBlock. If any stage fails gracefully, an empty
        or partial block is returned rather than raising, so the composer
        can continue without legal enrichment rather than failing entirely.
        
        Args:
            document_understanding: The parsed document context
            category: The document category
            jurisdiction: 'india' or 'australia' (required)
            user_instructions: Optional additional instructions
        """
        # Stage 1
        keyword_queries = await self._generate_keyword_queries(
            category               = category,
            document_understanding = document_understanding,
            user_instructions      = user_instructions,
        )

        # Stage 2
        statute_texts = self._retrieve_and_rerank(
            keyword_queries        = keyword_queries,
            category               = category,
            document_understanding = document_understanding,
            user_instructions      = user_instructions,
            jurisdiction           = jurisdiction,
        )

        if not statute_texts:
            logger.warning(
                "MasterDBUnderstandingAgent: no statutes retrieved — "
                "returning empty LegalContextBlock."
            )
            return LegalContextBlock()

        # Stage 3
        return await self._extract_legal_principles(
            category               = category,
            document_understanding = document_understanding,
            statute_texts          = statute_texts,
        )


# ─────────────────────────────────────────────────────────────────────────────
# Formatter — called by DocumentComposerAgent to inject context into prompts
# ─────────────────────────────────────────────────────────────────────────────

def format_legal_context_block(block: LegalContextBlock) -> str:
    """
    Render a LegalContextBlock as a prompt section string.
    Returns an empty string if the block is empty, so callers can skip
    the entire block cleanly with `if legal_context_str:`.
    """
    if block.is_empty():
        return ""

    parts: List[str] = []
    parts.append(
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "LEGAL ENRICHMENT (from MasterDB)\n"
        "(EVERY argument in this section MUST be anchored to a provision below.\n"
        " Do not introduce any legal claim that is not grounded here.)\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    )

    if block.constitutional_provisions:
        parts.append("CONSTITUTIONAL PROVISIONS:")
        for item in block.constitutional_provisions:
            parts.append(f"  • {item}")

    if block.statutory_obligations:
        parts.append("\nSTATUTORY OBLIGATIONS:")
        for item in block.statutory_obligations:
            parts.append(f"  • {item}")

    if block.legal_principles:
        parts.append("\nLEGAL PRINCIPLES & DOCTRINES:")
        for item in block.legal_principles:
            parts.append(f"  • {item}")

    if block.applicable_grounds:
        parts.append("\nAPPLICABLE GROUNDS (ready to embed in Grounds section):")
        for i, ground in enumerate(block.applicable_grounds, 1):
            parts.append(f"  [{i}] {ground}")

    parts.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    return "\n".join(parts)