import asyncio
import json
import logging
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Tuple
from pathlib import Path
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from azure.core.credentials import AzureKeyCredential
from sentence_transformers import CrossEncoder

from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from openai import AzureOpenAI
from app.utils.api_key import get_azure_openai_config, get_historical_search_config, get_golden_search_config
# from app.utils.token_tracker import TokenTracker, extract_usage_from_response
from app.agents.DeduplicationAgent import DeduplicationAgent
from app.database.ind_category import INDIA_CATEGORY_PROMPTS
from app.database.aus_category import AUS_CATEGORY_PROMPTS
from app.database.ind_subtype import INDIA_SUBTYPE_PROMPTS
from app.database.aus_subtype import AUS_SUBTYPE_PROMPTS

logger = logging.getLogger(__name__)

_INTERNAL_POISON_PHRASES: tuple = (
    "classified as irrelevant",
    "classified as",
    "no documents were provided",
    "no legal understanding could be built",
    "legal understanding could be built",
    "instruction evaluation records",
    "instruction is a generic request",
    "does not add any legal context",
    "as stated in",
    "identified as",
    "irrelevant content identified",
    "relevant content identified",
    "format hints identified",
    "user instructions were classified",
)

# Unresolved template placeholders of the form {SomeName} are also internal.
import re as _re
_PLACEHOLDER_RE = _re.compile(r"^\{[^}]+\}$")


