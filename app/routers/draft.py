from fastapi import APIRouter, Query, HTTPException, Depends, File, UploadFile, Form
from typing import List, Optional
import json
import re
import uuid
from datetime import datetime, timezone

import logging
import traceback
import asyncio

from app.models import user
from app.services.template_service import template_manager
from app.services.draft_service import draft_service
from app.services.extraction_service import extraction_service, ExtractionContext
from app.schemas.draft import (
    FormFieldsResponse,
    GenerateDraftRequest,
    UpdateDraftRequest,
    DraftListResponse,
    DraftContent,
    FormField,
    PromptSuggestionRequest,
    PromptSuggestion,
    PromptSuggestionResponse,
)
from app.models.template import TemplateCache
from app.models.document import DocumentMetadata
from app.middlewares.auth import get_current_user
from app.middlewares.trial_guard import (
    check_draft_creation_allowed,
    increment_drafts_used,
    _get_active_sub,
    _maybe_reset_cycle,
)
from app.services.embedding_service import embedding_service
from app.agents.DocumentComposerAgent import DocumentComposerAgent
from app.agents.DraftInputGuardAgent import DraftInputGuardAgent
from app.agents.DocumentUnderstandingAgent import DocumentUnderstandingAgent
from app.services.version_service import create_version
from app.schemas.version import VersionCreate
from app.database.vector_db import AzureVectorSearchTool
from app.utils.token_tracker import TokenTracker
from app.models.subscription import PlanTier, PLAN_DISPLAY

logger = logging.getLogger(__name__)

router = APIRouter()


# ─────────────────────────────────────────────────────────────────────────────
# Markdown / HTML conversion helpers (unchanged)
# ─────────────────────────────────────────────────────────────────────────────

def convert_inline_markdown(text: str) -> str:
    text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\*([^*\n]+?)\*', r'<em>\1</em>', text)
    return text


def convert_md_table_to_html(table_block: str) -> str:
    lines = [line for line in table_block.strip().split('\n') if line.strip()]
    if len(lines) < 2:
        return table_block

    def is_separator_row(line):
        stripped = line.strip().strip('|').strip()
        return bool(re.match(r'^[\s\-:|]+$', stripped)) and '-' in stripped

    def parse_row(line):
        line = line.strip().strip('|')
        cells, current, depth = [], '', 0
        for ch in line:
            if ch == '[':
                depth += 1; current += ch
            elif ch == ']':
                depth -= 1; current += ch
            elif ch == '|' and depth <= 0:
                cells.append(current.strip()); current = ''
            else:
                current += ch
        cells.append(current.strip())
        return cells

    has_separator = any(is_separator_row(line) for line in lines)
    header_cells = parse_row(lines[0])
    data_lines   = [l for l in lines[1:] if not is_separator_row(l)] if has_separator else lines[1:]

    thead = '<thead><tr>' + ''.join(
        f'<th style="border:1px solid #ddd;padding:8px;background:#f3f4f6;font-weight:bold">'
        f'{convert_inline_markdown(c)}</th>'
        for c in header_cells
    ) + '</tr></thead>'

    tbody_rows = []
    for line in data_lines:
        cells = parse_row(line)
        if not any(c.strip() for c in cells):
            continue
        tbody_rows.append(
            '<tr>' + ''.join(
                f'<td style="border:1px solid #ddd;padding:8px;vertical-align:top">'
                f'{convert_inline_markdown(c)}</td>'
                for c in cells
            ) + '</tr>'
        )

    if not tbody_rows:
        return table_block

    tbody = '<tbody>' + ''.join(tbody_rows) + '</tbody>'
    return (
        f'<table class="markdown-table" style="border-collapse:collapse;width:100%;'
        f'margin:1em 0;font-family:Times New Roman,serif">'
        f'{thead}{tbody}</table>'
    )


NEW_FIELD_PATTERN = re.compile(
    r'\[Field Value:\s*(?P<value>\[[^\]]+\]|[^\]]*?)\]'
    r'\{(?P<label>[^}]+?)\}'
    r'(?:\[(?P<closer>\\[^\]]+?)\]|\{(?P<closer2>\\[^}]+?)\})?',
    re.IGNORECASE,
)

