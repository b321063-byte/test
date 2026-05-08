import asyncio
import json
import logging
import os
import re
from enum import Enum
from pathlib import Path
from typing import Dict, List, Any, Tuple, Optional

from sentence_transformers import CrossEncoder

from dotenv import load_dotenv

from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from app.utils.api_key import get_azure_openai_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response

from app.services.historical_index_service import get_historical_index_service

from app.agents.MasterDBUnderstandingAgent import (
    MasterDBUnderstandingAgent,
    LegalContextBlock,
    format_legal_context_block,
)

logger = logging.getLogger(__name__)

load_dotenv()

class ReviewMode(str, Enum):
    COMPLIANCE  = "compliance"
    STYLE_GUIDE = "style_guide"
    STRENGTH    = "strength"
    BIAS        = "bias"


class FindingPriority(str, Enum):
    NECESSARY   = "necessary"
    RECOMMENDED = "recommended"
    OPTIONAL    = "optional"


_MODE_INSTRUCTIONS: Dict[str, str] = {

    ReviewMode.COMPLIANCE: """
        ── ACTIVE MODE: COMPLIANCE & JURISDICTION REVIEW ───────────────────────
        You are performing a COMPLIANCE review. Focus exclusively on:

        1. JURISDICTION DETECTION & CROSS-BORDER ALIGNMENT
           - Based on the parties, business operations, and governing law clause,
             identify ALL applicable jurisdictions (primary and secondary).
           - For cross-border contracts (e.g., an Indian company contracting with a
             European entity), identify obligations from BOTH legal systems and flag
             where the draft fails to address either set.
           - If no jurisdiction is specified in the draft or the JURISDICTION field,
             apply general common-law standards and state that assumption clearly.

        2. JURISDICTION-SPECIFIC MANDATORY RULES
           - Flag clauses or omissions that violate the mandatory legal standards of
             each identified jurisdiction.
           - Examples: mandatory notice periods, statutory liability caps, required
             recitals, prescribed limitation language, cooling-off rights,
             consumer protection obligations.

        3. REGULATORY GAPS
           - GDPR (EU/UK): data subject rights, lawful basis for processing, DPA
             appointment, breach notification obligations, Article 28 processor clauses.
           - CCPA (California): consumer rights disclosure, opt-out mechanisms,
             data sale prohibitions where applicable.
           - HIPAA (USA): PHI handling, Business Associate Agreement, minimum
             necessary standard.
           - SEBI (India): securities transaction disclosures, insider trading
             restrictions, regulatory filings.
           - Employment law: anti-discrimination language, minimum wage compliance,
             wrongful termination triggers, restrictive covenant enforceability.
           - Sector-specific rules relevant to CATEGORY.

        4. RISKY CLAUSES
           - Unlimited or uncapped liability.
           - Unrestricted or overly broad indemnification.
           - Unilateral amendment rights without notice.
           - Assignment without counterparty consent.
           - Automatic renewal with no opt-out mechanism.
           - Liquidated damages exceeding statutory limits.
           - Exclusion of consequential loss in consumer-facing contracts.

        5. PRECEDENT GROUNDING
           - Every finding MUST cite the most relevant judgement or statute from the
             JUDGEMENT REFERENCES block.
           - Include: name, citation, one-sentence relevance statement.
           - If no reference applies, set "precedent_reference": null.

        PRIORITY ASSIGNMENT:
           - necessary   → clause violates a mandatory statutory rule or creates direct
                           legal liability if left unchanged.
           - recommended → clause deviates from best practice or standard regulatory
                           expectation but is not strictly unlawful.
           - optional    → minor compliance refinement with no material risk impact.

        OUTPUT ARRAY KEY: "compliance_findings"
    """,

    ReviewMode.STYLE_GUIDE: """
        ── ACTIVE MODE: STYLE GUIDE REVIEW ─────────────────────────────────────
        You are performing a STYLE GUIDE review. Focus exclusively on:

        IMPORTANT: You are provided with HISTORICAL DRAFT REFERENCES below — excerpts
        from similar contracts of the same category stored in the master database.
        Use these as benchmarks for terminology norms, clause phrasing conventions,
        and structural patterns expected in this document type.

        1. TERMINOLOGY CONSISTENCY
           - Identify all defined or recurring terms (party names, key concepts).
           - Flag every deviation (e.g. "ABC Corp" vs "ABC Corporation", "Agreement"
             vs "Contract", "Supplier" vs "Vendor").
           - Compare against terminology used in the HISTORICAL DRAFT REFERENCES and
             note where the current draft deviates from established norms for this
             document type.
           - Report both occurrences with surrounding sentence as context.

        2. NUMBERING & CROSS-REFERENCES
           - Detect misnumbered clauses or sub-clauses.
           - Detect references to clause numbers that do not exist in the draft
             (e.g. "as per Clause 9.4" when 9.4 is absent).

        3. FORMATTING UNIFORMITY
           - Inconsistent heading capitalisation or levels.
           - Mixed bullet / numbering styles within the same section.
           - Misaligned indentation or irregular spacing between clauses.
           - Compare structural layout against HISTORICAL DRAFT REFERENCES to identify
             deviations from the expected format for this document category.

        4. LANGUAGE CLARITY & FLOW
           - Ambiguous phrases open to more than one reasonable interpretation.
           - Run-on sentences or legalese that obscures the intended meaning.
           - Redundant or repetitive clauses / sentences that add no legal value.
           - Passive voice where active voice would clarify obligation or right
             (e.g. "Payment shall be made" → "The Client shall pay").
           - Overly complex sentence structures reducible without losing precision.
           - Poor sentence flow or abrupt transitions between clauses.

        5. DATE & AMOUNT CONSISTENCY
           - Same figures (monetary amounts, deadlines, durations) stated differently
             in different sections of the draft.

        PRIORITY ASSIGNMENT:
           - necessary   → error causes genuine ambiguity or makes a clause
                           unenforceable (e.g. undefined cross-reference).
           - recommended → inconsistency reduces professionalism or could cause
                           counterparty confusion.
           - optional    → stylistic preference with no material legal impact.

        OUTPUT ARRAY KEY: "style_findings"
    """,

    ReviewMode.STRENGTH: """
        ── ACTIVE MODE: STRENGTH REVIEW ────────────────────────────────────────
        You are performing a STRENGTH review. Focus exclusively on:

        IMPORTANT: You are provided with HISTORICAL DRAFT REFERENCES below — excerpts
        from similar contracts of the same category stored in the master database.
        Use these as the benchmark for what clauses, provisions, and obligations are
        standard and expected for this document type. Flag anything present in the
        historical drafts that is absent or materially weaker in the current draft.

        1. MISSING STANDARD CLAUSES
           - Based on CATEGORY and the HISTORICAL DRAFT REFERENCES, determine every
             standard clause the document MUST contain: Definitions, Force Majeure,
             Confidentiality, Dispute Resolution, Governing Law, Warranties, Indemnity,
             Termination, Entire Agreement, Severability, Notice, Counterparts, Signatures.
           - Flag every mandatory clause that is entirely absent.
           - Flag sections that have a heading but no substantive body content.
           - If a clause appears in multiple HISTORICAL DRAFT REFERENCES but is absent
             here, treat it as necessary.

        2. MISSING INDUSTRY-SPECIFIC PROVISIONS
           - Data protection / GDPR processor clauses (technology / SaaS contracts).
           - IP ownership and work-for-hire language (creative / consultancy agreements).
           - Non-solicitation and non-compete enforceability (employment contracts).
           - Step-in rights and cure periods (construction / outsourcing agreements).
           - Audit rights (financial / regulated-sector contracts).

        3. UNDEFINED OR INCOMPLETE TERMS
           - Any capitalised term used in the body but not defined in a Definitions
             clause (e.g. "Services", "Deliverables", "Intellectual Property",
             "Confidential Information").

        4. WEAK CONTRACTUAL OBLIGATIONS
           - "Best efforts" / "reasonable endeavours" where "shall" is legally required.
           - Vague timelines ("promptly", "reasonable time") where a fixed period
             is essential.
           - Non-binding language inside clauses that must create enforceable obligations.
           - Obligations without a corresponding remedy or consequence for breach.
           - Where the HISTORICAL DRAFT REFERENCES contain stronger language for the
             same obligation, flag the current draft's version as weak and cite the
             stronger phrasing.

        5. OVERLY AGGRESSIVE TERMS
           - Unlimited liability exposure with no cap.
           - Unrestricted indemnity with no carve-outs.
           - Unilateral termination for convenience with no notice period.
           - Penalty clauses disproportionate to likely loss.

        6. PRECEDENT GROUNDING
           - Where a missing clause or weak obligation has been litigated, cite the
             most relevant judgement from the JUDGEMENT REFERENCES block.
           - If no reference applies, set "precedent_reference": null.

        PRIORITY ASSIGNMENT:
           - necessary   → clause is absent or fatally weak, creating a legal gap
                           or direct enforceability risk.
           - recommended → clause exists but is weaker than market standard and
                           should be strengthened.
           - optional    → minor drafting improvement with low risk impact.

        OUTPUT ARRAY KEY: "strength_findings"
    """,

    ReviewMode.BIAS: """
        ── ACTIVE MODE: BALANCED / BIASED CLAUSE ASSESSMENT ────────────────────
        You are performing a BIAS review. Focus exclusively on:

        0. PRE-SCAN: DOCUMENT ROLE MAP  ← MANDATORY FIRST STEP
        Before scanning any clause, identify and record:
            a) DOCUMENT TYPE — e.g. bilateral contract, legal notice, demand
                letter, court order, employment agreement, loan deed, etc.
            b) DRAFTING PARTY — the entity or counsel who authored this document.
            c) REPRESENTED PARTY — the party whose interests the drafter advances.
            d) RECIPIENT / ADDRESSEE — the person or entity the document is
                addressed or served upon (e.g. "Mr. Aryan" in a legal notice is
                the RECIPIENT, NOT a favoured party — do NOT treat addressees as
                represented parties).
            e) REFERENCED THIRD PARTIES — witnesses, guarantors, sureties,
                notaries, arbitrators, or merely named individuals. These persons
                are NOT part of the bias axis.

        BIAS AXIS: Only the relationship between the REPRESENTED PARTY and
        the RECIPIENT / COUNTERPARTY creates a bias axis that this review
        assesses. Addressees and third parties are excluded from bias_toward.

        NOTE ON UNILATERAL DOCUMENTS: Legal notices, demand letters, summons,
        and court orders are inherently directional — they are sent FROM one
        party TO another. Structural asymmetry in these documents is EXPECTED
        and must NOT be flagged as bias unless a specific clause is
        disproportionately punitive beyond what the document type warrants.

        1. CLAUSE-LEVEL FAIRNESS SCAN
        - Scan every substantive clause individually.
        - For each clause, determine whether it is:
            • balanced   — fair and neutral between the represented party
                            and the counterparty / recipient.
            • biased     — materially favouring one party over the other
                            beyond what the document type warrants.
        - Only report clauses that are genuinely biased. Do not report:
            • balanced clauses
            • clauses that are asymmetric because the document is
                inherently one-directional (notices, demand letters, orders)
            • clauses mandated by statute where the drafter has no discretion

        2. BIAS SCOPE — flag any of the following categories if present:
        a) COMMERCIAL CLAUSE BIAS
            - Unlimited or one-sided indemnity with no reciprocal carve-outs.
            - Unilateral termination for convenience with no notice obligation.
            - Liability cap that applies only to one party.
            - Penalty or liquidated damages clause with no corresponding
                right for the counterparty.
            - Automatic renewal binding only one party.
            - Unilateral amendment rights without counterparty consent.

        b) PROCEDURAL / DISPUTE RESOLUTION BIAS
            - Arbitration seat or court jurisdiction fixed exclusively at the
                drafter's home city when the counterparty is in a different city
                and no legitimate reason is stated.
            - Limitation period shortened only for claims by the counterparty.
            - Mandatory expert appointment controlled solely by one party.

        c) INFORMATION ASYMMETRY BIAS
            - All disclosure, reporting, and audit obligations fall on one party
                with no reciprocal transparency obligations on the other.
            - Representations and warranties required only from the counterparty.

        d) INSTITUTIONAL / STATE-CITIZEN BIAS (government documents)
            - Provisions that waive citizen rights beyond what the statute permits.
            - Clauses that impose obligations on citizens without corresponding
                State accountability.

        e) LANGUAGE BIAS
            - Archaic or gendered language that disadvantages a party or class
                (e.g. defaulting to masculine pronouns for one role, feminine for
                another, in a way that encodes a power imbalance).
            - Deliberately complex legalese used only in clauses that bind the
                counterparty, while obligations on the represented party are stated
                in plain language.

        3. FALSE-POSITIVE SUPPRESSION — DO NOT FLAG:
        - Use of honorifics (Mr., Ms., Dr., Shri, Smt.) for any named person.
        - Naming a recipient, addressee, or noticee in a legal notice or
            demand letter (e.g. "To: Mr. Aryan, ...").
        - Standard recitals and whereas clauses that identify the parties.
        - Defined terms that merely label a party ("the Borrower", "the Tenant",
            "the Licensor") — the label alone is not bias.
        - Gendered pronouns used consistently and in reference to a specific
            named individual (not a role).
        - Jurisdiction or governing law clauses that select a single forum —
            this is standard drafting practice, not inherent bias, unless the
            selected forum is plainly unreasonable for the counterparty.
        - Mandatory statutory language the drafter cannot alter.
        - Clauses that appear one-sided solely because the document type is
            inherently directional.

        4. BIAS LABELLING
        - Every biased finding MUST include a "bias_toward" field identifying
            the REPRESENTED PARTY using its designation from the draft
            (e.g. "Licensor", "Employer", "Service Provider", "Lender").
        - Do NOT populate "bias_toward" with the name of an addressee,
            recipient, or third-party reference.

        5. ANALYSIS DETAIL
        - Explain precisely why the clause is biased: which words, terms, or
            omissions create the imbalance.
        - State which category from Section 2 (a–e) the bias falls under.
        - Reference comparable market-standard or statutory language where
            relevant (cite Indian statutes such as the Indian Contract Act 1872,
            Transfer of Property Act 1882, or Arbitration and Conciliation Act
            1996 where applicable).

        6. SUGGESTED REBALANCING
        - For each biased clause, provide:
            a) A neutral / market-standard redline alternative in the
                "redline" object.
            b) A practical drafting note in "drafting_note" explaining:
                "If representing [represented party], you may wish to retain
                this. If representing [counterparty], consider [specific
                change]."

        7. PRIORITY ASSIGNMENT
        - necessary   → bias creates a direct legal or financial risk for the
                        disadvantaged party (e.g. unlimited one-sided indemnity,
                        unilateral termination with no notice, waiver of
                        statutory rights).
        - recommended → bias is commercially significant and likely to cause
                        friction in negotiation or challenge in court.
        - optional    → mild imbalance unlikely to be contested but worth
                        noting for completeness.

        OUTPUT ARRAY KEY: "bias_findings"
    """,
}