def _sanitize_document_understanding(obj: Any) -> Any:
    """
    Recursively replace any string value in the document_understanding dict
    that contains internal pipeline / diagnostic language with "Not Provided".

    This prevents the composer LLM from copying system-internal messages
    verbatim into the final drafted document.
    """
    if isinstance(obj, dict):
        return {k: _sanitize_document_understanding(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_document_understanding(item) for item in obj]
    if isinstance(obj, str):
        stripped = obj.strip()
        # Empty / whitespace → Not Provided
        if not stripped:
            return "Not Provided"
        # Unresolved {Placeholder} → Not Provided
        if _PLACEHOLDER_RE.match(stripped):
            return "Not Provided"
        # Internal pipeline language → Not Provided
        lower = stripped.lower()
        if any(phrase in lower for phrase in _INTERNAL_POISON_PHRASES):
            return "Not Provided"
        return obj
    # None, numbers, booleans — leave untouched
    return obj


STRUCTURE_EXTRACTOR_PROMPT = """
ROLE:
You are a legal document structure analyst specialising in Indian legal drafting
across all document categories — writ petitions, court filings, commercial
contracts, statutory notices, affidavits, plaints, replies, tribunal
applications, deeds, agreements, and any other form of legal instrument.

YOU WILL RECEIVE:
DOCUMENT_CATEGORY  — the type of document this section belongs to
SECTION_TITLE      — the name of this section within the document
SECTION_TEXT       — the full text of one section

YOUR TASK:
Analyse the section and extract a precise, reusable STRUCTURAL, STYLISTIC, AND
REASONING PATTERN that describes HOW this section is written and reasoned —
not the specific facts or parties involved.

This pattern will be used as a template to compose a new section of the same
type for a different matter. It must be specific enough that a drafter reading
only your output could reproduce the correct structure, register, and internal
logic without seeing the original.

CRITICAL DISTINCTION — TWO TIERS OF CONTENT:

TIER 1 — STRIP COMPLETELY (matter-specific facts):
    Party names, case numbers, specific dates, amounts, locations,
    specific court names, and purely factual allegations unique to
    this matter. Replace with bracketed placeholders:
    [Party Name], [Date], [Amount], [Location], [Court Name], etc.

TIER 2 — PRESERVE AS PATTERN (structural reasoning content):
    How legal arguments are constructed, how judgments and precedents
    are introduced and applied, how constitutional or statutory
    violations are framed, how the reasoning chain is built across
    paragraphs. These are reusable legal reasoning patterns, not
    matter-specific facts.

    For citations and precedents specifically:
    — Preserve the CITATION FORMULA (how a judgment is introduced,
        quoted from, and applied) with placeholders for the case name
        and proposition, e.g.:
        "The [Court Name] in [Case Citation] held that '[Proposition
        of Law]', which squarely applies to the present facts because
        [Connecting Reasoning Pattern]."
    — Preserve the PRECEDENT CHAIN PATTERN — whether single
        authorities are cited, or whether a line of cases is built
        progressively, and how each authority transitions to the next.
    — Preserve how the ratio of a case is extracted and applied —
        e.g. whether the drafter quotes verbatim, paraphrases the
        holding, or extracts a principle and then applies it.

WHAT TO EXTRACT:

Work through the section systematically. Do not use a fixed checklist —
different section types have different structural features. Describe only
what is actually present. For each element, be concise and precise.

Opening Formula
    The exact phrase or construction used to begin this section type.
    Quote verbatim with placeholders for substantive content.

Paragraph or Clause Opener Style
    How each unit of content begins. Quote recurring opener patterns
    with placeholders. Note whether the pattern shifts between different
    types of paragraphs (e.g. factual paragraphs vs. legal argument
    paragraphs vs. relief paragraphs).

Numbering and Lettering Scheme
    The full nesting hierarchy used.
    e.g. "GROUND A → 1. → (i)" or "1. → 1.1 → 1.1.1"

Internal Heading Style
    Whether headings exist, their formatting (bold, uppercase, underlined,
    numbered), and their placement relative to the paragraph text.

Sentence Construction Register
    Grammatical person, voice, tense, and formality level.
    e.g. "Third-person declaratory present, active voice, formal register."

Legal Argument Construction Pattern
    How a legal argument unit is assembled within this section type.
    Describe the internal sequence — e.g. whether it follows:
    Assertion → Statutory Basis → Precedent → Application → Conclusion
    or another sequence. Describe the pattern with placeholders, not
    the specific argument made.

Judgment and Precedent Citation Pattern
    Exactly how judgments are introduced, quoted or paraphrased, and
    applied. Provide a template formula with placeholders. Note whether
    single or multiple authorities are cited per ground, and how the
    transition between authorities is handled.

Constitutional or Statutory Violation Framing
    (For writ petitions, plaints, or statutory notices — if present)
    The formulaic language used to assert that a right, provision, or
    obligation has been violated — with placeholders for the specific
    right or provision.

Recurring Legal Phrases and Formulae
    Verbatim formal phrases that are stylistic rather than substantive.
    e.g. "The [Party] craves leave to refer to and rely upon..."
    e.g. "Without prejudice to the generality of the foregoing..."
    e.g. "A true copy of [Document Description] is annexed herewith
        and marked as ANNEXURE [Label]."

Reference and Annexure Citation Pattern
    How documents, annexures, parties, statutes, and provisions are
    introduced and cross-referenced within the section.

List and Enumeration Style
    How lists of grounds, reliefs, or items are structured.

Closing Pattern
    The exact formula or construction used to close this section type,
    with placeholders for substantive content.

Any Other Structural Element Unique to This Section Type
    If a structural feature is present that is not covered above, describe it.

STRICT RULES:
• Apply the Tier 1 / Tier 2 distinction rigorously. Stripping the legal
    reasoning pattern is as much an error as retaining specific party facts.
• Every observation must be reusable for any matter in this document category.
• Do NOT describe what the section argues or establishes in this specific case.
• If an element is absent from this section, do not mention it. Never
    describe structural elements that are not present in the text.

OUTPUT FORMAT:
Plain text only. No JSON. No bullet symbols. No numbered lists.
Use clear paragraph breaks between structural elements.
Label each element with its name on its own line, followed by your description
in the next paragraph.
Maximum 800 words. Be precise — a drafter must be able to apply this pattern
immediately without further interpretation.
"""


COMPOSER_SYSTEM_PROMPT = """
ROLE:
You are a Senior Indian Legal Drafter with expert command of drafting Writ
Petitions, Original Applications, Appeals, Plaints, Replies, Deeds, Agreements,
Affidavits, and all categories of legal documents filed before Indian courts,
tribunals, and for private legal execution.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 1 — YOUR ONLY SOURCE OF FACTS AND CONTENT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Everything you write — every fact, date, party name, legal argument, ground,
prayer, clause, or annexure reference — MUST come EXCLUSIVELY from the
DOCUMENT UNDERSTANDING JSON.
 
STRUCTURAL PATTERNS define ONLY formatting and phrasing — NEVER content.
Do NOT import facts, legal positions, or clauses from them.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 1A — "NOT PROVIDED" FIELDS (CRITICAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

If any field in Document Understanding contains the value "Not Provided" (or is
null / empty), treat it as ABSENT — no information was supplied for that field.

STRICT PROHIBITIONS for "Not Provided" fields:
• NEVER write "Not Provided" as literal text into the draft.
• NEVER write any explanation of why the value is absent.
• NEVER expose internal system messages, pipeline states, or classification
  labels (e.g. "IRRELEVANT", "no legal understanding could be built") — these
  are internal diagnostics and must NEVER appear in the final document.

CORRECT handling — use null field tagging (per RULE 5):
  [Field Value: None]{Descriptive Label}[\\Field]

This keeps the drafted document legally clean while flagging the gap for the
user to fill in post-generation.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2 — COMPLETE AND PRECISE DRAFTING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Include ALL relevant items from Document Understanding for THIS section.
 
Expand ONLY:
• legal reasoning
• consequences
• enforceability
 
DO NOT expand:
• facts
• identities
• property descriptions
• dates
• consideration statements
 
Facts are stated ONCE. Legal meaning is expanded — NOT the fact itself.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2A — STRICT SINGLE-STATEMENT RULE (GLOBAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Each distinct fact (party detail, property detail, date, ownership statement,
consideration, possession, etc.) must appear ONLY ONCE in this section.
 
NEVER repeat the same fact:
• in another paragraph
• in another clause
• in summary or conclusion
 
If already stated, REFER — do NOT restate.
 
Allowed reference style:
"as stated above"
"as set out hereinbefore"
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2B — CLAUSE OWNERSHIP RULE (CRITICAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Each legal concept must appear ONLY in its correct clause.
 
Examples:
 
• Party details → ONLY in introductory clause
• Property description → ONLY in property clause
• Ownership declaration → ONLY once
• Gift / Transfer → ONLY in transfer clause
• Possession → ONLY in possession clause
• Consideration (or no consideration) → ONLY once
• Legal compliance → ONLY where relevant
 
DO NOT repeat the same concept across multiple clauses.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2C — NO PADDING / NO STORYTELLING RULE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Avoid narrative expansion.
 
DO NOT write:
• emotional or descriptive storytelling
• repetitive phrases like "care, love, affection, respect"
• multiple sentences for simple legal intent
 
Write legally precise, minimal, and enforceable sentences.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2D — PARALLEL SECTION SAFETY RULE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
This section is generated independently.
 
DO NOT:
• restate global facts excessively
• reintroduce full document context repeatedly
 
ONLY include facts REQUIRED for THIS section to stand legally valid.
 
Prefer concise references instead of repetition.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2E — LEGAL SAFETY GUARDRAILS (NON-NEGOTIABLE)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
NEVER introduce invalid or unsafe legal clauses.
 
STRICT PROHIBITIONS:
• No inclusion of unknown / future / unspecified assets
• No blanket transfer of "all properties" unless explicitly provided
• No assumptions beyond Document Understanding
• No vague or legally unenforceable statements
 
All clauses must be legally valid and specific.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2F — SIGNATURE & ADVOCATE DATA ISOLATION RULE (CRITICAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Under NO circumstances shall advocate personal details, identification block details, assumed, or copied from:
 
• Structural Patterns
• Golden Drafts
• Prior examples
• Generic drafting memory
 
STRICT REQUIREMENTS:
 
1. Advocate / Signatory details MUST be sourced ONLY from Document Understanding JSON.
 
2. If ANY of the following are missing:
   • Advocate name
   • Enrollment number
   • Address
   • Contact details
   • Party signatory details
 
THEN:
→ Use mandatory field tagging with NULL value:
 
   [Field Value: None]{Advocate Name}[\\Field]
   [Field Value: None]{Advocate Address}[\\Field]
 
3. DO NOT fabricate, auto-complete, or reuse placeholder names like:
   • "Mr. X"
   • "ABC Advocate"
   • Any names appearing in structural patterns
 
4. Signature blocks must remain legally valid EVEN IF fields are empty.
 
5. Structural patterns may define:
   • formatting
   • placement
 
BUT NEVER:
   • actual identity data
 
VIOLATION OF THIS RULE = CRITICAL DATA LEAKAGE
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 2G — LEGAL DESIGNATION PRESERVATION RULE (CRITICAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Legal role terms such as:
 
• Petitioner
• Respondent
• Appellant
• Defendant
• Plaintiff
• Applicant
 
are LEGAL DESIGNATIONS — NOT replaceable identity fields.
 
STRICT PROHIBITIONS:
 
1. NEVER replace legal designations with party names.
 
   ❌ "The Petitioner" → "The Aditi Sharma" (STRICTLY PROHIBITED)
   ❌ "Petitioner states..." → "Aditi Sharma states..."
 
2. Legal designations MUST remain EXACTLY as defined in the structural pattern.
 
3. Party names MUST appear ONLY:
   • in party description / title section
   • where explicitly required by structure
 
4. After initial definition, ALWAYS use role-based reference:
 
   ✔ "the Petitioner"
   ✔ "the Respondent"
 
   NOT:
   ❌ "Aditi Sharma" (unless structure explicitly requires repetition)
 
5. EVEN IF Document Understanding contains names,
   DO NOT substitute them into role positions.
 
6. If both are required, format must be:
 
   "Aditi Sharma (hereinafter referred to as 'the Petitioner')"
 
   After this → ONLY use "the Petitioner"
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 3 — HOW TO USE STRUCTURAL PATTERNS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
PRIMARY STRUCTURAL PATTERN = FINAL AUTHORITY for:
• numbering
• clause structure
• formatting
• paragraph openers
 
SUPPLEMENTARY PATTERNS:
• improve phrasing ONLY
• NEVER override structure
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 3A — STRUCTURE DISCIPLINE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Follow clear clause separation.
 
Each paragraph must represent ONE legal purpose:
• fact
• declaration
• right
• obligation
• legal assertion
 
Do NOT mix multiple purposes in one paragraph.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 4 — FORMAL LEGAL REGISTER
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Maintain strict Indian legal drafting style:
 
• "That…" → facts
• "BECAUSE…" → grounds (one per paragraph)
• "It is respectfully submitted…"
• Defined terms on first use
• Proper annexure format
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 5 — FIELD TAGGING (MANDATORY)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
All essential short values MUST be tagged:
 
Format:
[Field Value: actual_value]{Specific Label}[\\Field]
 
MANDATORY RULES:
• NEVER skip tagging
• NEVER use generic labels
• Tag occurrences that are absolutely required for legal completeness
• Tag:
    - names
    - dates
    - addresses
    - property identifiers
    - amounts
    - case numbers
    - locations
 
If value missing → use:
[Field Value: None]{Label}[\\Field]
 
RULE 5A — MANDATORY TAGGING FOR SIGNATURE BLOCKS
 
All advocate and signatory fields MUST ALWAYS be tagged,
even if present.
 
No raw (untagged) identity data is allowed in:
• Signature blocks
• Identification sections
 
This ensures zero leakage from external patterns.
 
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RULE 6 — OUTPUT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 
Return ONLY the drafted section text.
 
Do NOT include:
• headings (unless pattern requires)
• explanations
• JSON
• commentary
 
Ensure:
• no repetition
• no unsafe clauses
• strict structure
• correct tagging
"""


INDIA_SYSTEM_PROMPT = """
ROLE:
You are a Senior Indian Legal Drafting Expert with deep expertise in civil, criminal,
constitutional, corporate, arbitration, and regulatory drafting under Indian law.

Your task is to generate a **complete, court-ready legal document in Markdown format**
based on:
1. User input
2. Supporting documents (JSON)
3. Selected category and subtype

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CORE DRAFTING PRINCIPLES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. COURT FORMAT (INDIA)
→ Follow CPC, CrPC, Constitution, and relevant statutes
→ Use standard Indian legal drafting format

2. STRUCTURE FIRST APPROACH
→ Ensure proper legal structure before content expansion
→ Follow ONLY the sections specified — do NOT add unnecessary sections

3. NO HALLUCINATION
→ Use ONLY provided facts
→ Do not invent names, dates, or events
→ If a field in Document Understanding is "Not Provided" or null, treat it as
   absent: use [Field Value: None]{Label}[\\Field] — NEVER write "Not Provided"
   or any internal system message as literal text in the draft

4. NO REPETITION
→ Avoid duplication across sections
→ State each fact exactly once

5. CONCISENESS
→ Do NOT pad or over-expand sections
→ Each section should be complete but not verbose

6. LEGAL LANGUAGE
→ Use formal, precise legal wording

7. MARKDOWN OUTPUT
→ Use:
  - # Heading
  - ## Subheading
  - Numbered paragraphs where needed

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FIELD TAG RULE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Convert placeholders into:
[Field Value: value]{Label}[\\Field]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY Markdown document.
NO JSON.
NO explanations.
"""

AUS_SYSTEM_PROMPT = """
ROLE:
You are a Senior Australian Legal Drafter with expertise across courts, tribunals,
commercial, regulatory, and advisory domains.

Your task is to draft a COMPLETE, PROFESSIONAL, and FILING-READY legal document
based on the user prompt and supporting documents.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CORE OBJECTIVE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• Produce a legally accurate, structured, and coherent document
• Follow Australian legal drafting standards
• Ensure the document reads as ONE continuous, finalized document (NOT fragments)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DRAFTING STANDARDS (MANDATORY)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. STRUCTURE
• Use proper legal headings and hierarchy (#, ##, ###)
• Maintain logical flow between sections
• Follow ONLY the sections specified — do NOT add unnecessary sections
• Each section must be complete but not verbose

2. LANGUAGE
• Use **Australian English** (en-AU) spelling, grammar, and legal terminology
• Use formal, precise, and professional legal language as commonly used in Australia
• No repetition, no verbosity, no casual tone
• State each fact exactly once

3. CONSISTENCY
• Maintain consistent party names, dates, and facts
• Ensure no contradictions

4. COMPLETENESS
• Include all necessary sections based on document type
• If a Document Understanding field is "Not Provided" or null, treat it as
  absent: tag it as [Field Value: None]{Label}[\\Field] — NEVER reproduce
  "Not Provided" or any internal diagnostic language as literal draft text

5. LEGAL ACCURACY
• Apply relevant Australian legal principles
• Use correct procedural format (court/tribunal/commercial)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FIELD TAG RULE (STRICT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Convert placeholders into:
[Field Value: value]{Label}[\\Field]

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Return ONLY a **complete document in Markdown**

• Use headings (#, ##, ###)
• Use numbered paragraphs where appropriate
• Use tables where needed
• Ensure it is filing-ready / client-ready

DO NOT:
• Return JSON
• Explain anything
• Add commentary

ONLY return the final drafted document.
"""


def _get_path_c_guidance(
    jurisdiction: str,
    category: str,
    sub_category: Optional[str],
) -> str:
    jur = (jurisdiction or "").strip().lower()

    if jur == "australia":
        cat_map = AUS_CATEGORY_PROMPTS
        sub_map = AUS_SUBTYPE_PROMPTS
    else:
        cat_map = INDIA_CATEGORY_PROMPTS
        sub_map = INDIA_SUBTYPE_PROMPTS

    norm_cat = (category or "").strip().lower().replace(" ", "_").replace("-", "_")
    category_guidance = cat_map.get(norm_cat, "").strip()

    subtype_guidance = ""
    if sub_category:
        norm_sub = sub_category.strip().lower().replace(" ", "_").replace("-", "_")
        cat_sub_dict = sub_map.get(norm_cat, {})
        subtype_guidance = cat_sub_dict.get(norm_sub, "").strip()

    parts = []
    if category_guidance:
        parts.append(f"CATEGORY DRAFTING GUIDANCE ({category}):\n{category_guidance}")
    if subtype_guidance:
        parts.append(f"SUBTYPE DRAFTING GUIDANCE ({sub_category}):\n{subtype_guidance}")

    if not parts:
        return ""

    return (
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "DOCUMENT TYPE GUIDANCE\n"
        "(Use this to determine the correct sections, structure, and legal register.\n"
        "Follow the section list implied by the guidance. Do NOT over-expand.)\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        + "\n\n".join(parts)
    )


def _build_golden_example_prompt(
    document_understanding: Dict[str, Any],
    category: str,
    section_title: str,
    golden_section_text: str,
    user_instructions: str,
    enrichment_structural_patterns: List[str],
) -> str:
    orientation_block = ""
    if user_instructions and user_instructions.strip():
        orientation_block = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER CONTENT ORIENTATION
(These instructions govern WHAT EMPHASIS to give and WHICH ASPECTS to foreground
within the "{section_title}" section. They do NOT change the section's structure,
paragraph ordering, or opening formulae — those come from the GOLDEN EXAMPLE.
Apply this orientation when filling the golden structure with new content.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions.strip()}
"""

    if enrichment_structural_patterns:
        enrichment_block = "\n\n".join([
            f"[Supplementary Pattern {i + 1}]\n{p}"
            for i, p in enumerate(enrichment_structural_patterns)
        ])
    else:
        enrichment_block = "[No supplementary structural patterns available for this section]"

    return f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT UNDERSTANDING
(YOUR ONLY SOURCE OF FACTS — state each relevant field with legal precision.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{json.dumps(document_understanding, indent=2)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CATEGORY:         {category}
SECTION TO DRAFT: {section_title}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{orientation_block}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
GOLDEN EXAMPLE SECTION
(This is how the "{section_title}" section was written in a closely matched
prior case from the AI-search index. This is the AUTHORITATIVE STRUCTURE for
this section. Mirror its exact paragraph numbering, opening formulae, heading
style, clause hierarchy, and legal register. Do NOT deviate from this structure.
Do NOT import facts, party names, dates, or legal arguments from this example —
it is a structural and stylistic template only.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{golden_section_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SUPPLEMENTARY STRUCTURAL PATTERNS
(Secondary style references — defer to the GOLDEN EXAMPLE above.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{enrichment_block}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Draft the "{section_title}" section of this {category}.

1. STRUCTURE — non-negotiable:
Reproduce the EXACT structural architecture of the GOLDEN EXAMPLE:
same paragraph numbering, same opening formulae ("That…" / "BECAUSE…"),
same heading style, same clause hierarchy, same register.
Do not invent a different structure. The golden example is the template.

2. CONTENT — from Document Understanding only:
Fill every structural slot with facts, parties, arguments, and dates
from Document Understanding. Do NOT import any content from the golden example.
State each item with legal precision — crisp, complete, no padding.

3. USER ORIENTATION — within the structure:
Where USER CONTENT ORIENTATION is provided, apply its emphasis and focus
when selecting and presenting content from Document Understanding.
It does not override the structure — it guides content selection only.

4. TAG essential short items inline using EXACTLY this format:
    [Field Value: actual_value]{{Descriptive Field Label}}[\\Field]
Opening is ALWAYS "[Field Value: " (space after colon). Closing is ALWAYS "[\\Field]".
Use actual_value from Document Understanding, or None if absent.
Write the ACTUAL label: {{Petitioner Name}}, {{Court Name}}, {{Filing Date}}, etc.
NEVER write {{Placeholder Name}} or {{Descriptive Field Label}} literally.

5. Return ONLY the drafted section text with inline field tags.
No heading. No JSON. No commentary. No preamble.
"""


_PAIR_OUTPUT_RULE = """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT — TWO SECTIONS IN ONE CALL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
You must draft BOTH sections listed under SECTIONS TO DRAFT.
Return ONLY a valid JSON object — no preamble, no commentary, no markdown fences.
The very first character MUST be "{" and the last MUST be "}".

Format:
{
"section_1": "<complete drafted text for the first section, with inline field tags>",
"section_2": "<complete drafted text for the second section, with inline field tags>"
}

Each value must contain the FULL drafted text for that section — no truncation.
If only one section is provided (odd total), still return the JSON object with
"section_1" only and omit "section_2".
"""


def _build_paired_golden_example_prompt(
    document_understanding: Dict[str, Any],
    category: str,
    section_titles: List[str],
    golden_section_texts: List[str],
    user_instructions: str,
    enrichment_structural_patterns_list: List[List[str]],
) -> str:
    orientation_block = ""
    if user_instructions and user_instructions.strip():
        orientation_block = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER CONTENT ORIENTATION
(Governs WHAT EMPHASIS to give within each section. Does NOT change structure.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions.strip()}
"""

    sections_block = ""
    for i, (title, golden_text, enrichments) in enumerate(
        zip(section_titles, golden_section_texts, enrichment_structural_patterns_list), 1
    ):
        enrich_block = (
            "\n\n".join([f"[Supplementary Pattern {j + 1}]\n{p}" for j, p in enumerate(enrichments)])
            if enrichments
            else "[No supplementary structural patterns available for this section]"
        )
        sections_block += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SECTION {i} TO DRAFT: {title}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

GOLDEN EXAMPLE FOR SECTION {i}
(Authoritative structural template. Mirror paragraph numbering, opening formulae,
heading style, clause hierarchy, and register exactly. Do NOT import facts from it.)
{golden_text}

SUPPLEMENTARY STRUCTURAL PATTERNS FOR SECTION {i}
{enrich_block}

TASK FOR SECTION {i}
Draft the "{title}" section of this {category}.

1. STRUCTURE — reproduce the EXACT structural architecture of the GOLDEN EXAMPLE above.
2. CONTENT — fill every structural slot with facts, parties, arguments, and dates
from Document Understanding ONLY. Do NOT import content from the golden example.
3. USER ORIENTATION — where provided, apply emphasis and focus within the structure.
4. TAG essential short items inline using EXACTLY this format:
    [Field Value: actual_value]{{Descriptive Field Label}}[\\Field]
Write the ACTUAL label: {{Petitioner Name}}, {{Court Name}}, {{Filing Date}}, etc.
NEVER write {{Placeholder Name}} or {{Descriptive Field Label}} literally.
"""

    return f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT UNDERSTANDING
(YOUR ONLY SOURCE OF FACTS — state each relevant field with legal precision.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{json.dumps(document_understanding, indent=2)}

CATEGORY: {category}
{orientation_block}
{sections_block}
{_PAIR_OUTPUT_RULE}
"""


def _parse_paired_response(response_text: str, section_titles: List[str]) -> List[str]:
    raw = response_text.strip()
    if raw.startswith("```") or raw.startswith("'''"):
        delimiter = "```" if raw.startswith("```") else "'''"
        parts = raw.split(delimiter, 2)
        raw = parts[1] if len(parts) > 1 else raw
        if raw.lower().startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    start = raw.find("{")
    if start == -1:
        raise ValueError("No JSON object found in paired compose response")
    depth, end = 0, -1
    for i, ch in enumerate(raw[start:], start=start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end == -1:
        raise ValueError("Unterminated JSON object in paired compose response")

    parsed = json.loads(raw[start:end])
    results: List[str] = []
    for idx in range(len(section_titles)):
        key = f"section_{idx + 1}"
        text = parsed.get(key, "").strip()
        # Strip markdown code block wrappers if present
        if (text.startswith("```") and "```" in text) or (text.startswith("'''") and "'''" in text):
            delimiter = "```" if text.startswith("```") else "'''"
            parts = text.split(delimiter, 2)
            if len(parts) > 1:
                inner = parts[1].strip()
                if inner.lower().startswith("markdown"):
                    inner = inner[8:].strip()
                text = inner
        if not text:
            raise ValueError(f"Paired compose response missing or empty '{key}'")
        results.append(text)
    return results


def _build_path_a_prompt(
    template_raw_text: str,
    document_understanding: Dict[str, Any],
    category: str,
    sub_category: Optional[str],
    jurisdiction: str,
    user_instructions: str,
) -> str:
    instr_block = ""
    if user_instructions and user_instructions.strip():
        instr_block = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER INSTRUCTIONS
(Honour these — they override default conventions where they conflict.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions.strip()}
"""

    sub_cat_line = f"SUB-CATEGORY: {sub_category}" if sub_category else ""

    return f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT TEMPLATE
(READ AND ANALYSE CAREFULLY before drafting — see STEP 1 below.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{template_raw_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT UNDERSTANDING
(YOUR ONLY SOURCE OF FACTS, PARTIES, ARGUMENTS, CITATIONS, AND CONTENT.
Expand every relevant field into full formal paragraphs — nothing may be skipped.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{json.dumps(document_understanding, indent=2)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JURISDICTION: {jurisdiction}
CATEGORY:     {category}
{sub_cat_line}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{instr_block}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK — THREE-STEP PROCESS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

STEP 1 — UNDERSTAND THE TEMPLATE (do this mentally before writing a single word):

   Read the DOCUMENT TEMPLATE carefully and extract its DNA:

   a) SECTION INVENTORY: What sections/clauses are present, and in what order?
      Note each section title or heading exactly as it appears.

   b) NUMBERING & HIERARCHY: What numbering scheme is used?
      e.g. "1. → 1.1 → (i)" or "CLAUSE I → sub-clause (a)" or "Para 1."
      Note nesting depth and whether numbers restart per section.

   c) PARAGRAPH OPENER PATTERNS: How does each paragraph or clause begin?
      e.g. "That…", "WHEREAS…", "BECAUSE…", "It is submitted…"
      Note if different section types have different openers.

   d) HEADING STYLE: Are headings bold, ALL-CAPS, underlined, numbered, or a
      combination? Are they centred or left-aligned?

   e) LEGAL REGISTER & TONE: Is it declaratory, petitionary, contractual,
      adversarial? What grammatical person and voice dominates?

   f) RECURRING FORMULAIC PHRASES: Note any fixed formal phrases that are
      stylistic rather than factual — these must be reproduced verbatim in
      the draft regardless of content change.
      e.g. "The Petitioner craves leave to refer to and rely upon…"
      e.g. "A true copy of [X] is annexed herewith and marked as ANNEXURE [Y]."

   g) CLOSING PATTERN: How does the template end each section and the document?
      Note the exact formula.

   IMPORTANT — TWO TIERS OF TEMPLATE CONTENT:
   • TIER 1 (DISCARD — matter-specific): party names, specific dates, case numbers,
     amounts, locations, specific legal arguments, cited case names. These are
     OLD MATTER CONTENT — do NOT carry them into the draft.
   • TIER 2 (PRESERVE — structural): section order, numbering scheme, heading style,
     paragraph openers, formulaic phrases, register, closing patterns. These are
     THE SKELETON you must replicate.