_GENERIC_LABELS = frozenset({"placeholder name", "placeholder", "field name", "field"})


def _slugify_field_name(name: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '_', name.strip().lower())
    return slug.strip('_')


def _resolve_field_identity(label_raw: str, closer_raw: str) -> tuple[str, str]:
    label_clean  = label_raw.strip()
    closer_clean = (closer_raw or "").strip().lstrip("\\")
    use_closer = (
        label_clean.lower() in _GENERIC_LABELS
        and closer_clean
        and closer_clean.lower() not in ("field", "")
    )
    if use_closer:
        return closer_clean, closer_clean.replace("_", " ").title()
    return _slugify_field_name(label_clean), label_clean


def extract_and_convert_new_style_fields(markdown: str) -> tuple[str, list[dict]]:
    if not markdown:
        return markdown, []

    field_registry: dict[str, dict] = {}

    for m in NEW_FIELD_PATTERN.finditer(markdown):
        raw_value  = m.group("value").strip()
        label_raw  = m.group("label").strip()
        closer_raw = m.group("closer") or m.group("closer2") or ""
        slug, label = _resolve_field_identity(label_raw, closer_raw)

        if slug not in field_registry:
            instance_id = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex[:6]}"
            field_registry[slug] = {
                "name":        slug,
                "label":       label,
                "type":        "text",
                "placeholder": f"Enter {label.lower()}",
                "required":    False,
                "instanceId":  instance_id,
                "value":       None if raw_value.lower() == "none" else (raw_value or None),
                "isUserAdded": False,
                "isExtracted": True,
            }

    if not field_registry:
        return markdown, []

    total_replaced = 0

    def _replace(m: re.Match) -> str:
        nonlocal total_replaced
        raw_value  = m.group("value").strip()
        label_raw  = m.group("label").strip()
        closer_raw = m.group("closer") or m.group("closer2") or ""
        slug, _    = _resolve_field_identity(label_raw, closer_raw)
        entry      = field_registry.get(slug)
        if entry is None:
            return m.group(0)
        display    = "" if raw_value.lower() == "none" else raw_value
        total_replaced += 1
        return f"[[ID:{entry['name']}:{entry['instanceId']}]]{display}[[/ID]]"

    converted  = NEW_FIELD_PATTERN.sub(_replace, markdown)
    fields_raw = list(field_registry.values())
    logger.info(
        "extract_and_convert_new_style_fields: %d unique fields, %d occurrences",
        len(fields_raw), total_replaced,
    )
    return converted, fields_raw