_SEPARATOR = "%%REVIEW_SEPARATOR%%"

def _mode_output_rules(mode: ReviewMode) -> str:
    prefix_map = {
        ReviewMode.COMPLIANCE:  "C",
        ReviewMode.STYLE_GUIDE: "SG",
        ReviewMode.STRENGTH:    "ST",
        ReviewMode.BIAS:        "B",
    }
    key_map = {
        ReviewMode.COMPLIANCE:  "compliance_findings",
        ReviewMode.STYLE_GUIDE: "style_findings",
        ReviewMode.STRENGTH:    "strength_findings",
        ReviewMode.BIAS:        "bias_findings",
    }
    prefix = prefix_map[mode]
    key    = key_map[mode]

    extra_fields = ""
    if mode == ReviewMode.BIAS:
        extra_fields = """
        "bias_toward"         : str,   // Party name that the clause favours
        "drafting_note"       : str,   // Practical note: "If representing X..."
"""

    return f"""
    ================================================================
    OUTPUT RULES  (NON-NEGOTIABLE)
    ================================================================

    ── FINDING STRUCTURE ────────────────────────────────────────────
    Every finding object MUST contain ALL of these fields:
    {{
        "finding_id"          : str,    // Prefix + zero-padded sequence e.g. "{prefix}-001"
        "issue_type"          : str,    // Short label e.g. "Missing Clause", "Biased Term"
        "priority"            : str,    // EXACTLY one of: "necessary" | "recommended" | "optional"
        "location"            : str,    // Section heading or first 10 words of relevant clause
        "description"         : str,    // Clear plain-English explanation of the issue{extra_fields}
        "redline"             : {{       // Include whenever a textual fix is possible
            "original_text"   : str,   // Exact verbatim text from draft (max 200 chars)
            "suggested_text"  : str,   // Replacement or addition
            "reason"          : str    // One-sentence rationale
        }} | null,
        "precedent_reference" : {{       // Required for Compliance and Strength modes
            "name"            : str,
            "citation"        : str,
            "jurisdiction"    : str,
            "relevance"       : str    // One sentence
        }} | null
    }}

    ── OUTPUT SCHEMA ────────────────────────────────────────────────
    {{
        "review_mode"         : "{mode.value}",
        "total_findings"      : int,
        "necessary_count"     : int,
        "recommended_count"   : int,
        "optional_count"      : int,
        "auto_fixable_count"  : int,
        "{key}"               : [ <finding>, ... ]
    }}

    ── FORMAT ───────────────────────────────────────────────────────
    - Return EXACTLY two sections separated by the token: {_SEPARATOR}
    - Section 1: plain-prose human-readable summary (no markdown, no bullets).
    - Section 2: valid parseable JSON matching the schema above.
    - Do NOT add any text before Section 1 or after Section 2.
    - finding_id values MUST be unique within the array.
    - "priority" MUST be exactly one of the three values above — no other values.
    - Do NOT include confidence score or severity level in any finding.
    """

