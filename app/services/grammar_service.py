import logging
import hashlib
import json
import asyncio
from typing import Dict, Any, List, Optional
from datetime import datetime
import re

from app.agents.GrammarCorrectionAgent import LegalGrammarCorrectionAgent
from app.services.redis_service import redis_service
from app.schemas.language_tool import GrammarCorrection, ParagraphContent

logger = logging.getLogger(__name__)


class GrammarService:
    def __init__(self):
        self.cache_ttl = 3600
        self.llm_timeout = 6000  
        self.grammar_agent = LegalGrammarCorrectionAgent(redis_service=redis_service)

        logger.info("GrammarService initialized (batch LLM mode)")

    # Normalize HTML for stable hashing
    def _normalize_for_hashing(self, html: str) -> str:
        text = re.sub(
            r'<span[^>]*class="field-marker"[^>]*>.*?</span>',
            lambda m: m.group(0).replace('<span', '<FIELD>').replace('</span>', '</FIELD>'),
            html
        )
        text = re.sub(r'<[^>]+>', '', text)
        text = re.sub(r'\s+', ' ', text).strip()
        text = text.replace('\u201c', '"').replace('\u201d', '"')
        text = text.replace('\u2018', "'").replace('\u2019', "'")
        return text.lower()

    def _create_cache_key(
        self,
        user_id: str,
        draft_id: str,
        paragraph_id: str,
        content_hash: str
    ) -> str:
        return f"grammar:para:{user_id}:{draft_id}:{paragraph_id}:{content_hash}"

    # Extract and protect field markers, returning cleaned html and marker map
    def _extract_field_markers(self, html: str) -> tuple:
        field_marker_pattern = re.compile(
            r'<span[^>]*class="field-marker"[^>]*>.*?</span>',
            re.DOTALL | re.IGNORECASE
        )
        markers: Dict[str, str] = {}
        counter = 0

        def replacer(match):
            nonlocal counter
            placeholder = f"[[FIELD_MARKER_{counter}]]"
            markers[placeholder] = match.group(0)
            counter += 1
            return placeholder

        cleaned_html = field_marker_pattern.sub(replacer, html)
        return cleaned_html, markers

    # Restore field markers from placeholders.
    def _restore_field_markers(self, html: str, marker_map: Dict[str, str]) -> str:
        for placeholder, original in marker_map.items():
            html = html.replace(placeholder, original)
        return html

    
    async def _get_cached_corrections(
        self,
        user_id: str,
        draft_id: str,
        paragraph_id: str,
        content_hash: str
    ) -> Optional[List[Dict[str, Any]]]:
        cache_key = self._create_cache_key(user_id, draft_id, paragraph_id, content_hash)
        cached = await redis_service.get(cache_key)
        if cached:
            return json.loads(cached)
        return None

    async def _cache_corrections(
        self,
        user_id: str,
        draft_id: str,
        paragraph_id: str,
        content_hash: str,
        corrections: List[GrammarCorrection]
    ):
        cache_key = self._create_cache_key(user_id, draft_id, paragraph_id, content_hash)
        await redis_service.set(
            cache_key,
            json.dumps([c.dict() for c in corrections]),
            ex=self.cache_ttl
        )

    
    def _build_corrections(
        self,
        paragraph: ParagraphContent,
        raw_corrections: List[Dict[str, Any]]
    ) -> List[GrammarCorrection]:
        corrections: List[GrammarCorrection] = []

        for corr_data in raw_corrections:
            original = corr_data.get("original_text", "")
            corrected = corr_data.get("corrected_text", "")

            if not original:
                continue

            start = paragraph.text_content.find(original)
            if start == -1:
                logger.warning(
                    f"Could not locate text span in paragraph "
                    f"{paragraph.paragraph_id[:8]}: '{original[:60]}'"
                )
                continue

            corrections.append(GrammarCorrection(
                paragraph_id=paragraph.paragraph_id,
                start_offset=start,
                end_offset=start + len(original),
                original_text=original,
                corrected_text=corrected,
                error_type=corr_data.get("error_type", "grammar"),
                rule_id=corr_data.get("rule_id"),
                message=corr_data.get("message"),
                confidence=corr_data.get("confidence", 0.9),
            ))

        return corrections

    
    async def _process_paragraphs_batch(
        self,
        paragraphs: List[ParagraphContent]
    ) -> Dict[str, List[GrammarCorrection]]:
        if not paragraphs:
            return {}

        # Prepare batch payload — strip field markers per paragraph
        batch_input = []
        marker_maps: Dict[str, Dict[str, str]] = {}

        for para in paragraphs:
            html_clean, markers = self._extract_field_markers(para.html_content)
            marker_maps[para.paragraph_id] = markers
            batch_input.append({
                "paragraph_id": para.paragraph_id,
                "html_content": html_clean,
                "text_content": para.text_content,
            })

        try:
            raw_by_id: Dict[str, List[Dict[str, Any]]] = await asyncio.wait_for(
                self.grammar_agent.get_corrections_json_batch(batch_input),
                timeout=self.llm_timeout
            )
        except asyncio.TimeoutError:
            logger.error(
                f"Timeout on batch LLM call for "
                f"{len(paragraphs)} paragraphs"
            )
            return {p.paragraph_id: [] for p in paragraphs}
        except Exception as e:
            logger.error(f"Error in batch LLM call: {e}")
            return {p.paragraph_id: [] for p in paragraphs}

        # Build GrammarCorrection objects per paragraph
        result: Dict[str, List[GrammarCorrection]] = {}
        para_map = {p.paragraph_id: p for p in paragraphs}

        for para_id, raw_corrections in raw_by_id.items():
            para = para_map.get(para_id)
            if para is None:
                logger.warning(f"LLM returned unknown paragraph_id: {para_id}")
                continue
            result[para_id] = self._build_corrections(para, raw_corrections)

        # Paragraphs the LLM silently omitted → empty list
        for para in paragraphs:
            if para.paragraph_id not in result:
                logger.warning(
                    f"LLM did not return results for paragraph "
                    f"{para.paragraph_id[:8]} — treating as no corrections"
                )
                result[para.paragraph_id] = []

        return result

    
    async def check_grammar(
        self,
        paragraphs: List[ParagraphContent],
        draft_id: str,
        user_id: str,
        tenant_id: str
    ) -> Dict[str, Any]:
        
        start_time = datetime.utcnow()

        if not paragraphs:
            return {
                "corrections": [],
                "total_corrections": 0,
                "paragraphs_processed": 0,
                "paragraphs_cached": 0,
                "total_paragraphs": 0,
            }

        #compute hashes and check cache concurrently
        hashes: Dict[str, str] = {}
        for para in paragraphs:
            normalized = self._normalize_for_hashing(para.html_content)
            hashes[para.paragraph_id] = hashlib.sha256(normalized.encode()).hexdigest()

        cache_results = await asyncio.gather(*[
            self._get_cached_corrections(
                user_id, draft_id, para.paragraph_id, hashes[para.paragraph_id]
            )
            for para in paragraphs
        ])

        # split into cached vs uncached 
        cached_map: Dict[str, List[Dict[str, Any]]] = {}
        uncached_paragraphs: List[ParagraphContent] = []

        for para, cached in zip(paragraphs, cache_results):
            if cached is not None:
                cached_map[para.paragraph_id] = cached
                logger.info(f"Cache HIT:  paragraph {para.paragraph_id[:8]}...")
            else:
                uncached_paragraphs.append(para)
                logger.info(f"Cache MISS: paragraph {para.paragraph_id[:8]}...")

        # LLM call 
        fresh_map: Dict[str, List[GrammarCorrection]] = {}
        if uncached_paragraphs:
            logger.info(
                f"Sending {len(uncached_paragraphs)} paragraph(s) to LLM in one batch call"
            )
            fresh_map = await self._process_paragraphs_batch(uncached_paragraphs)

        # cache fresh results concurrently
        if fresh_map:
            await asyncio.gather(*[
                self._cache_corrections(
                    user_id, draft_id,
                    para.paragraph_id,
                    hashes[para.paragraph_id],
                    fresh_map[para.paragraph_id]
                )
                for para in uncached_paragraphs
            ])

        # merge in original paragraph order
        all_corrections: List[GrammarCorrection] = []
        total_tokens_used = 0

        for para in paragraphs:
            pid = para.paragraph_id
            if pid in cached_map:
                all_corrections.extend(
                    GrammarCorrection(**c) for c in cached_map[pid]
                )
            elif pid in fresh_map:
                all_corrections.extend(fresh_map[pid])
                total_tokens_used += len(para.html_content) // 4

       
        paragraphs_processed = len(uncached_paragraphs)
        paragraphs_cached = len(cached_map)

        logger.info(
            f"Grammar check completed: {len(all_corrections)} corrections, "
            f"{paragraphs_processed} LLM-processed, {paragraphs_cached} cached"
        )

        return {
            "corrections": all_corrections,
            "total_corrections": len(all_corrections),
            "paragraphs_processed": paragraphs_processed,
            "paragraphs_cached": paragraphs_cached,
            "total_paragraphs": len(paragraphs),
            
        }

    async def clear_draft_cache(self, draft_id: str, user_id: str) -> int:
        pattern = f"grammar:para:{user_id}:{draft_id}:*"
        deleted_count = await redis_service.delete_pattern(pattern)
        logger.info(f"Cleared grammar cache for draft {draft_id}: {deleted_count} entries")
        return deleted_count


# Singleton instance
grammar_service = GrammarService()