def convert_markdown_to_html_preserving_format(
    markdown: str, form_fields: List[dict] = None , newline_join: bool = False
) -> str:
    if not markdown or not isinstance(markdown, str):
        return ""

    markdown = re.sub(r'\n{3,}', '\n\n', markdown)

    field_instance_map = {}
    if form_fields:
        for field in form_fields:
            if field.get("name") and field.get("instanceId"):
                field_instance_map[field["name"]] = field["instanceId"]

    field_marker_pattern = r'\[\[ID:([^\]:]+)(?::([^\]]+))?\]\](.*?)\[\[/ID\]\]'
    protected_markers = {}

    def protect_marker(match):
        field_name           = match.group(1)
        existing_instance_id = match.group(2)
        content              = match.group(3)
        instance_id          = existing_instance_id or field_instance_map.get(field_name, "")
        key                  = f"___FIELD_MARKER_{len(protected_markers)}___"
        marker = (
            f"[[ID:{field_name}:{instance_id}]]{content}[[/ID]]"
            if instance_id
            else f"[[ID:{field_name}]]{content}[[/ID]]"
        )
        protected_markers[key] = marker
        return key

    html = re.sub(field_marker_pattern, protect_marker, markdown, flags=re.DOTALL)

    table_pattern    = re.compile(r'((?:[^\n]*\|[^\n]*\n)+)', re.MULTILINE)
    protected_tables = {}

    def is_table_block(block: str) -> bool:
        lines      = [l for l in block.strip().split('\n') if l.strip()]
        pipe_lines = [l for l in lines if '|' in l]
        return len(pipe_lines) >= 2

    def normalize_table_row(line: str) -> str:
        line = line.strip()
        if not line.startswith('|'): line = '| ' + line
        if not line.endswith('|'):   line = line + ' |'
        return line

    def protect_table(match):
        block = match.group(0).strip()
        if not is_table_block(block):
            return match.group(0)
        lines            = block.split('\n')
        normalized_lines = [normalize_table_row(l) for l in lines if l.strip()]
        key              = f"__TABLE_{len(protected_tables)}__"
        protected_tables[key] = convert_md_table_to_html('\n'.join(normalized_lines))
        return key

    html = table_pattern.sub(protect_table, html)
    html = re.sub(r'^#### (.*?)$', r'<h4>\1</h4>', html, flags=re.MULTILINE)
    html = re.sub(r'^### (.*?)$',  r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.*?)$',   r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^# (.*?)$',    r'<h1>\1</h1>', html, flags=re.MULTILINE)
    html = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'\*([^*\n]+?)\*', r'<em>\1</em>', html)
    html = re.sub(r'(?<!\n)\n(?!\n)', '<br>', html)

    block_start = re.compile(r'^(<(h[1-6]|ul|ol|table|div)|___FIELD_MARKER_|__TABLE_)')
    paragraphs  = html.split('\n\n')
    wrapped     = []
    for p in paragraphs:
        p = p.strip()
        if not p: continue
        wrapped.append(p if block_start.match(p) else f'<p>{p}</p>')
    # html = '\n'.join(wrapped)
    html = '\n'.join(wrapped) if newline_join else ''.join(wrapped)

    for key, table_html in protected_tables.items():
        html = html.replace(f'<p>{key}</p>', table_html)
        html = html.replace(key, table_html)

    for key, marker in protected_markers.items():
        html = html.replace(key, marker)

    html = re.sub(
        r'<div align="(center|right|left|justify)">(.*?)</div>',
        r'<div align="\1" style="text-align: \1;">\2</div>',
        html, flags=re.DOTALL,
    )
    html = re.sub(r'  +', lambda m: '&nbsp;' * len(m.group()), html)
    return html


def _stringify(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value)


# ─────────────────────────────────────────────────────────────────────────────
# Redis job store
# ─────────────────────────────────────────────────────────────────────────────

JOB_TTL = 60 * 30  # 30 minutes


def _json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {obj.__class__.__name__} is not JSON serializable")


async def _set_job(job_id: str, data: dict) -> None:
    from app.services.redis_service import redis_service
    try:
        await redis_service.set(
            f"draft_job:{job_id}",
            json.dumps(data, default=_json_serializer),
            ex=JOB_TTL,
        )
    except Exception as err:
        logger.error("Redis SET failed for job %s: %s", job_id, err)
        raise


async def _get_job(job_id: str) -> dict | None:
    from app.services.redis_service import redis_service
    try:
        raw = await redis_service.get(f"draft_job:{job_id}")
        return json.loads(raw) if raw else None
    except Exception as err:
        logger.error("Redis GET failed for job %s: %s", job_id, err)
        raise


# ─────────────────────────────────────────────────────────────────────────────
# Background generation pipeline
# ─────────────────────────────────────────────────────────────────────────────