class Reranker:
    _instance: Optional["Reranker"] = None

    def __init__(self) -> None:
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
        self.model = CrossEncoder(local_ce_path, device=device)
        logger.info("Reranker: CrossEncoder loaded from %s on %s", local_ce_path, device)

    @classmethod
    def get(cls) -> "Reranker":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def rerank(
        self,
        query: str,
        documents: List[str],
        top_k: int = 3,
    ) -> List[Tuple[int, float]]:
        if not documents:
            return []
        pairs  = [(query, doc) for doc in documents]
        scores = self.model.predict(pairs)
        ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]

_HEADING_PATTERNS = re.compile(
    r"""
    ^                              
    (?:
        (?:\d+\.)+\d*\s+
        | CLAUSE\s+\d+            
        | ARTICLE\s+[IVXLCDM\d]+
        | SCHEDULE\s+\d+
        | ANNEXURE\s+\w+            
    )?
    ([A-Z][A-Z\s\-&/]{2,60})
    $
    |
    ^(?:\d+\.)+\d*\s+
    ([A-Z][^\n]{2,80})
    $
    """,
    re.VERBOSE | re.MULTILINE,
)


def _build_rerank_query(draft: str, category: str, jurisdiction: str) -> str:

    headings: List[str] = []
    for match in _HEADING_PATTERNS.finditer(draft):

        heading = (match.group(1) or match.group(2) or "").strip()
        if heading and heading not in headings:
            headings.append(heading)
        if len(headings) >= 20:
            break

    prefix_parts = [p for p in [category, jurisdiction] if p]
    prefix = " | ".join(prefix_parts)

    if headings:
        clause_list = " · ".join(headings)
        query = f"{prefix} | {clause_list}" if prefix else clause_list
        logger.debug(
            "_build_rerank_query: %d heading(s) extracted → %r", len(headings), query[:200]
        )
        return query


    body_start  = min(500, len(draft) // 4)
    body_excerpt = draft[body_start: body_start + 800].strip()
    query = f"{prefix} | {body_excerpt}" if prefix else body_excerpt
    logger.debug("_build_rerank_query: no headings found — using body excerpt fallback.")
    return query


class SmartReviewerAgent(ChatAgent):
    _HISTORY_CANDIDATES = 10
    _HISTORY_TOP_K      = 3

    def __init__(self) -> None:
        azure_config = get_azure_openai_config()

        chat_client = AzureOpenAIChatClient(
            deployment_name=azure_config["deployment_name"],
            api_key=azure_config["api_key"],
            endpoint=azure_config["endpoint"],
            api_version=azure_config["api_version"],
        )

        instructions = """
            ROLE:
            You are a Senior Legal Document Review Specialist with deep expertise in
            regulatory compliance, legal drafting standards, contractual risk analysis,
            and clause-level fairness assessment across multiple jurisdictions and
            practice areas.

            OBJECTIVE:
            Perform a focused, actionable review of the legal draft supplied in the user
            prompt. You will receive one ACTIVE MODE instruction block. Execute ONLY the
            checks defined in that block. Every finding must be concrete, clearly located
            in the document, tagged with the correct priority level, and accompanied by
            a redline suggestion wherever a textual fix is possible.
        """

        super().__init__(
            chat_client=chat_client,
            name="smart-reviewer-agent",
            description=(
                "Full AI review of legal documents across four modes: "
                "Compliance, Style Guide, Strength, and Bias — run in parallel."
            ),
            instructions=instructions,
        )

        self._historical_service = get_historical_index_service()
        if self._historical_service.is_available:
            logger.info("SmartReviewerAgent: historical index service ready.")
        else:
            logger.warning(
                "SmartReviewerAgent: historical index service unavailable "
                "(HIST_SEARCH_ENDPOINT or HIST_SEARCH_API_KEY not set). "
                "Historical benchmarking will be skipped — expected for non-India "
                "jurisdictions such as Australia."
            )

        self._masterdb_agent = MasterDBUnderstandingAgent()
        logger.info("SmartReviewerAgent: MasterDBUnderstandingAgent initialised.")

        self._search_service = None
        logger.info(
            "SmartReviewerAgent: _search_service placeholder initialized. "
            "Judgement references currently unavailable."
        )

        try:
            self._reranker = Reranker.get()
            logger.info("SmartReviewerAgent: CrossEncoder reranker ready.")
        except Exception as exc:
            self._reranker = None
            logger.warning(
                "SmartReviewerAgent: CrossEncoder reranker unavailable — %s. "
                "Historical chunk selection will fall back to search-score order.", exc
            )

    # def _log_token_usage(
    #     self,
    #     response: Any,
    #     operation_name: str,
    #     metadata: Optional[Dict[str, Any]] = None,
    #     prompt: Optional[str] = None,
    # ) -> None:
    #     """
    #     Extract and log token usage from an LLM response.
        
    #     Tries multiple approaches:
    #     1. Extract from response.usage attribute
    #     2. Extract from response object via duck typing
    #     3. Fall back to tiktoken counting of response text + prompt
        
    #     Args:
    #         response: Response object from agent.run()
    #         operation_name: Name of the operation
    #         metadata: Optional metadata dict
    #         prompt: Optional prompt text for fallback token counting
    #     """
    #     try:
    #         # First, try to extract from response object
    #         input_tokens, output_tokens = extract_usage_from_response(response)
            
    #         # If we got non-zero tokens, use them
    #         if input_tokens > 0 or output_tokens > 0:
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="SmartReviewerAgent",
    #                 input_tokens=input_tokens,
    #                 output_tokens=output_tokens,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #             logger.debug(f"[TOKEN_LOG] {operation_name}: got tokens from response object")
    #             return
            
    #         # Fallback: Count tokens from response text
    #         response_text = None
    #         if isinstance(response, str):
    #             response_text = response
    #         elif hasattr(response, 'text'):
    #             response_text = response.text
    #         elif hasattr(response, 'content'):
    #             response_text = response.content
    #         elif hasattr(response, '__str__'):
    #             response_text = str(response)
            
    #         if response_text and prompt:
    #             logger.debug(f"[TOKEN_LOG] {operation_name}: falling back to text-based token counting")
    #             TokenTracker.log_token_usage_from_text(
    #                 prompt=prompt,
    #                 response=response_text,
    #                 operation_name=operation_name,
    #                 agent_name="SmartReviewerAgent",
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             # No prompt provided, just count response
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name="SmartReviewerAgent",
    #                 input_tokens=0,
    #                 output_tokens=response_tokens,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #             logger.debug(f"[TOKEN_LOG] {operation_name}: counted {response_tokens} output tokens")
    #         else:
    #             logger.warning(f"[TOKEN_LOG] Could not extract text from response for {operation_name}")
                
    #     except Exception as e:
    #         logger.warning(f"[TOKEN_LOG] Failed to log token usage for {operation_name}: {e}", exc_info=True)

    async def on_message(self, message: Dict[str, Any]) -> Dict[str, Any]:
        draft = message.get("document_draft", "").strip()
        if not draft:
            return {"type": "REVIEW_ERROR", "error": "document_draft is required."}

        jurisdiction        = message.get("jurisdiction", "").strip()
        category            = message.get("category", "").strip()
        document_understanding = message.get("document_understanding") or {}
        user_instructions   = message.get("user_instructions", "").strip()

        logger.info(
            f"SmartReviewerAgent: full parallel review triggered | "
            f"category={category or 'not specified'} | "
            f"jurisdiction={jurisdiction or 'not specified'}"
        )

        if not document_understanding:
            document_understanding = self._derive_document_understanding(
                draft=draft,
                jurisdiction=jurisdiction,
                category=category,
            )
            logger.info(
                "SmartReviewerAgent: document_understanding not provided — "
                "auto-derived from draft excerpt for MasterDB keyword generation."
            )

        judgement_query = await self._generate_judgement_query(
            draft=draft,
            category=category,
            jurisdiction=jurisdiction,
        )

        judgement_refs, historical_chunks, legal_context = await asyncio.gather(
            self._fetch_judgements(
                query=judgement_query,
                country=self._resolve_country(jurisdiction),
                max_results=10,
            ),
            self._fetch_historical_chunks(
                query=judgement_query,
                category=category,
                draft=draft,
                jurisdiction=jurisdiction,
            ),
            self._fetch_masterdb_legal_context(
                document_understanding=document_understanding,
                category=category,
                jurisdiction=jurisdiction,
                user_instructions=user_instructions,
            ),
        )

        historical_block   = self._format_historical_chunks(historical_chunks)
        legal_context_str  = format_legal_context_block(legal_context)

        logger.info(
            f"SmartReviewerAgent: pre-fetch complete | "
            f"judgements={len(judgement_refs)} | "
            f"historical_chunks={len(historical_chunks)} | "
            f"masterdb_grounded={not legal_context.is_empty()}"
        )

        shared_kwargs = dict(
            draft=draft,
            jurisdiction=jurisdiction,
            category=category,
        )

        compliance_prompt = self._build_prompt(
            review_mode=ReviewMode.COMPLIANCE,
            judgement_refs=judgement_refs,
            historical_block="",
            legal_context_str=legal_context_str,
            **shared_kwargs,
        )

        style_prompt = self._build_prompt(
            review_mode=ReviewMode.STYLE_GUIDE,
            judgement_refs=[],
            historical_block=historical_block,
            legal_context_str="",
            **shared_kwargs,
        )

        strength_prompt = self._build_prompt(
            review_mode=ReviewMode.STRENGTH,
            judgement_refs=judgement_refs,
            historical_block=historical_block,
            legal_context_str=legal_context_str,
            **shared_kwargs,
        )

        _BIAS_ELIGIBLE_CATEGORIES = {"agreement_contract", "deed", "deeds", "contracts"}
        is_agreement = category.lower().strip() in _BIAS_ELIGIBLE_CATEGORIES

        logger.info(
            f"SmartReviewerAgent: bias review {'enabled' if is_agreement else 'skipped (category not in bias-eligible set)'} "
            f"| category={category or 'not specified'} "
            f"| eligible_categories=agreement_contract,deed,deeds"
        )

        if is_agreement:
            bias_prompt = self._build_prompt(
                review_mode=ReviewMode.BIAS,
                judgement_refs=[],
                historical_block="",
                legal_context_str="",
                **shared_kwargs,
            )
            compliance_resp, style_resp, strength_resp, bias_resp = await asyncio.gather(
                self.run(compliance_prompt),
                self.run(style_prompt),
                self.run(strength_prompt),
                self.run(bias_prompt),
            )
            # self._log_token_usage(
            #     response=compliance_resp,
            #     operation_name="review_compliance",
            #     metadata={"review_mode": "compliance"},
            #     prompt=compliance_prompt,
            # )
            # self._log_token_usage(
            #     response=style_resp,
            #     operation_name="review_style",
            #     metadata={"review_mode": "style"},
            #     prompt=style_prompt,
            # )
            # self._log_token_usage(
            #     response=strength_resp,
            #     operation_name="review_strength",
            #     metadata={"review_mode": "strength"},
            #     prompt=strength_prompt,
            # )
            # self._log_token_usage(
            #     response=bias_resp,
            #     operation_name="review_bias",
            #     metadata={"review_mode": "bias"},
            #     prompt=bias_prompt,
            # )
            bias_summary, bias_report = self._parse_response(
                bias_resp.text, ReviewMode.BIAS
            )
        else:
            compliance_resp, style_resp, strength_resp = await asyncio.gather(
                self.run(compliance_prompt),
                self.run(style_prompt),
                self.run(strength_prompt),
            )
            # self._log_token_usage(
            #     response=compliance_resp,
            #     operation_name="review_compliance",
            #     metadata={"review_mode": "compliance"},
            #     prompt=compliance_prompt,
            # )
            # self._log_token_usage(
            #     response=style_resp,
            #     operation_name="review_style",
            #     metadata={"review_mode": "style"},
            #     prompt=style_prompt,
            # )
            # self._log_token_usage(
            #     response=strength_resp,
            #     operation_name="review_strength",
            #     metadata={"review_mode": "strength"},
            #     prompt=strength_prompt,
            # )
            bias_resp    = None
            bias_summary = ""
            bias_report  = {}

        compliance_summary, compliance_report = self._parse_response(
            compliance_resp.text, ReviewMode.COMPLIANCE
        )
        style_summary, style_report = self._parse_response(
            style_resp.text, ReviewMode.STYLE_GUIDE
        )
        strength_summary, strength_report = self._parse_response(
            strength_resp.text, ReviewMode.STRENGTH
        )

        compliance_findings = compliance_report.get("compliance_findings", [])
        style_findings      = style_report.get("style_findings", [])
        strength_findings   = strength_report.get("strength_findings", [])
        bias_findings       = bias_report.get("bias_findings", [])
        all_findings        = (
            compliance_findings + style_findings + strength_findings + bias_findings
        )

        auto_fix = self._build_auto_fix_payload(all_findings)

        necessary_count   = sum(1 for f in all_findings if f.get("priority") == FindingPriority.NECESSARY)
        recommended_count = sum(1 for f in all_findings if f.get("priority") == FindingPriority.RECOMMENDED)
        optional_count    = sum(1 for f in all_findings if f.get("priority") == FindingPriority.OPTIONAL)

        combined_report = {
            "jurisdiction":        jurisdiction,
            "document_category":   category,
            "total_findings":      len(all_findings),
            "necessary_count":     necessary_count,
            "recommended_count":   recommended_count,
            "optional_count":      optional_count,
            "auto_fixable_count":  len(auto_fix),
            "compliance_findings": compliance_findings,
            "style_findings":      style_findings,
            "strength_findings":   strength_findings,
            "bias_findings":       bias_findings,
        }

        masterdb_grounded = not legal_context.is_empty()

        logger.info(
            f"SmartReviewerAgent: complete | "
            f"compliance={len(compliance_findings)} | style={len(style_findings)} | "
            f"strength={len(strength_findings)} | "
            f"bias={len(bias_findings) if is_agreement else 'skipped'} | "
            f"total={len(all_findings)} | necessary={necessary_count} | "
            f"recommended={recommended_count} | optional={optional_count} | "
            f"auto_fixable={len(auto_fix)} | "
            f"judgement_grounded={bool(judgement_refs)} | "
            f"history_grounded={bool(historical_chunks)} | "
            f"masterdb_grounded={masterdb_grounded}"
        )

        return {
            "type": "DOCUMENT_REVIEW_COMPLETE",
            "summary": {
                "compliance":  compliance_summary,
                "style_guide": style_summary,
                "strength":    strength_summary,
                "bias":        bias_summary,
            },
            "report":   combined_report,
            "findings": {
                "compliance":  compliance_findings,
                "style_guide": style_findings,
                "strength":    strength_findings,
                "bias":        bias_findings,
            },
            "auto_fix_payload":   auto_fix,
            "judgement_grounded": bool(judgement_refs),
            "history_grounded":   bool(historical_chunks),
            "masterdb_grounded":  masterdb_grounded,
            "raw": {
                "compliance":  compliance_resp.text,
                "style_guide": style_resp.text,
                "strength":    strength_resp.text,
                "bias":        bias_resp.text if bias_resp is not None else None,
            },
        }

    async def _fetch_masterdb_legal_context(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        jurisdiction: str,
        user_instructions: str,
    ) -> LegalContextBlock:

        try:
            block = await self._masterdb_agent.build_legal_context(
                document_understanding=document_understanding,
                category=category,
                jurisdiction=jurisdiction,
                user_instructions=user_instructions,
            )
            if block.is_empty():
                logger.info(
                    "SmartReviewerAgent: MasterDB returned an empty LegalContextBlock "
                    "— proceeding without legal enrichment."
                )
            else:
                logger.info(
                    "SmartReviewerAgent: MasterDB enrichment — "
                    f"constitutional={len(block.constitutional_provisions)} | "
                    f"statutory={len(block.statutory_obligations)} | "
                    f"principles={len(block.legal_principles)} | "
                    f"grounds={len(block.applicable_grounds)}"
                )
            return block
        except Exception as exc:
            logger.warning(
                f"SmartReviewerAgent: MasterDBUnderstandingAgent call failed — {exc}. "
                "Proceeding without MasterDB legal enrichment."
            )
            return LegalContextBlock()

    @staticmethod
    def _derive_document_understanding(
        draft: str,
        jurisdiction: str,
        category: str,
    ) -> Dict[str, Any]:

        return {
            "document_type":  category or "legal contract",
            "jurisdiction":   jurisdiction or "unspecified",
            "draft_excerpt":  draft[:2000].strip(),
        }

    def _build_prompt(
        self,
        draft:            str,
        jurisdiction:     str,
        category:         str,
        review_mode:      ReviewMode,
        judgement_refs:   List[Dict],
        historical_block: str,
        legal_context_str: str = "",
    ) -> str:
        mode_block      = _MODE_INSTRUCTIONS[review_mode]
        output_rules    = _mode_output_rules(review_mode)
        judgement_block = self._format_judgements(judgement_refs)

        historical_section = ""
        if historical_block:
            historical_section = f"""
{"=" * 80}
HISTORICAL DRAFT REFERENCES (similar {category or "legal"} documents from Master DB — reranked by relevance):
{historical_block}
{"=" * 80}
"""

        masterdb_section = ""
        if legal_context_str:
            masterdb_section = f"""
{"=" * 80}
{legal_context_str}
{"=" * 80}
"""

        return f"""
TASK: Perform a Smart Review of the legal draft below.

{mode_block}

{output_rules}

JURISDICTION (Primary):
{jurisdiction if jurisdiction else "[NOT SPECIFIED — detect from draft content and apply general common-law standards]"}

CATEGORY:
{category if category else "[NOT SPECIFIED]"}

{"=" * 80}
LEGAL DRAFT TO REVIEW:
{draft}
{"=" * 80}
{historical_section}
{masterdb_section}
{"=" * 80}
JUDGEMENT & LEGISLATIVE REFERENCES (from Azure Master DB):
{judgement_block if judgement_block else "[NO JUDGEMENT REFERENCES AVAILABLE]"}
{"=" * 80}

Produce the review now.
Remember: plain-text summary → {_SEPARATOR} → JSON report.
        """.strip()

    async def _fetch_historical_chunks(
        self,
        query:        str,
        category:     str,
        draft:        str = "",
        jurisdiction: str = "",
    ) -> List[Dict]:

        if not self._historical_service.is_available:
            logger.info(
                "SmartReviewerAgent: historical index service not available — "
                "skipping historical benchmarking."
            )
            return []

        if not category:
            logger.info(
                "SmartReviewerAgent: no category — skipping historical draft search."
            )
            return []

        if not query or len(query.strip()) < 5:
            logger.warning(
                "SmartReviewerAgent: query too short for historical search — skipping."
            )
            return []

        # Skip historical chunk search for non-Indian jurisdictions since historical index only contains Indian drafts
        jur_lower = (jurisdiction or "").strip().lower()
        if jur_lower and jur_lower != "india":
            logger.info(
                "SmartReviewerAgent: jurisdiction=%r is not 'india' — historical index unavailable for this jurisdiction. "
                "Skipping historical draft search.",
                jurisdiction,
            )
            return []

        loop = asyncio.get_event_loop()
        try:
            candidates: List[Dict] = await loop.run_in_executor(
                None,
                lambda: self._historical_service.search_by_text(
                    query=query,
                    category=category,
                    top_k=self._HISTORY_CANDIDATES,
                ),
            )
        except Exception as exc:
            logger.warning(
                f"SmartReviewerAgent: historical chunk search failed — {exc}. "
                "Proceeding without historical references."
            )
            return []

        if not candidates:
            logger.info(
                f"SmartReviewerAgent: no historical chunks found for "
                f"category='{category}', query={query!r:.60}."
            )
            return []

        logger.info(
            f"SmartReviewerAgent: {len(candidates)} historical candidate(s) "
            f"retrieved | category='{category}'."
        )

        rerank_query = _build_rerank_query(
            draft=draft,
            category=category,
            jurisdiction=jurisdiction,
        )
        reranked = self._rerank_chunks(
            rerank_query=rerank_query,
            candidates=candidates,
            top_k=self._HISTORY_TOP_K,
        )

        logger.info(
            f"SmartReviewerAgent: {len(reranked)} historical chunk(s) kept "
            f"after reranking."
        )
        return reranked

    def _rerank_chunks(
        self,
        rerank_query: str,
        candidates:   List[Dict],
        top_k:        int,
    ) -> List[Dict]:

        if len(candidates) <= top_k:
            return candidates

        if not self._reranker:
            logger.info(
                "SmartReviewerAgent: CrossEncoder not available — "
                "using search-score order for chunk selection."
            )
            return candidates[:top_k]

        doc_texts = [c.get("chunk_text", "") for c in candidates]

        try:
            ranked_pairs = self._reranker.rerank(
                query=rerank_query,
                documents=doc_texts,
                top_k=top_k,
            )
            
            reranked = [candidates[orig_idx] for orig_idx, _ in ranked_pairs]
            logger.debug(
                "SmartReviewerAgent: CrossEncoder reranked %d → %d chunks | "
                "rerank_query=%r", len(candidates), len(reranked), rerank_query[:120],
            )
            return reranked

        except Exception as exc:
            logger.warning(
                "SmartReviewerAgent: CrossEncoder reranking failed — %s. "
                "Falling back to top-%d search-score order.", exc, top_k,
            )
            return candidates[:top_k]

    def _format_historical_chunks(self, chunks: List[Dict]) -> str:

        if not chunks:
            return ""
        lines = []
        for i, chunk in enumerate(chunks, start=1):
            title   = chunk.get("draft_title", "Unknown Draft")
            section = chunk.get("section_title", "")
            text    = chunk.get("chunk_text", "").strip()
            header  = f"[Historical Ref {i}] {title}"
            if section:
                header += f" — {section}"
            lines.append(f"{header}\n{text}")
        return "\n\n────────────────────────────────────────\n\n".join(lines)

    def _resolve_country(self, jurisdiction: str) -> Optional[str]:

        if not jurisdiction:
            return None

        j = jurisdiction.lower().strip()

        if "australia" in j or "queensland" in j or "victoria" in j or \
                "new south wales" in j or "nsw" in j or "south australia" in j or \
                "western australia" in j or "tasmania" in j or \
                "northern territory" in j or "australian capital territory" in j or \
                j in ("act", "wa", "qld", "tas", "nt", "vic"):
            return "australia"

        if "india" in j or "delhi" in j or "mumbai" in j or "bangalore" in j or \
                "bengaluru" in j or "chennai" in j or "kolkata" in j or \
                "hyderabad" in j or "pune" in j:
            return "india"

        logger.warning(
            "SmartReviewerAgent: jurisdiction '%s' could not be resolved to a "
            "supported country (india / australia) — skipping judgement fetch.",
            jurisdiction,
        )
        return None

    def _normalise_judgement_refs(self, search_results: Dict[str, Any]) -> List[Dict]:
        results = search_results.get("results", [])
        normalised = []
        for r in results:
            citation    = r.get("citation") or r.get("id") or "Unknown"
            jurisdiction = r.get("jurisdiction") or ""
            text        = r.get("text") or ""
            normalised.append({
                "name":         citation,
                "citation":     citation,
                "jurisdiction": jurisdiction,
                "summary":      text[:300].strip(),
            })
        return normalised

    async def _fetch_judgements(
        self,
        query:       str,
        country:     Optional[str],
        max_results: int = 10,
    ) -> List[Dict]:

        if not country:
            logger.warning(
                "SmartReviewerAgent: jurisdiction could not be resolved to a "
                "supported country — skipping judgement fetch."
            )
            return []

        if not self._search_service:
            logger.warning(
                "SmartReviewerAgent: _search_service not available. "
                "Proceeding without judgement references."
            )
            return []

        try:
            raw = await self._search_service.search(
                query=query,
                country=country,
                top_k=max_results,
                use_filters=False,
            )
        except Exception as exc:
            logger.warning(
                f"SmartReviewerAgent: Azure master DB look-up failed — {exc}. "
                "Proceeding without judgement references."
            )
            return []

        refs = self._normalise_judgement_refs(raw)
        logger.info(
            f"SmartReviewerAgent: {len(refs)} judgement ref(s) fetched | "
            f"country={country} | query={query!r}"
        )
        return refs

    async def _generate_judgement_query(
        self,
        draft:        str,
        category:     str,
        jurisdiction: str,
    ) -> str:
        """
        Lightweight model call to extract a targeted legal search query
        from the draft content. Falls back to category + jurisdiction if it fails.
        """
        fallback     = " ".join(p for p in [category, jurisdiction] if p) or "general contract law"
        draft_excerpt = draft[:3000].strip()

        prompt = f"""
You are a legal research assistant. Read the contract excerpt below and produce
a single search query (10 to 20 words) that would retrieve the most relevant
case law, statutes, and regulatory instruments from a legal database.

The query must capture:
- The contract type and primary legal obligations
- The jurisdiction(s) involved
- Any specific regulatory frameworks mentioned or implied (e.g. GDPR, SEBI, HIPAA)
- Key risk areas visible in the excerpt (e.g. indemnity, IP ownership, data protection)

Rules:
- Output ONLY the search query string. No explanation, no labels, no punctuation at the end.
- Do NOT include generic words like "contract", "agreement", "legal", "law" unless essential.
- Maximum 20 words.

CATEGORY: {category if category else "[not specified]"}
JURISDICTION: {jurisdiction if jurisdiction else "[not specified]"}

CONTRACT EXCERPT:
{draft_excerpt}

Search query:
        """.strip()

        try:
            response  = await self.run(prompt)
            # Log token usage
            # self._log_token_usage(
            #     response=response,
            #     operation_name="derive_search_query",
            #     metadata={"category": category, "jurisdiction": jurisdiction},
            #     prompt=prompt,
            # )
            generated = response.text.strip().strip('"').strip("'")

            if not generated or len(generated.split()) > 30 or len(generated) < 5:
                logger.warning(
                    f"SmartReviewerAgent: generated query invalid ({generated!r}), "
                    "using fallback."
                )
                return fallback

            logger.info(f"SmartReviewerAgent: generated judgement query — {generated!r}")
            return generated

        except Exception as exc:
            logger.warning(
                f"SmartReviewerAgent: judgement query generation failed — {exc}. "
                f"Using fallback: {fallback!r}"
            )
            return fallback

    def _format_judgements(self, refs: List[Dict]) -> str:
        if not refs:
            return ""
        lines = []
        for i, ref in enumerate(refs, start=1):
            name     = ref.get("name", "Unknown")
            citation = ref.get("citation", "")
            juris    = ref.get("jurisdiction", "")
            summary  = ref.get("summary", "")
            line     = f"{i}. {name}"
            if citation: line += f" [{citation}]"
            if juris:    line += f" — {juris}"
            if summary:  line += f"\n   {summary}"
            lines.append(line)
        return "\n\n".join(lines)

    def _parse_response(self, raw: str, mode: ReviewMode) -> Tuple[str, Dict]:
        parts   = [p.strip() for p in raw.split(_SEPARATOR) if p.strip()]
        summary = parts[0] if parts else raw.strip()
        report: Dict = {}

        if len(parts) >= 2:
            json_candidate = re.sub(r"^```[a-z]*\n?", "", parts[1], flags=re.MULTILINE)
            json_candidate = json_candidate.replace("```", "").strip()
            try:
                report = json.loads(json_candidate)
                self._validate_report_schema(report, mode)
            except json.JSONDecodeError as exc:
                logger.error(f"SmartReviewerAgent [{mode.value}]: JSON parse error — {exc}")
                report = {"parse_error": str(exc), "raw_json": json_candidate}
        else:
            logger.warning(
                f"SmartReviewerAgent [{mode.value}]: response missing "
                f"separator '{_SEPARATOR}' — summary only."
            )

        return summary, report

    def _validate_report_schema(self, report: Dict, mode: ReviewMode) -> None:
        key_map = {
            ReviewMode.COMPLIANCE:  "compliance_findings",
            ReviewMode.STYLE_GUIDE: "style_findings",
            ReviewMode.STRENGTH:    "strength_findings",
            ReviewMode.BIAS:        "bias_findings",
        }
        findings_key = key_map[mode]
        required_top = {
            "review_mode", "total_findings", "necessary_count",
            "recommended_count", "optional_count", "auto_fixable_count",
            findings_key,
        }
        missing_top = required_top - report.keys()
        if missing_top:
            logger.warning(
                f"SmartReviewerAgent [{mode.value}]: report missing keys: {missing_top}"
            )

        valid_priorities = {p.value for p in FindingPriority}
        for finding in report.get(findings_key, []):
            priority = finding.get("priority")
            if priority not in valid_priorities:
                logger.warning(
                    f"SmartReviewerAgent [{mode.value}]: finding "
                    f"'{finding.get('finding_id')}' has invalid priority '{priority}'."
                )

    def _build_auto_fix_payload(self, findings: List[Dict]) -> List[Dict]:
        payload = []
        for finding in findings:
            redline = finding.get("redline")
            if redline and isinstance(redline, dict):
                payload.append({
                    "finding_id":     finding.get("finding_id"),
                    "issue_type":     finding.get("issue_type"),
                    "priority":       finding.get("priority"),
                    "location":       finding.get("location"),
                    "original_text":  redline.get("original_text", ""),
                    "suggested_text": redline.get("suggested_text", ""),
                    "reason":         redline.get("reason", ""),
                })
        return payload

    def _pack_chunks(self, chunks: List[str]) -> str:
        sep = "\n\n________________________DOCUMENT CHUNK__________________________\n\n"
        return sep.join(chunks)