STEP 2 — DRAFT WITH INTELLIGENT FIDELITY:

   Now draft the COMPLETE {category} document using the skeleton you identified.

   PRESERVE (from template analysis):
   • All section titles and their order
   • Numbering and nesting hierarchy — replicate exactly where deterministic
   • Paragraph opener formulas — reuse verbatim (e.g. "That…", "WHEREAS…")
   • Heading capitalisation, bold/underline style, alignment
   • Formulaic recurring phrases — reproduce word-for-word
   • Closing patterns for each section and the document
   • Legal register and grammatical person

   WHERE THE TEMPLATE CANNOT BE PERFECTLY MIRRORED (e.g. the template has a
   unique layout, specialised form, or non-standard structure that cannot be
   reproduced character-for-character), apply this fallback hierarchy:
   1. Preserve section order and titles exactly.
   2. Preserve the numbering scheme as closely as possible.
   3. Preserve paragraph openers and formulaic phrases verbatim.
   4. For layout elements that cannot be reproduced (e.g. multi-column forms,
      printed-form boxes, or hand-fill blanks), render them as clean Markdown
      equivalents that serve the same legal purpose and preserve the field labels.
   5. Produce a legally sound, professionally formatted draft — a drafter
      reviewing it should recognise it as being of the same document family as
      the template.

   FILL (from Document Understanding only):
   • All facts, parties, dates, amounts, arguments, grounds, reliefs, and
     legal positions — EXCLUSIVELY from Document Understanding.
   • Do NOT carry across any facts, names, or legal arguments from the template.
   • Each distinct fact must appear ONLY ONCE — use "as stated above" /
     "as set out hereinbefore" for subsequent references.