async def _run_generation_inner(
    job_id: str,
    request_obj: GenerateDraftRequest,
    request_data: dict,
    existing_file,
    current_user: dict,
):
    await _set_job(job_id, {"status": "processing", "progress": "Starting..."})

    composer_agent              = DocumentComposerAgent()
    document_understanding_agent = DocumentUnderstandingAgent()

    template_id       = request_obj.template_id
    document_ids      = request_obj.document_ids or []
    user_instructions = request_obj.user_instructions or ""

    await _set_job(job_id, {"status": "processing", "progress": "Retrieving documents..."})
    doc_content_list = []
    for doc_id in document_ids:
        doc = await DocumentMetadata.find_one(DocumentMetadata.document_id == doc_id)
        if doc and doc.extracted_content:
            doc_content_list.append(doc.extracted_content)

    doc_text_context = "\n\n".join(doc_content_list)

    await _set_job(job_id, {"status": "processing", "progress": "Analysing documents..."})
    document_understanding_response = {}
    try:
        document_understanding_response = await document_understanding_agent.understand(
            doc_text_context, user_instructions
        )
    except Exception as err:
        logger.error("DocumentUnderstandingAgent failed: %s", err)

    jurisdiction      = request_data.get("jurisdiction", "")
    category          = request_data.get("category", "")
    subcategory       = request_data.get("subcategory", "")
    template_raw_text = None

    if template_id:
        try:
            template_raw_text = await template_manager.get_template_content(
                template_id=template_id, tenant_id=current_user["tenant_id"]
            )
        except Exception as err:
            logger.error("Template fetch FAILED id=%s: %s", template_id, err)

    guard_agent  = DraftInputGuardAgent()
    guard_result = await guard_agent.inspect(
        user_instructions=user_instructions,
        template_content=template_raw_text,
        document_understanding=document_understanding_response,
    )
    if not guard_result["passed"]:
        await _set_job(job_id, {
            "status":     "error",
            "error":      guard_result["rejection_message"],
            "error_code": guard_result["rejection_code"],
        })
        return

    await _set_job(job_id, {"status": "processing", "progress": "Drafting document..."})
    compose_result = await composer_agent.compose(
        document_understanding=document_understanding_response,
        category=category,
        jurisdiction=jurisdiction,
        template_raw_text=template_raw_text,
        user_instructions=user_instructions,
        sub_category=subcategory,
    )

    draft_metadata = await draft_service.create_draft_metadata(
        request_obj,
        user_id=current_user["id"],
        tenant_id=current_user["tenant_id"],
        category=category,
        sub_category=subcategory,
        jurisdiction=jurisdiction,
    )

    # ── Increment draft counter + metered billing ─────────────────────────
    await increment_drafts_used(
        tenant_id=current_user["tenant_id"],
        user_id=current_user["id"],
        draft_id=draft_metadata.draft_id,
    )

    await _set_job(job_id, {"status": "processing", "progress": "Finalising..."})

    composed_markdown_raw = compose_result["composed_draft"]
    converted_markdown, new_style_fields = extract_and_convert_new_style_fields(
        composed_markdown_raw
    )

    legacy_tag_names = list(dict.fromkeys(
        re.findall(r'\[\[ID:([^\]:]+)(?::[^\]]*)?\]\]', converted_markdown)
    ))
    new_style_names = {f["name"] for f in new_style_fields}
    form_fields_raw = list(new_style_fields)

    for tag_name in legacy_tag_names:
        if tag_name not in new_style_names:
            instance_id = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex[:6]}"
            form_fields_raw.append({
                "name": tag_name,
                "label": tag_name.replace("_", " ").title(),
                "type": "text",
                "placeholder": f"Enter {tag_name.replace('_', ' ').lower()}",
                "required": False,
                "instanceId": instance_id,
                "value": None,
                "isUserAdded": False,
                "isExtracted": False,
            })

    for field in form_fields_raw:
        if not field.get("instanceId"):
            field["instanceId"] = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex[:6]}"

    initial_draft_html = convert_markdown_to_html_preserving_format(
        converted_markdown, form_fields=form_fields_raw , newline_join=compose_result.get("composition_mode") == "path_b",
    )

    draft_content    = DraftContent(html=initial_draft_html, format_version="1.0")
    structured_fields = [
        FormField(
            name=f.get("name"),
            label=f.get("label", f.get("name")),
            type=f.get("type", "text"),
            placeholder=f.get("placeholder", ""),
            required=f.get("required", False),
            instanceId=f.get("instanceId"),
            value=_stringify(f.get("value")),
            isUserAdded=f.get("isUserAdded", False),
            isExtracted=f.get("isExtracted", False),
        )
        for f in form_fields_raw
    ]

    initial_version_request = VersionCreate(
        draft_id=draft_metadata.draft_id,
        content=draft_content.dict(),
        active_fields=[f.dict() for f in structured_fields],
        draft_title=draft_metadata.draft_title,
    )
    await create_version(
        initial_version_request,
        user_id=current_user["id"],
        tenant_id=current_user["tenant_id"],
    )

    logger.info("Job %s: done", job_id)
    await _set_job(job_id, {
        "status": "done",
        "result": {
            "draft_id":       draft_metadata.draft_id,
            "fields":         [f.dict() for f in structured_fields],
            "initial_draft":  draft_content.dict(),
            "field_values":   {f.label: f.value for f in structured_fields if f.value},
            "draft_title":    draft_metadata.draft_title,
            "version_number": 1,
        },
    })


