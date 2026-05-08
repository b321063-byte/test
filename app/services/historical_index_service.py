import os
import logging
from typing import List, Dict, Optional, Any
 
from dotenv import load_dotenv
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
 
load_dotenv()

logger = logging.getLogger(__name__)

_SEARCH_EP    = os.getenv("HIST_SEARCH_ENDPOINT")
_SEARCH_KEY   = os.getenv("HIST_SEARCH_API_KEY")
_SEARCH_KEY   = os.getenv("HIST_SEARCH_API_KEY")
_CHUNKS_INDEX = os.getenv("HIST_SEARCH_INDEX_NAME", "legal-drafts-chunks")


class HistoricalIndexService: 
    def __init__(self) -> None:
        if not _SEARCH_EP or not _SEARCH_KEY:
            logger.warning(
                "HistoricalIndexService: AZURE_SEARCH_ENDPOINT or "
                "AZURE_HISTO_SEARCH_KEY not set — service disabled. "
                "Set both env vars to enable historical draft benchmarking."
            )
            self._client: Optional[SearchClient] = None
            return
 
        try:
            self._client = SearchClient(
                endpoint=_SEARCH_EP,
                index_name=_CHUNKS_INDEX,
                credential=AzureKeyCredential(_SEARCH_KEY),
            )
            logger.info(
                f"HistoricalIndexService: connected to '{_CHUNKS_INDEX}' "
                f"at {_SEARCH_EP}"
            )
        except Exception as exc:
            logger.error(
                f"HistoricalIndexService: SearchClient init failed — {exc}. "
                "Service disabled."
            )
            self._client = None
 
    @property
    def is_available(self) -> bool:
        return self._client is not None
 
    def search_by_text(
        self,
        query:      str,
        category:   Optional[str] = None,
        top_k:      int           = 20,
        court_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not self._client:
            logger.info("HistoricalIndexService: client not available — returning [].")
            return []
 
        if not query or len(query.strip()) < 3:
            logger.warning("HistoricalIndexService: query too short — returning [].")
            return []
 
        filter_parts: List[str] = []
        if category:
            safe_category = category.replace("'", "''")
            filter_parts.append(f"category eq '{safe_category}'")
        if court_type:
            safe_court = court_type.replace("'", "''")
            filter_parts.append(f"court_type eq '{safe_court}'")
        odata_filter = " and ".join(filter_parts) or None
 
        try:
            results = self._client.search(
                search_text=query,
                search_fields=["chunk_text", "section_title", "draft_title"],
                filter=odata_filter,
                top=top_k,
                semantic_configuration_name="semantic-config",
                query_type="semantic",
                select=[
                    "chunk_id",
                    "chunk_text",
                    "section_title",
                    "draft_title",
                    "category",
                    "court_type",
                ],
            )
            chunks = [dict(r) for r in results]
            logger.info(
                f"HistoricalIndexService: {len(chunks)} chunk(s) retrieved | "
                f"category={category!r} | query={query!r:.60}"
            )
            return chunks
 
        except Exception as exc:
            logger.warning(
                f"HistoricalIndexService: search failed — {exc}. Returning []."
            )
            return []
 
_instance: Optional[HistoricalIndexService] = None
 
 
def get_historical_index_service() -> HistoricalIndexService:
    global _instance
    if _instance is None:
        _instance = HistoricalIndexService()
    return _instance