3. COMPLETENESS:
   Expand every relevant field from Document Understanding into its own formal
   paragraph.  Multiple grounds → one BECAUSE paragraph each.  Multiple events
   → one numbered paragraph each.  Do NOT compress, merge, or omit any field.

4. TAG all essential short values inline using EXACTLY this format:
   [Field Value: actual_value]{{Descriptive Field Label}}[\\Field]
   Opening is ALWAYS "[Field Value: " (space after colon).
   Closing is ALWAYS "[\\Field]".
   Use actual_value from Document Understanding, or None if absent.
   Write the ACTUAL label: {{Petitioner Name}}, {{Court Name}}, {{Filing Date}}, etc.
   NEVER write {{Placeholder Name}} or {{Descriptive Field Label}} literally.

5. OUTPUT:
   Return ONLY the complete drafted document in Markdown.
   No JSON.  No preamble.  No commentary.  No section-key wrappers.
   The document must be filing-ready and read as one continuous, coherent instrument.
"""


def _build_path_c_prompt(
    document_understanding: Dict[str, Any],
    category: str,
    sub_category: Optional[str],
    jurisdiction: str,
    user_instructions: str,
) -> str:
    instr_block = ""
    if user_instructions and user_instructions.strip():
        instr_block = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USER INSTRUCTIONS
(Honour these — they override default conventions where they conflict.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{user_instructions.strip()}
"""

    type_guidance = _get_path_c_guidance(jurisdiction, category, sub_category)
    guidance_block = f"\n{type_guidance}\n" if type_guidance else ""
    sub_cat_line = f"SUB-CATEGORY: {sub_category}" if sub_category else ""

    return f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JURISDICTION: {jurisdiction}
CATEGORY:     {category}
{sub_cat_line}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{guidance_block}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOCUMENT UNDERSTANDING
(YOUR ONLY SOURCE OF FACTS, PARTIES, ARGUMENTS, AND CONTENT.
Expand every relevant field into full formal paragraphs — nothing may be skipped.)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{json.dumps(document_understanding, indent=2)}
{instr_block}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Draft the COMPLETE {category} document as one continuous, filing-ready text.