async def _run_generation(
    job_id: str,
    request_obj: GenerateDraftRequest,
    request_data: dict,
    existing_file,
    current_user: dict,
):
    try:
        await asyncio.wait_for(
            _run_generation_inner(job_id, request_obj, request_data, existing_file, current_user),
            timeout=1500,
        )
    except asyncio.TimeoutError:
        logger.error("Job %s timed out after 1500s", job_id)
        await _set_job(job_id, {"status": "error", "error": "Generation timed out. Please retry."})
    except asyncio.CancelledError:
        logger.warning("Job %s was cancelled", job_id)
        await _set_job(job_id, {"status": "error", "error": "Task was cancelled."})
        raise
    except Exception as exc:
        logger.error("Draft generation job %s failed: %s", job_id, exc, exc_info=True)
        await _set_job(job_id, {"status": "error", "error": str(exc)})


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

 
@router.get("/trial-status")
async def get_trial_status(current_user=Depends(get_current_user)):
    from app.middlewares.trial_guard import (
        _get_active_sub,
        _maybe_reset_cycle,
        _maybe_reset_user_cycle,
        _next_reset,
        _get_user_by_id,
        _cycle_label,
        _is_free_trial,
    )
 
    sub = await _get_active_sub(current_user["tenant_id"])
 
    if not sub:
        return {
            "plan_tier":             "free_trial",
            "plan_name":             "Free Trial",
            "term_unit":             None,
            "frequency":             None,
            "draft_include":         10,
            "drafts_used":           0,
            "drafts_remaining":      10,
            "over_quota":            False,
            "limit_reached":         False,
            "cycle_start":           None,
            "next_reset_date":       None,
            "cycle_label":           "trial",
            "tenant_drafts_used":    0,
            "tenant_drafts_include": 10,
        }
 
    sub  = await _maybe_reset_cycle(sub)
    user = await _get_user_by_id(current_user["id"])
 
    if user:
        user          = await _maybe_reset_user_cycle(user, sub)
        drafts_used   = user.draft_used
        draft_include = user.draft_include
    else:
        drafts_used   = sub.drafts_used
        draft_include = sub.included_drafts
 
    tier       = PlanTier(sub.plan_tier)
    over_quota = drafts_used >= draft_include
    display    = PLAN_DISPLAY.get(tier, {})
    nr         = _next_reset(sub)
    label      = _cycle_label(sub)
    frequency  = "yearly" if sub.term_unit == TERM_YEARLY else (
                 "monthly" if sub.term_unit == TERM_MONTHLY else None)
 
    return {
        # ── User-level (drives all UI quota display) ───────────────────
        "plan_tier":        sub.plan_tier,
        "plan_name":        display.get("name", sub.plan_tier),
        "term_unit":        sub.term_unit,
        "frequency":        frequency,
        "draft_include":    draft_include,
        "drafts_used":      drafts_used,
        "drafts_remaining": max(0, draft_include - drafts_used),
        "over_quota":       over_quota,
        "limit_reached":    over_quota,
        "cycle_start":      sub.cycle_start.isoformat() if sub.cycle_start else None,
        "next_reset_date":  nr.strftime("%Y-%m-%d") if nr else None,
        "cycle_label":      label,
        # ── Tenant aggregate (for admin) ───────────────────────────────
        "tenant_drafts_used":    sub.drafts_used,
        "tenant_drafts_include": sub.included_drafts,
    }
 


@router.post("/start-generation")
async def start_generation(
    request: str = Form(...),
    existing_file: Optional[UploadFile] = File(None),
    # ↓ trial guard — replaces bare get_current_user
    current_user=Depends(check_draft_creation_allowed),
):
    """Kick off async generation; return job_id immediately."""
    try:
        request_data = json.loads(request)
        request_obj  = GenerateDraftRequest(**request_data)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}")

    job_id = str(uuid.uuid4())

    try:
        await _set_job(job_id, {"status": "processing", "progress": "Queued..."})
    except Exception:
        raise HTTPException(status_code=503, detail="Job store unavailable. Redis may be down.")

    # NOTE: increment_drafts_used is called inside _run_generation_inner
    # after draft_metadata is created, so the counter only moves on success.
    asyncio.create_task(
        _run_generation(job_id, request_obj, request_data, existing_file, current_user)
    )

    return {"job_id": job_id}


@router.get("/job-status/{job_id}")
async def get_job_status(job_id: str, current_user=Depends(get_current_user)):
    try:
        job = await _get_job(job_id)
    except Exception:
        raise HTTPException(status_code=503, detail="Job store unavailable.")
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/generate-draft", response_model=FormFieldsResponse)
async def generate_draft(
    request: str = Form(...),
    existing_file: Optional[UploadFile] = File(None),
    # ↓ trial guard — replaces bare get_current_user
    current_user=Depends(check_draft_creation_allowed),
    use_existing_draft: bool = Form(False),
):
    token_session = None
    try:
        request_data = json.loads(request)
        request_obj  = GenerateDraftRequest(**request_data)

        token_session = TokenTracker.start_session(
            lifecycle_type="draft_creation",
            lifecycle_id="pending",
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
            metadata={"template_id": request_obj.template_id},
        )

        composer_agent              = DocumentComposerAgent()
        document_understanding_agent = DocumentUnderstandingAgent()

        template_id       = request_obj.template_id
        document_ids      = request_obj.document_ids or []
        user_instructions = request_obj.user_instructions or ""

        doc_content_list = []
        for doc_id in document_ids:
            doc = await DocumentMetadata.find_one(DocumentMetadata.document_id == doc_id)
            if doc and doc.extracted_content:
                doc_content_list.append(doc.extracted_content)

        doc_text_context            = "\n\n".join(doc_content_list)
        document_understanding_response = {}
        try:
            document_understanding_response = await document_understanding_agent.understand(
                doc_text_context, user_instructions
            )
        except Exception as err:
            logger.error("DocumentUnderstandingAgent failed: %s", err, exc_info=True)

        jurisdiction      = request_data.get("jurisdiction", "")
        category          = request_data.get("category", "")
        subcategory       = request_data.get("subcategory", "")
        template_raw_text: Optional[str] = None

        if template_id:
            try:
                template_raw_text = await template_manager.get_template_content(
                    template_id=template_id,
                    tenant_id=current_user["tenant_id"],
                )
            except Exception as err:
                logger.error("Template fetch FAILED id=%s: %s", template_id, err, exc_info=True)
                template_raw_text = None

        guard_agent  = DraftInputGuardAgent()
        guard_result = await guard_agent.inspect(
            user_instructions=user_instructions,
            template_content=template_raw_text,
            document_understanding=document_understanding_response,
        )
        if not guard_result["passed"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "error_code":      guard_result["rejection_code"],
                    "error_message":   guard_result["rejection_message"],
                    "blocked_surface": guard_result["blocked_surface"],
                },
            )

        try:
            compose_result = await composer_agent.compose(
                document_understanding=document_understanding_response,
                category=category,
                jurisdiction=jurisdiction,
                template_raw_text=template_raw_text,
                user_instructions=user_instructions,
                sub_category=subcategory,
            )
        except Exception as err:
            logger.error("DocumentComposerAgent failed: %s", err, exc_info=True)
            raise HTTPException(status_code=500, detail=f"Draft composition failed: {err}")

        draft_metadata = await draft_service.create_draft_metadata(
            request_obj,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
            category=category,
            sub_category=subcategory,
            jurisdiction=jurisdiction,
        )

        if token_session:
            token_session.lifecycle_id = draft_metadata.draft_id

        # ── Increment draft counter + metered billing ──────────────────────
        billing_info = await increment_drafts_used(
            tenant_id=current_user["tenant_id"],
            user_id=current_user["id"],
            draft_id=draft_metadata.draft_id,
        )
        logger.info(
            "Draft created: id=%s metered=%s used=%d/%d",
            draft_metadata.draft_id,
            billing_info.get("drafts_used"),
            billing_info.get("included_drafts"),
        )

        composed_markdown_raw = compose_result["composed_draft"]
        converted_markdown, new_style_fields = extract_and_convert_new_style_fields(
            composed_markdown_raw
        )

        legacy_tag_names = list(dict.fromkeys(
            re.findall(r'\[\[ID:([^\]:]+)(?::[^\]]*)?\]\]', converted_markdown)
        ))
        new_style_names = {f["name"] for f in new_style_fields}
        form_fields_raw: List[dict] = list(new_style_fields)

        for tag_name in legacy_tag_names:
            if tag_name not in new_style_names:
                instance_id = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex[:6]}"
                form_fields_raw.append({
                    "name": tag_name,
                    "label": tag_name.replace("_", " ").title(),
                    "type": "text",
                    "placeholder": f"Enter {tag_name.replace('_', ' ').lower()}",
                    "required": False,
                    "instanceId": instance_id,
                    "value": None,
                    "isUserAdded": False,
                    "isExtracted": False,
                })

        for field in form_fields_raw:
            if not field.get("instanceId"):
                field["instanceId"] = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex[:6]}"

        initial_draft_html = convert_markdown_to_html_preserving_format(
            converted_markdown, form_fields=form_fields_raw , newline_join=compose_result.get("composition_mode") == "path_b",
        )

        draft_content = DraftContent(html=initial_draft_html, format_version="1.0")

        structured_fields: List[FormField] = [
            FormField(
                name=f.get("name"),
                label=f.get("label", f.get("name")),
                type=f.get("type", "text"),
                placeholder=f.get("placeholder", ""),
                required=f.get("required", False),
                instanceId=f.get("instanceId"),
                value=_stringify(f.get("value")),
                isUserAdded=f.get("isUserAdded", False),
                isExtracted=f.get("isExtracted", False),
            )
            for f in form_fields_raw
        ]

        initial_version_request = VersionCreate(
            draft_id=draft_metadata.draft_id,
            content=draft_content.dict(),
            active_fields=[f.dict() for f in structured_fields],
            draft_title=draft_metadata.draft_title,
        )
        await create_version(
            initial_version_request,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )

        if token_session:
            TokenTracker.finalize_session()

        response = FormFieldsResponse(
            draft_id=draft_metadata.draft_id,
            fields=structured_fields,
            initial_draft=draft_content,
            field_values={f.label: f.value for f in structured_fields if f.value},
            draft_title=draft_metadata.draft_title,
        )

        # Attach billing info so the frontend can show the metered notification
        # without a separate round-trip.
        response_dict         = response.dict()
        response_dict["billing"] = billing_info
        return response_dict

    except json.JSONDecodeError as exc:
        if token_session: TokenTracker.finalize_session()
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}")
    except HTTPException:
        if token_session: TokenTracker.finalize_session()
        raise
    except Exception as exc:
        if token_session: TokenTracker.finalize_session()
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error generating draft: {exc}")