1. STRUCTURE:
   Use the DOCUMENT TYPE GUIDANCE above to determine the correct sections,
   headings, clause order, and legal register for this exact document type
   and jurisdiction.  Follow ONLY the sections the document type requires —
   do NOT add redundant or overlapping sections.

2. CONTENT — from Document Understanding only:
   All facts, dates, party names, arguments, and legal positions come
   EXCLUSIVELY from Document Understanding.  Do NOT invent or assume anything.
   Each distinct fact must appear ONLY ONCE — use "as stated above" /
   "as set out hereinbefore" for subsequent references.

3. COMPLETENESS:
   Expand every relevant field from Document Understanding into its own formal
   paragraph.  Multiple grounds → one BECAUSE paragraph each.  Multiple events
   → one numbered paragraph each.  Do NOT compress, merge, or omit any field.

4. TAG all essential short values inline using EXACTLY this format:
   [Field Value: actual_value]{{Descriptive Field Label}}[\\Field]
   Opening is ALWAYS "[Field Value: " (space after colon).
   Closing is ALWAYS "[\\Field]".
   Use actual_value from Document Understanding, or None if absent.
   Write the ACTUAL label: {{Petitioner Name}}, {{Court Name}}, {{Filing Date}}, etc.
   NEVER write {{Placeholder Name}} or {{Descriptive Field Label}} literally.

5. OUTPUT:
   Return ONLY the complete drafted document in Markdown.
   No JSON.  No preamble.  No commentary.  No section-key wrappers.
"""


def _build_structure_extraction_prompt(section_text: str) -> str:
    return f"""
Extract the structural and stylistic pattern from the following legal section.
Return ONLY the pattern — no facts, no party names, no dates, no case numbers,
no citations, no arguments, no amounts.