@router.get("/list", response_model=DraftListResponse)
async def list_drafts(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None),
    current_user=Depends(get_current_user),
):
    try:
        return await draft_service.list_drafts(
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
            page=page,
            limit=limit,
            search=search,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error listing drafts: {exc}")


@router.get("/{draft_id}")
async def get_draft_metadata(draft_id: str, current_user=Depends(get_current_user)):
    try:
        draft = await draft_service.get_draft_metadata(
            draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not draft:
            raise HTTPException(status_code=404, detail="Draft not found")
        return {
            "draft_id":              draft.draft_id,
            "draft_title":           draft.draft_title,
            "template_id":           draft.template_id,
            "created_at":            draft.created_at.isoformat() if draft.created_at else None,
            "last_modified":         draft.last_modified.isoformat() if draft.last_modified else None,
            "version_count":         draft.version_count,
            "latest_version_number": draft.latest_version_number,
            "user_id":               draft.user_id,
            "tenant_id":             draft.tenant_id,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error getting draft: {exc}")


@router.put("/{draft_id}")
async def update_draft(
    draft_id: str,
    request: UpdateDraftRequest,
    current_user=Depends(get_current_user),
):
    try:
        updated_draft = await draft_service.update_draft_metadata(
            draft_id, request,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not updated_draft:
            raise HTTPException(status_code=404, detail="Draft not found")
        return {
            "success":     True,
            "message":     "Draft updated successfully",
            "draft_id":    updated_draft.draft_id,
            "draft_title": updated_draft.draft_title,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error updating draft: {exc}")


@router.delete("/{draft_id}")
async def delete_draft(draft_id: str, current_user=Depends(get_current_user)):
    try:
        success = await draft_service.delete_draft(
            draft_id,
            user_id=current_user["id"],
            tenant_id=current_user["tenant_id"],
        )
        if not success:
            raise HTTPException(status_code=404, detail="Draft not found")
        return {"success": True, "message": "Draft deleted successfully", "draft_id": draft_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error deleting draft: {exc}")


@router.post("/prompt-suggestions", response_model=PromptSuggestionResponse)
async def get_prompt_suggestions(
    request: PromptSuggestionRequest,
    current_user=Depends(get_current_user),
):
    try:
        user_id   = current_user["id"]
        tenant_id = current_user["tenant_id"]

        template_text = ""
        if request.template_id:
            try:
                cache_entry = await TemplateCache.find_one(
                    TemplateCache.template_id == request.template_id
                )
                if cache_entry and cache_entry.extracted_content:
                    template_text = cache_entry.extracted_content
            except Exception as exc:
                logger.error("Error retrieving template from cache: %s", exc)

        document_text = ""
        if request.document_ids:
            try:
                combined_docs = []
                for doc_id in request.document_ids:
                    results = await embedding_service.search_user_documents(
                        user_id=user_id,
                        tenant_id=tenant_id,
                        query_text="document content",
                        document_ids=[doc_id],
                        top_k=10,
                    )
                    sorted_results   = sorted(results, key=lambda x: x.get('chunk_index', 999))
                    first_page_chunks = sorted_results[:8]
                    if first_page_chunks:
                        combined_docs.append("\n".join(c['content'] for c in first_page_chunks))
                document_text = "\n\n---\n\n".join(combined_docs)
            except Exception as exc:
                logger.error("Error retrieving documents: %s", exc)

        if not template_text and not document_text:
            return PromptSuggestionResponse(
                suggestions=[
                    PromptSuggestion(
                        instruction=f"Parties involved in this {request.category}",
                        suggestion=f"Include a clear statement of all parties and their roles in this {request.category}",
                    ),
                    PromptSuggestion(
                        instruction="Subject matter and purpose",
                        suggestion=f"Specify the subject matter, purpose, and scope of this {request.category}",
                    ),
                    PromptSuggestion(
                        instruction="Relevant dates and time periods",
                        suggestion=f"Include all relevant dates, deadlines, and time periods for this {request.category}",
                    ),
                ]
            )

        agent_message = {
            "jurisdiction":  request.jurisdiction,
            "category":      request.category,
            "document_text": document_text[:3000] if document_text else "",
            "template_text": template_text[:2000] if template_text else "",
        }

        response     = await agent.on_message(agent_message)
        instructions = response.get("instructions", [])

        if not instructions:
            return PromptSuggestionResponse(
                suggestions=[
                    PromptSuggestion(instruction="Parties and their roles",
                                     suggestion=f"Include all parties and their specific roles in this {request.category}"),
                    PromptSuggestion(instruction="Key dates and deadlines",
                                     suggestion="Specify all relevant dates, deadlines, and time periods"),
                    PromptSuggestion(instruction="Statutory provisions",
                                     suggestion="Include applicable statutory provisions and legal references"),
                ]
            )

        return PromptSuggestionResponse(
            suggestions=[
                PromptSuggestion(
                    instruction=item.get("instruction", ""),
                    suggestion=item.get("suggestion", ""),
                )
                for item in instructions
            ]
        )

    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to generate prompt suggestions: {exc}")