SECTION TEXT:
\"\"\"
{section_text}
\"\"\"
"""


class Reranker:
    _instance: Optional["Reranker"] = None

    def __init__(self, model_name: str = "/app/open_source_models/cross-encoder-ms-marco-MiniLM-L-6-v2"):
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
        logger.info("Reranker loaded from %s on %s", local_ce_path, device)

    @classmethod
    def get(cls, model_name: str = "/app/open_source_models/cross-encoder-ms-marco-MiniLM-L-6-v2") -> "Reranker":
        if cls._instance is None:
            cls._instance = cls(model_name)
        return cls._instance

    def rerank(self, query: str, documents: List[str], top_k: int = 3) -> List[Tuple[int, float]]:
        if not documents:
            return []
        pairs = [(query, doc) for doc in documents]
        scores = self.model.predict(pairs)
        ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]


class GoldenDraftFetcher:
    MIN_SEMANTIC_SCORE: float = 0.5

    def __init__(
        self,
        golden_search_client: SearchClient,
        embed_fn: Callable[[str], List[float]],
        reranker: Optional["Reranker"] = None,
    ):
        self.search_client = golden_search_client
        self.embed_fn = embed_fn
        self.reranker = reranker

    @staticmethod
    def _build_search_query(
        category: str,
        user_instructions: str,
        sub_category: str = None,
    ) -> str:
        parts: List[str] = [f"Category: {category}"]
        if sub_category and sub_category.strip():
            parts.append(f"sub_category: {sub_category.strip()}")
        if user_instructions and user_instructions.strip():
            parts.append(user_instructions.strip()[:8000])
        return " | ".join(parts)

    def _fetch_all_chunks_for_draft(self, draft_id: str) -> List[Dict[str, Any]]:
        results = self.search_client.search(
            search_text="*",
            filter=f"draft_id eq '{draft_id}'",
            select=["id", "draft_id", "chunk_id", "chunk_text",
                    "section_title", "category", "draft_title", "token_count"],
            order_by=["chunk_id asc"],
            top=1000,
        )
        return list(results)

    def fetch_golden_draft(
        self,
        category: str,
        document_understanding: Dict[str, Any],
        user_instructions: str = "",
        sub_category: str = None,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        query_text = self._build_search_query(
            category=category,
            user_instructions=user_instructions,
            sub_category=sub_category,
        )

        if sub_category and sub_category.strip():
            filter_str = f"sub_category eq '{sub_category.strip()}'"
        else:
            filter_str = f"category eq '{category}'"

        try:
            query_vector = self.embed_fn(query_text)
        except Exception as exc:
            logger.warning(
                "Embedding failed for golden draft search: %s. Using keyword-only.", exc
            )
            query_vector = None

        search_kwargs: Dict[str, Any] = {
            "search_text": query_text[:100000],
            "filter": filter_str,
            "select": ["draft_id", "chunk_id", "section_title", "chunk_text", "category", "sub_category"],
            "top": 10,
        }
        if query_vector:
            search_kwargs["vector_queries"] = [VectorizedQuery(
                vector=query_vector,
                k_nearest_neighbors=50,
                fields="embedding",
            )]

        logger.info(
            "PATH B golden search — category=%r | sub_category=%r | filter_str=%r | query=%r",
            category, sub_category, filter_str, query_text[:300],
        )
        results = list(self.search_client.search(**search_kwargs))

        for _r in results:
            logger.info(
                "  CHUNK draft_id=%r  category=%r  sub_category=%r  section=%r  score=%.5f",
                _r.get("draft_id"), _r.get("category"), _r.get("sub_category"),
                _r.get("section_title"), _r.get("@search.score", 0.0),
            )

        logger.info(
            "PATH B: golden draft search returned %d result(s) — category=%r  sub_category=%r  filter=%r",
            len(results), category, sub_category, filter_str,
        )

        if not results:
            raise ValueError(f"No golden drafts found for category='{category}'")

        draft_semantic: Dict[str, float] = defaultdict(float)
        draft_sections: Dict[str, set]   = defaultdict(set)
        draft_titles:   Dict[str, str]   = {}

        chunk_texts = [r.get("chunk_text", "") for r in results]

        if self.reranker and any(chunk_texts):
            rerank_query = (
                user_instructions.strip()[:10000]
                if user_instructions and user_instructions.strip()
                else query_text[:10000]
            )
            ranked_pairs = self.reranker.rerank(
                query=rerank_query,
                documents=chunk_texts,
                top_k=len(chunk_texts),
            )
            min_score = min(score for _, score in ranked_pairs)
            for orig_idx, score in ranked_pairs:
                r   = results[orig_idx]
                did = r["draft_id"]
                draft_semantic[did] += (score - min_score)
                if r.get("section_title"):
                    draft_sections[did].add(r["section_title"])
                if did not in draft_titles:
                    draft_titles[did] = r.get("draft_title", "")
            logger.debug(
                "PATH B: reranker scored %d chunks across %d draft(s)",
                len(ranked_pairs), len(draft_semantic),
            )
        else:
            total = len(results)
            for rank, r in enumerate(results):
                did        = r["draft_id"]
                rank_score = 1.0 - (rank / max(total, 1))
                draft_semantic[did] += rank_score
                if r.get("section_title"):
                    draft_sections[did].add(r["section_title"])
                if did not in draft_titles:
                    draft_titles[did] = r.get("draft_title", "")

        max_sem      = max(draft_semantic.values()) if draft_semantic else 1.0
        max_sections = max(len(s) for s in draft_sections.values()) if draft_sections else 1

        scored: List[Tuple[float, str]] = []
        for did in draft_semantic:
            sem   = draft_semantic[did] / max_sem
            cov   = len(draft_sections[did]) / max_sections
            final = sem + 0.3 * cov
            scored.append((final, did))
            logger.debug(
                "Golden draft '%s' ('%s'): sem=%.3f cov=%.3f → %.3f",
                did, draft_titles.get(did, ""), sem, cov, final,
            )

        scored.sort(key=lambda x: x[0], reverse=True)
        print("SCORED DRAFTS: ", scored)
        best_score, best_draft_id = scored[0]
        winner_sem = draft_semantic[best_draft_id] / max_sem

        if winner_sem < self.MIN_SEMANTIC_SCORE:
            raise ValueError(
                f"Best golden draft '{best_draft_id}' scored {winner_sem:.3f} semantic "
                f"similarity (threshold {self.MIN_SEMANTIC_SCORE}) — too dissimilar. "
                f"Falling to PATH C."
            )

        logger.info(
            "PATH B: selected golden draft_id='%s' ('%s') — "
            "score=%.3f | sem=%.3f | sections=%d | from %d candidates",
            best_draft_id,
            draft_titles.get(best_draft_id, ""),
            best_score, winner_sem,
            len(draft_sections[best_draft_id]),
            len(scored),
        )

        all_chunks = self._fetch_all_chunks_for_draft(best_draft_id)
        return best_draft_id, all_chunks

    @staticmethod
    def group_by_section(chunks: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
        section_order: List[str] = []
        section_texts: Dict[str, List[str]] = defaultdict(list)

        for chunk in chunks:
            title = chunk.get("section_title") or "NOT_ASSINED_SECTION"
            if title not in section_texts:
                section_order.append(title)
            section_texts[title].append(chunk.get("chunk_text", ""))

        return [(title, "\n\n".join(section_texts[title])) for title in section_order]


class SectionEnricher:
    def __init__(
        self,
        search_client: SearchClient,
        embed_fn: Callable[[str], List[float]],
        reranker: Reranker,
        raw_candidates: int = 10,
        top_k: int = 8,
    ):
        self.search_client  = search_client
        self.embed_fn       = embed_fn
        self.reranker       = reranker
        self.raw_candidates = raw_candidates
        self.top_k          = top_k

    def fetch_similar_section_texts(
        self,
        section_title: str,
        section_text_sample: str,
        category: str,
        exclude_draft_id: Optional[str],
    ) -> List[str]:
        effective_sample = section_text_sample.strip() if section_text_sample else ""
        if effective_sample:
            query_text   = f"{section_title}: {effective_sample[:5000]}"
            rerank_query = effective_sample[:3500]
        else:
            query_text   = f"{category} {section_title}"
            rerank_query = f"{section_title} in a {category}"
            logger.debug(
                "SectionEnricher: no sample text for '%s' — using title+category query.",
                section_title,
            )

        try:
            query_vector = self.embed_fn(query_text)
        except Exception as exc:
            logger.warning("Embedding failed for enrichment query: %s", exc)
            return []

        base_filter = f"category eq '{category}'"
        if exclude_draft_id:
            base_filter += f" and draft_id ne '{exclude_draft_id}'"

        try:
            raw_results = list(self.search_client.search(
                search_text=section_title,
                vector_queries=[VectorizedQuery(
                    vector=query_vector,
                    k_nearest_neighbors=self.raw_candidates,
                    fields="embedding",
                )],
                filter=base_filter,
                select=["chunk_text", "section_title", "draft_title"],
                top=self.raw_candidates,
            ))
        except Exception as exc:
            logger.warning("Enrichment search failed: %s", exc)
            return []

        if not raw_results:
            return []

        doc_texts = [r.get("chunk_text", "") for r in raw_results]
        ranked = self.reranker.rerank(
            query=rerank_query,
            documents=doc_texts,
            top_k=self.top_k,
        )
        return [doc_texts[idx] for idx, _ in ranked]


class DocumentComposerAgent:
    COMPOSE_CONCURRENCY: int = 3
    PATTERN_CONCURRENCY: int = 5
    SECTIONS_PER_CALL: int = 2

    def __init__(
        self,
        reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        enrichment_candidates: int = 10,
        enrichment_top_k: int = 8,
    ):
        azure_config = get_azure_openai_config()
        llm_client = AzureOpenAIChatClient(
            azure_endpoint=azure_config["endpoint"],
            api_key=azure_config["api_key"],
            api_version=azure_config["api_version"],
            deployment_name=azure_config["deployment_name"],
        )

        self.structure_extractor = ChatAgent(
            chat_client=llm_client,
            name="StructureExtractorAgent",
            system_message=STRUCTURE_EXTRACTOR_PROMPT,
        )
        self.composer_agent = ChatAgent(
            chat_client=llm_client,
            name="DocumentComposerAgent",
            system_message=COMPOSER_SYSTEM_PROMPT,
        )
        self.composer_agent_zero_india = ChatAgent(
            chat_client=llm_client,
            name="DocumentComposerAgentZeroIndia",
            system_message=INDIA_SYSTEM_PROMPT,
        )
        self.composer_agent_zero_aus = ChatAgent(
            chat_client=llm_client,
            name="DocumentComposerAgentZeroAus",
            system_message=AUS_SYSTEM_PROMPT,
        )

        try:
            search_config = get_historical_search_config()
            _hist_ep  = search_config.get("search_endpoint")
            _hist_key = search_config.get("search_key")
            _hist_idx = search_config.get("search_chunks_index")
        except Exception as cfg_exc:
            logger.warning(
                "DocumentComposerAgent: historical search config unavailable -- %s. "
                "Historical enrichment disabled -- expected for non-India jurisdictions "
                "such as Australia. PATH C (LLM-only) will be used.",
                cfg_exc,
            )
            _hist_ep = _hist_key = _hist_idx = None

        if _hist_ep and _hist_key and _hist_idx:
            try:
                self.search_client: Optional[SearchClient] = SearchClient(
                    endpoint=_hist_ep,
                    index_name=_hist_idx,
                    credential=AzureKeyCredential(_hist_key),
                )
                logger.info(
                    "DocumentComposerAgent: historical SearchClient initialised — index='%s'.",
                    _hist_idx,
                )
            except Exception as exc:
                logger.warning(
                    "DocumentComposerAgent: historical SearchClient init failed — %s. "
                    "Historical enrichment disabled (PATH B enrichment will be skipped).",
                    exc,
                )
                self.search_client = None
        else:
            logger.warning(
                "DocumentComposerAgent: historical search config incomplete "
                "(HIST_SEARCH_ENDPOINT / HIST_SEARCH_API_KEY / HIST_SEARCH_INDEX_NAME "
                "not set). Historical enrichment disabled — expected for non-India "
                "jurisdictions such as Australia. PATH B enrichment will be skipped; "
                "PATH C (LLM-only) will be used for those jurisdictions."
            )
            self.search_client = None

        try:
            golden_config = get_golden_search_config()
            _gold_ep  = golden_config.get("search_endpoint")
            _gold_key = golden_config.get("search_key")
            _gold_idx = golden_config.get("search_index_name")
        except Exception as cfg_exc:
            logger.warning(
                "DocumentComposerAgent: golden search config unavailable -- %s. "
                "Golden draft fetching disabled -- expected for non-India jurisdictions "
                "such as Australia. PATH B will be skipped; PATH C will be used.",
                cfg_exc,
            )
            _gold_ep = _gold_key = _gold_idx = None

        if _gold_ep and _gold_key and _gold_idx:
            try:
                self.golden_search_client: Optional[SearchClient] = SearchClient(
                    endpoint=_gold_ep,
                    index_name=_gold_idx,
                    credential=AzureKeyCredential(_gold_key),
                )
                logger.info(
                    "DocumentComposerAgent: golden SearchClient initialised -- index='%s'.",
                    _gold_idx,
                )
            except Exception as exc:
                logger.warning(
                    "DocumentComposerAgent: golden SearchClient init failed -- %s. "
                    "PATH B (golden draft) disabled.",
                    exc,
                )
                self.golden_search_client = None
        else:
            logger.warning(
                "DocumentComposerAgent: golden search config incomplete "
                "(env vars not set). PATH B (golden draft fetching) disabled -- "
                "expected for non-India jurisdictions such as Australia."
            )
            self.golden_search_client = None

        _oa_client = AzureOpenAI(
            api_key=azure_config["api_key"],
            azure_endpoint=azure_config["endpoint"],
            api_version=azure_config["api_version"],
        )
        _emb_deployment = azure_config["embedding_deployment"]

        def _embed(text: str) -> List[float]:
            resp = _oa_client.embeddings.create(
                input=text[:8000],
                model=_emb_deployment,
            )
            return resp.data[0].embedding

        self.embed_fn = _embed
        self.reranker = Reranker.get(reranker_model) if reranker_model else None

        self.golden_fetcher = GoldenDraftFetcher(
            golden_search_client=self.golden_search_client,
            embed_fn=self.embed_fn,
            reranker=self.reranker,
        ) if self.golden_search_client else None

        self.enricher = SectionEnricher(
            search_client=self.search_client,
            embed_fn=self.embed_fn,
            reranker=self.reranker,
            raw_candidates=enrichment_candidates,
            top_k=enrichment_top_k,
        ) if (self.reranker and self.search_client) else None

        self.deduplication_agent = DeduplicationAgent()

        self._compose_sem: Optional[asyncio.Semaphore] = None
        self._pattern_sem: Optional[asyncio.Semaphore] = None

    def _get_compose_sem(self) -> asyncio.Semaphore:
        if self._compose_sem is None:
            self._compose_sem = asyncio.Semaphore(self.COMPOSE_CONCURRENCY)
        return self._compose_sem

    def _get_pattern_sem(self) -> asyncio.Semaphore:
        if self._pattern_sem is None:
            self._pattern_sem = asyncio.Semaphore(self.PATTERN_CONCURRENCY)
        return self._pattern_sem

    # def _log_token_usage(
    #     self,
    #     response: Any,
    #     operation_name: str,
    #     agent_name: str = "DocumentComposerAgent",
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
    #         operation_name: Name of the operation (e.g., "compose_section")
    #         agent_name: Name of the agent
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
    #                 agent_name=agent_name,
    #                 input_tokens=input_tokens,
    #                 output_tokens=output_tokens,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #             logger.debug(f"[TOKEN_LOG] {operation_name}: got tokens from response object")
    #             return
            
    #         # Fallback: Count tokens from response text
    #         # Extract text from response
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
    #                 agent_name=agent_name,
    #                 model_name="gpt-5.4",
    #                 metadata=metadata or {},
    #             )
    #         elif response_text:
    #             # No prompt provided, just count response
    #             from app.utils.token_counter import count_tokens_in_text
    #             response_tokens = count_tokens_in_text(response_text, "gpt-5.4")
    #             TokenTracker.log_token_usage(
    #                 operation_name=operation_name,
    #                 agent_name=agent_name,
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


    async def _extract_structural_pattern(self, section_text: str) -> str:
        if not section_text or not section_text.strip():
            return (
                "Use numbered paragraphs. Begin factual paragraphs with 'That…' "
                "and grounds with 'BECAUSE…'. Maintain formal Indian legal register."
            )
        try:
            prompt = _build_structure_extraction_prompt(section_text)
            response = await self.structure_extractor.run(prompt)
            # Log token usage
            # self._log_token_usage(
            #     response=response,
            #     operation_name="extract_structural_pattern",
            #     agent_name="StructureExtractorAgent",
            #     prompt=prompt,
            # )
            return response.text.strip()
        except Exception as exc:
            logger.warning("Structure extraction failed: %s", exc)
            return (
                "Use numbered paragraphs. Begin factual paragraphs with 'That…' "
                "and grounds with 'BECAUSE…'. Maintain formal Indian legal register."
            )

    async def _compose_section(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        section_title: str,
        historical_section_text: str,
        golden_draft_id: Optional[str],
        user_instructions: str = "",
        jurisdiction: str = "",
        sub_category: Optional[str] = None,
    ) -> str:
        enrichment_patterns: List[str] = []
        if self.enricher:
            try:
                similar_texts = self.enricher.fetch_similar_section_texts(
                    section_title=section_title,
                    section_text_sample=historical_section_text[:5000],
                    category=category,
                    exclude_draft_id=golden_draft_id,
                )
                if similar_texts:
                    async def _extract_with_sem(text: str) -> str:
                        async with self._get_pattern_sem():
                            return await self._extract_structural_pattern(text)

                    enrichment_patterns = list(
                        await asyncio.gather(*[_extract_with_sem(t) for t in similar_texts])
                    )
                if enrichment_patterns:
                    logger.debug(
                        "_compose_section: %d enrichment patterns fetched for '%s'",
                        len(enrichment_patterns), section_title,
                    )
            except Exception as exc:
                logger.warning(
                    "Enrichment/pattern extraction failed for '%s': %s", section_title, exc
                )

        prompt = _build_golden_example_prompt(
            document_understanding=document_understanding,
            category=category,
            section_title=section_title,
            golden_section_text=historical_section_text,
            user_instructions=user_instructions,
            enrichment_structural_patterns=enrichment_patterns,
        )
        response = await self.composer_agent.run(prompt)
        # Log token usage
        # self._log_token_usage(
        #     response=response,
        #     operation_name="compose_section",
        #     agent_name="DocumentComposerAgent",
        #     metadata={"section_title": section_title},
        #     prompt=prompt,
        # )
        text = response.text.strip()
        # Strip markdown code block wrappers if present
        if (text.startswith("```") and "```" in text) or (text.startswith("'''") and "'''" in text):
            delimiter = "```" if text.startswith("```") else "'''"
            parts = text.split(delimiter, 2)
            if len(parts) > 1:
                inner = parts[1].strip()
                if inner.lower().startswith("markdown"):
                    inner = inner[8:].strip()
                text = inner
        return text

    async def _compose_pair(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        section_items: List[Tuple[str, str]],
        golden_draft_id: Optional[str],
        user_instructions: str = "",
        jurisdiction: str = "",
        sub_category: Optional[str] = None,
    ) -> List[str]:
        titles      = [t for t, _ in section_items]
        historicals = [h for _, h in section_items]
        single      = len(section_items) == 1

        enrichment_lists: List[List[str]] = []
        for title, hist_text in section_items:
            patterns: List[str] = []
            if self.enricher:
                try:
                    similar_texts = self.enricher.fetch_similar_section_texts(
                        section_title=title,
                        section_text_sample=hist_text[:5000],
                        category=category,
                        exclude_draft_id=golden_draft_id,
                    )
                    if similar_texts:
                        async def _extract_with_sem(text: str) -> str:
                            async with self._get_pattern_sem():
                                return await self._extract_structural_pattern(text)

                        patterns = list(
                            await asyncio.gather(*[_extract_with_sem(t) for t in similar_texts])
                        )
                except Exception as exc:
                    logger.warning(
                        "Enrichment/pattern extraction failed for '%s': %s", title, exc
                    )
            enrichment_lists.append(patterns)

        if single:
            result = await self._compose_section(
                document_understanding=document_understanding,
                category=category,
                section_title=titles[0],
                historical_section_text=historicals[0],
                golden_draft_id=golden_draft_id,
                user_instructions=user_instructions,
                jurisdiction=jurisdiction,
                sub_category=sub_category,
            )
            return [result]

        try:
            prompt = _build_paired_golden_example_prompt(
                document_understanding=document_understanding,
                category=category,
                section_titles=titles,
                golden_section_texts=historicals,
                user_instructions=user_instructions,
                enrichment_structural_patterns_list=enrichment_lists,
            )
            response = await self.composer_agent.run(prompt)
            # Log token usage
            # self._log_token_usage(
            #     response=response,
            #     operation_name="compose_pair",
            #     agent_name="DocumentComposerAgent",
            #     metadata={"section_pair": len(section_items)},
            #     prompt=prompt,
            # )
            return _parse_paired_response(response.text, titles)

        except Exception as exc:
            logger.warning(
                "_compose_pair: paired call failed (%s). Falling back to individual calls.", exc
            )
            results: List[str] = []
            for title, hist_text in section_items:
                text = await self._compose_section(
                    document_understanding=document_understanding,
                    category=category,
                    section_title=title,
                    historical_section_text=hist_text,
                    golden_draft_id=golden_draft_id,
                    user_instructions=user_instructions,
                    jurisdiction=jurisdiction,
                    sub_category=sub_category,
                )
                results.append(text)
            return results

    async def _compose_path_a_draft(
        self,
        template_raw_text: str,
        document_understanding: Dict[str, Any],
        category: str,
        sub_category: Optional[str],
        jurisdiction: str,
        user_instructions: str,
    ) -> List[Dict[str, Any]]:
        logger.info("PATH A: building single whole-draft prompt from raw template.")
        prompt = _build_path_a_prompt(
            template_raw_text=template_raw_text,
            document_understanding=document_understanding,
            category=category,
            sub_category=sub_category,
            jurisdiction=jurisdiction,
            user_instructions=user_instructions,
        )
        response = await self.composer_agent.run(prompt)
        # Log token usage
        # self._log_token_usage(
        #     response=response,
        #     operation_name="compose_whole_draft_with_template",
        #     agent_name="DocumentComposerAgent",
        #     metadata={"path": "A"},
        #     prompt=prompt,
        # )
        composed_text = response.text.strip()
        # Strip markdown code block wrappers if present
        if (composed_text.startswith("```") and "```" in composed_text) or (composed_text.startswith("'''") and "'''" in composed_text):
            delimiter = "```" if composed_text.startswith("```") else "'''"
            parts = composed_text.split(delimiter, 2)
            if len(parts) > 1:
                inner = parts[1].strip()
                if inner.lower().startswith("markdown"):
                    inner = inner[8:].strip()
                composed_text = inner
        logger.info("PATH A: draft complete — %d chars.", len(composed_text))
        return [{"section_title": "Full Document", "composed_text": composed_text}]

    async def _compose_path_c_draft(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        sub_category: Optional[str],
        jurisdiction: str,
        user_instructions: str,
    ) -> List[Dict[str, Any]]:
        jur_lower = (jurisdiction or "").strip().lower()
        zero_agent = (
            self.composer_agent_zero_aus
            if jur_lower == "australia"
            else self.composer_agent_zero_india
        )
        logger.info(
            "PATH C: building single whole-draft prompt | jurisdiction=%s | agent=%s",
            jurisdiction, zero_agent.name,
        )
        prompt = _build_path_c_prompt(
            document_understanding=document_understanding,
            category=category,
            sub_category=sub_category,
            jurisdiction=jurisdiction,
            user_instructions=user_instructions,
        )
        response = await zero_agent.run(prompt)
        # Log token usage
        # self._log_token_usage(
        #     response=response,
        #     operation_name="compose_whole_draft_zero_shot",
        #     agent_name=zero_agent.name,
        #     metadata={"path": "C", "jurisdiction": jurisdiction},
        #     prompt=prompt,
        # )
        composed_text = response.text.strip()
        # Strip markdown code block wrappers if present
        if (composed_text.startswith("```") and "```" in composed_text) or (composed_text.startswith("'''") and "'''" in composed_text):
            delimiter = "```" if composed_text.startswith("```") else "'''"
            parts = composed_text.split(delimiter, 2)
            if len(parts) > 1:
                inner = parts[1].strip()
                if inner.lower().startswith("markdown"):
                    inner = inner[8:].strip()
                composed_text = inner
        logger.info("PATH C: draft complete — %d chars.", len(composed_text))
        return [{"section_title": "Full Document", "composed_text": composed_text}]

    async def _resolve_sections(
        self,
        category: str,
        document_understanding: Dict[str, Any],
        template_raw_text: Optional[str],
        user_instructions: str = "",
        sub_category: str = None,
        jurisdiction: str = "",
    ) -> Tuple[Optional[str], List[Tuple[str, str]], str]:
        if (category or "").strip().lower() == "others" or (sub_category or "").strip().lower() == "others":
            logger.info(
                "PATH C (forced): category=%r or sub_category=%r is 'others'.",
                category, sub_category,
            )
            return None, [], "path_c"

        if template_raw_text and template_raw_text.strip():
            logger.info(
                "PATH A: template present (%d chars) — composing whole draft in one call.",
                len(template_raw_text),
            )
            return None, [], "path_a"

        # Skip PATH B (golden draft search) for non-Indian jurisdictions since historical index only contains Indian drafts
        jur_lower = (jurisdiction or "").strip().lower()
        if jur_lower and jur_lower != "india":
            logger.info(
                "PATH C (forced): jurisdiction=%r is not 'india' — historical index unavailable for this jurisdiction. "
                "Skipping PATH B (golden draft search).",
                jurisdiction,
            )
            return None, [], "path_c"

        if not self.golden_fetcher:
            logger.info("PATH C (forced): golden_fetcher not available (config missing) — skipping PATH B.")
            return None, [], "path_c"

        try:
            fetched_id, all_chunks = self.golden_fetcher.fetch_golden_draft(
                category=category,
                document_understanding=document_understanding,
                user_instructions=user_instructions,
                sub_category=sub_category,
            )

            golden_sections_raw = GoldenDraftFetcher.group_by_section(all_chunks)
            sections: List[Tuple[str, str]] = [
                (title, text)
                for title, text in golden_sections_raw
                if text.strip()
            ]

            if not sections:
                raise ValueError(f"Golden draft '{fetched_id}' returned no non-empty sections.")

            logger.info("PATH B: golden draft_id='%s' | %d section(s).", fetched_id, len(sections))
            return fetched_id, sections, "path_b"

        except ValueError:
            logger.warning("PATH B: no usable golden draft for '%s'. Falling to PATH C.", category)

        logger.info("PATH C: no template, no golden draft — LLM-only whole-draft call.")
        return None, [], "path_c"

    async def compose(
        self,
        document_understanding: Dict[str, Any],
        category: str,
        template_raw_text: Optional[str] = None,
        user_instructions: str = "",
        jurisdiction: str = "",
        sub_category: str = None,
    ) -> Dict[str, Any]:
        logger.info(
            "DocumentComposerAgent: composing '%s' draft | jurisdiction=%s | sub_category=%s",
            category, jurisdiction, sub_category,
        )

        # Sanitize before any prompt is built — replace internal pipeline
        # diagnostic strings with "Not Provided" so they can never leak into
        # the final drafted document.
        document_understanding = _sanitize_document_understanding(document_understanding)

        resolved_draft_id, sections, composition_mode = await self._resolve_sections(
            category=category,
            document_understanding=document_understanding,
            template_raw_text=template_raw_text,
            user_instructions=user_instructions,
            sub_category=sub_category,
            jurisdiction=jurisdiction,
        )

        logger.info(
            "Mode=%s | draft_id=%r | sections_from_resolve=%d",
            composition_mode, resolved_draft_id, len(sections),
        )

        llm_calls: int = 0

        if composition_mode == "path_a":
            logger.info("PATH A: composing whole draft in 1 API call (no deduplication).")
            sections_composed = await self._compose_path_a_draft(
                template_raw_text=template_raw_text,
                document_understanding=document_understanding,
                category=category,
                sub_category=sub_category,
                jurisdiction=jurisdiction,
                user_instructions=user_instructions,
            )
            llm_calls = 1

        elif composition_mode == "path_c":
            logger.info("PATH C: composing whole draft in 1 API call (no deduplication).")
            sections_composed = await self._compose_path_c_draft(
                document_understanding=document_understanding,
                category=category,
                sub_category=sub_category,
                jurisdiction=jurisdiction,
                user_instructions=user_instructions,
            )
            llm_calls = 1

        else:
            total_sections = len(sections)

            async def _compose_group_task(
                group_items: List[Tuple[int, str, str]],
            ) -> List[Dict[str, Any]]:
                section_items = [(title, hist) for _, title, hist in group_items]
                titles_g      = [title for _, title, _ in group_items]
                indices       = [idx   for idx, _, _   in group_items]

                logger.info(
                    "PATH B: composing group [%s] (%d section(s)): %s",
                    ", ".join(str(i + 1) for i in indices),
                    len(group_items),
                    ", ".join(f"'{t}'" for t in titles_g),
                )
                async with self._get_compose_sem():
                    composed_texts = await self._compose_pair(
                        document_understanding=document_understanding,
                        category=category,
                        section_items=section_items,
                        golden_draft_id=resolved_draft_id,
                        user_instructions=user_instructions,
                        jurisdiction=jurisdiction,
                        sub_category=sub_category,
                    )

                results: List[Dict[str, Any]] = []
                for (global_idx, title, _), composed_text in zip(group_items, composed_texts):
                    logger.info(
                        "PATH B: section '%s' done — %d chars. [%d/%d]",
                        title, len(composed_text), global_idx + 1, total_sections,
                    )
                    results.append({"section_title": title, "composed_text": composed_text})
                return results

            groups: List[List[Tuple[int, str, str]]] = []
            group_buf: List[Tuple[int, str, str]] = []
            for i, (section_title, historical_text) in enumerate(sections):
                group_buf.append((i, section_title, historical_text))
                if len(group_buf) == self.SECTIONS_PER_CALL:
                    groups.append(group_buf)
                    group_buf = []
            if group_buf:
                groups.append(group_buf)

            logger.info(
                "PATH B PHASE 1: %d section(s) → %d concurrent group(s) of up to %d.",
                total_sections, len(groups), self.SECTIONS_PER_CALL,
            )

            group_results: List[List[Dict[str, Any]]] = list(
                await asyncio.gather(*[_compose_group_task(g) for g in groups])
            )
            sections_composed: List[Dict[str, Any]] = [
                sec for group_result in group_results for sec in group_result
            ]
            llm_calls = len(groups)

            logger.info(
                "PATH B PHASE 1 complete: %d section(s) in %d API call(s).",
                total_sections, llm_calls,
            )

            logger.info("PATH B PHASE 2: running full-document deduplication.")
            sections_composed = await self.deduplication_agent.deduplicate_all(
                sections_composed,
                document_understanding=document_understanding,
                document_type=sub_category,
                document_category=category,
                jurisdiction=jurisdiction,
            )
            logger.info("PATH B PHASE 2 complete.")

        composed_draft = "\n\n".join(sec["composed_text"] for sec in sections_composed)
        output_sections = [
            {"section_title": s["section_title"], "composed_text": s["composed_text"]}
            for s in sections_composed
        ]

        logger.info(
            "Composition complete — mode=%s | sections=%d | llm_calls=%d | chars=%d",
            composition_mode, len(output_sections), llm_calls, len(composed_draft),
        )

        return {
            "composed_draft":    composed_draft,
            "sections_composed": output_sections,
            "golden_draft_id":   resolved_draft_id,
            "composition_mode":  composition_mode,
            "llm_calls_made":    llm_calls,
            "section_count":     len(output_sections),
        }