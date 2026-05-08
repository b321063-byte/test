import os
import hashlib
from typing import List, Dict, Optional
from urllib.parse import unquote

from app.services.azure_template_service import AzureTemplateService
from app.services.extraction_service import extraction_service, ExtractionContext
from app.models.template import TemplateCache
from app.utils.api_key import get_jurisdiction_blob_connection_string


class TemplateManager:
    def __init__(self):
        # Default client — always points to the local region's blob account.
        # Used for ALL user operations (upload / delete / list / download).
        self.azure_storage = AzureTemplateService()
        self.PLATFORM_PREFIX = "platform"
        self.USER_PREFIX = "user"
        self.ENABLE_CACHE = True

    # -------------------------------------------------------------------------
    # Storage helpers
    # -------------------------------------------------------------------------

    def _get_platform_storage(self, jurisdiction: str) -> AzureTemplateService:
        """
        Returns a storage client pointed at the blob account for the given
        jurisdiction. Creates a fresh instance per call — lightweight because
        BlobServiceClient is only opened inside async context managers.
        """
        conn_str = get_jurisdiction_blob_connection_string(jurisdiction)
        return AzureTemplateService(connection_string=conn_str)

    # -------------------------------------------------------------------------
    # ID + path helpers
    # -------------------------------------------------------------------------

    def _make_template_id(self, blob_path: str) -> str:
        return hashlib.sha256(blob_path.encode()).hexdigest()[:32]

    def _build_platform_prefix(
        self,
        category: str,
        subcategory: Optional[str] = None,
    ) -> str:
        parts = [self.PLATFORM_PREFIX, category]
        if subcategory:
            parts.append(subcategory)
        return "/".join(parts) + "/"

    def _build_user_prefix(
        self,
        jurisdiction: str,
        category: str,
        user_id: str,
        subcategory: Optional[str] = None,
    ) -> str:
        parts = [self.USER_PREFIX, jurisdiction, category]
        if subcategory:
            parts.append(subcategory)
        parts.append(user_id)
        return "/".join(parts) + "/"

    def _blob_path_from_url(self, url: str) -> str:
        clean = url.split("?")[0]
        if "/templates/" in clean:
            return unquote(clean.split("/templates/", 1)[1])
        return unquote("/".join(clean.rstrip("/").split("/")[-5:]))

    # -------------------------------------------------------------------------
    # Stub caching
    # -------------------------------------------------------------------------

    async def _ensure_cache_stub(
        self,
        template_id: str,
        blob_path: str,
        filename: str,
        category: Optional[str] = None,
        subcategory: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        user_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> None:
        existing = await TemplateCache.find_one({"template_id": template_id})
        if existing:
            return

        ext = os.path.splitext(filename)[1].lower()
        stub = TemplateCache(
            template_id=template_id,
            blob_path=blob_path,
            extracted_content="",
            category=category,
            subcategory=subcategory,
            jurisdiction=jurisdiction,
            user_id=user_id,
            tenant_id=tenant_id,
            original_filename=filename,
            file_extension=ext,
        )
        try:
            await stub.insert()
            print(f"Stub cached: {filename} -> {template_id}")
        except Exception as e:
            print(f"Stub cache insert skipped (likely duplicate): {e}")

    # -------------------------------------------------------------------------
    # Platform templates — routes to the jurisdiction's blob account
    # -------------------------------------------------------------------------

    async def get_platform_templates(
        self,
        category: str,
        subcategory: Optional[str] = None,
        jurisdiction: Optional[str] = None,
    ) -> List[dict]:
        if not jurisdiction:
            raise ValueError("jurisdiction is required for platform templates")

        # Use the blob account for the requested jurisdiction, not the local one
        storage = self._get_platform_storage(jurisdiction)
        prefix = self._build_platform_prefix(category, subcategory)
        raw = await storage.list_templates(prefix)

        results = []
        for t in raw:
            blob_path = self._blob_path_from_url(t["url"])
            tid = self._make_template_id(blob_path)

            # Store jurisdiction in stub so get_template_content can pick the
            # right storage client later without an extra lookup
            await self._ensure_cache_stub(
                template_id=tid,
                blob_path=blob_path,
                filename=t["name"],
                category=category,
                subcategory=subcategory,
                jurisdiction=jurisdiction,   # ← critical for stub-hit downloads
                user_id=None,
            )

            results.append({
                "template_id": tid,
                "blob_path": blob_path,
                "name": t["name"],
                "category": category,
                "subcategory": subcategory,
                "source": "platform",
                "user_id": None,
                "jurisdiction": jurisdiction,
            })
        return results

    # -------------------------------------------------------------------------
    # User templates — always use local-region storage (self.azure_storage)
    # -------------------------------------------------------------------------

    async def get_user_templates(
        self,
        jurisdiction: str,
        category: str,
        user_id: str,
        subcategory: Optional[str] = None,
    ) -> List[dict]:
        prefix = self._build_user_prefix(jurisdiction, category, user_id, subcategory)
        # self.azure_storage = local region blob — correct for user data
        raw = await self.azure_storage.list_templates(prefix)

        results = []
        for t in raw:
            blob_path = self._blob_path_from_url(t["url"])
            tid = self._make_template_id(blob_path)

            await self._ensure_cache_stub(
                template_id=tid,
                blob_path=blob_path,
                filename=t["name"],
                category=category,
                subcategory=subcategory,
                jurisdiction=jurisdiction,
                user_id=user_id,
            )

            results.append({
                "template_id": tid,
                "blob_path": blob_path,
                "name": t["name"],
                "jurisdiction": jurisdiction,
                "category": category,
                "subcategory": subcategory,
                "source": "user",
                "user_id": user_id,
            })
        return results

    async def upload_user_template(
        self,
        file_content: bytes,
        filename: str,
        jurisdiction: str,
        category: str,
        user_id: str,
        tenant_id: str,
        subcategory: Optional[str] = None,
        metadata: Optional[Dict] = None,
    ) -> dict:
        prefix = self._build_user_prefix(jurisdiction, category, user_id, subcategory)
        blob_path = f"{prefix}{filename}"
        template_id = self._make_template_id(blob_path)

        # Always upload to local-region blob
        upload_result = await self.azure_storage.upload_template(
            blob_path=blob_path,
            file_content=file_content,
            metadata=metadata or {},
        )

        try:
            await self._extract_and_cache_template(
                template_id=template_id,
                blob_path=blob_path,
                template_url=upload_result.get("url"),
                file_content=file_content,
                filename=filename,
                jurisdiction=jurisdiction,
                category=category,
                subcategory=subcategory,
                user_id=user_id,
                tenant_id=tenant_id,
            )
            print(f"Template cached: {filename} -> {template_id}")
        except Exception as e:
            print(f"Cache failed: {e}")

        return {
            "template_id": template_id,
            "blob_path": blob_path,
            "filename": filename,
            "jurisdiction": jurisdiction,
            "category": category,
            "subcategory": subcategory,
        }

    async def delete_user_template(self, template_id: str, user_id: str) -> bool:
        cache_entry = await TemplateCache.find_one(
            {"template_id": template_id, "user_id": user_id}
        )
        if not cache_entry:
            return False
        # Always delete from local-region blob
        deleted = await self.azure_storage.delete_template(cache_entry.blob_path)
        if deleted:
            await cache_entry.delete()
        return deleted

    # -------------------------------------------------------------------------
    # Extraction + full caching
    # -------------------------------------------------------------------------

    async def _extract_and_cache_template(
        self,
        template_id: str,
        blob_path: str,
        template_url: str,
        file_content: bytes,
        filename: str,
        jurisdiction: Optional[str] = None,
        category: Optional[str] = None,
        subcategory: Optional[str] = None,
        user_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> TemplateCache:
        ext = os.path.splitext(filename)[1].lower()

        if ext == ".txt":
            extracted_content = file_content.decode("utf-8")
        elif ext in [".pdf", ".docx", ".doc"]:
            result = extraction_service.extract_from_bytes(
                file_content=file_content,
                filename=filename,
                context=ExtractionContext.TEMPLATE,
            )
            extracted_content = result.content
        else:
            raise ValueError(f"Unsupported format: {ext}")

        existing = await TemplateCache.find_one({"template_id": template_id})
        if existing:
            existing.extracted_content = extracted_content
            existing.original_filename = filename
            existing.blob_path = blob_path
            await existing.save()
            print(f"Cache updated (extraction complete): {filename}")
            return existing

        cache_entry = TemplateCache(
            template_id=template_id,
            blob_path=blob_path,
            extracted_content=extracted_content,
            jurisdiction=jurisdiction,
            category=category,
            subcategory=subcategory,
            user_id=user_id,
            tenant_id=tenant_id,
            original_filename=filename,
            file_extension=ext,
        )
        await cache_entry.insert()
        print(f"Cached: {filename}")
        return cache_entry

    # -------------------------------------------------------------------------
    # Content retrieval — picks storage client based on cached metadata
    # -------------------------------------------------------------------------

    async def get_template_content(
        self,
        template_id: str,
        tenant_id: Optional[str] = None,
    ) -> str:
        try:
            cache_entry = await TemplateCache.find_one({"template_id": template_id})

            # ── Cache HIT ──────────────────────────────────────────────────────
            if cache_entry and cache_entry.extracted_content:
                print(f"Cache HIT (no download needed): {cache_entry.original_filename}")
                return cache_entry.extracted_content

            # ── Stub HIT — blob_path known but not yet extracted ───────────────
            if cache_entry and not cache_entry.extracted_content:
                blob_path = cache_entry.blob_path
                filename = cache_entry.original_filename or os.path.basename(blob_path)
                print(f"Stub HIT — running extraction for: {filename}")

                # Platform template (no user_id) → use jurisdiction-specific blob
                # User template (has user_id)    → use local-region blob
                if cache_entry.user_id is None and cache_entry.jurisdiction:
                    storage = self._get_platform_storage(cache_entry.jurisdiction)
                else:
                    storage = self.azure_storage

            # ── True MISS ─────────────────────────────────────────────────────
            else:
                print(
                    f"Cache MISS — unknown template_id={template_id}. "
                    f"Was the template listing endpoint called first?"
                )
                return ""

            # ── Download + extract ────────────────────────────────────────────
            ext = os.path.splitext(blob_path)[1].lower()

            if ext == ".txt":
                content = await storage.download_content("templates", blob_path)
                file_content = content.encode("utf-8") if content else b""
                await self._extract_and_cache_template(
                    template_id=template_id,
                    blob_path=blob_path,
                    template_url="",
                    file_content=file_content,
                    filename=filename,
                    jurisdiction=cache_entry.jurisdiction,
                    user_id=cache_entry.user_id,
                    tenant_id=tenant_id,
                )
                return content or ""

            elif ext in [".pdf", ".docx", ".doc"]:
                temp_path = await storage.download_file("templates", blob_path)
                try:
                    with open(temp_path, "rb") as f:
                        file_content = f.read()

                    refreshed = await self._extract_and_cache_template(
                        template_id=template_id,
                        blob_path=blob_path,
                        template_url="",
                        file_content=file_content,
                        filename=filename,
                        jurisdiction=cache_entry.jurisdiction,
                        user_id=cache_entry.user_id,
                        tenant_id=tenant_id,
                    )
                    print(f"Extraction complete — {len(refreshed.extracted_content)} chars cached.")
                    return refreshed.extracted_content
                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)

            else:
                raise ValueError(f"Unsupported format: {ext}")

        except Exception as e:
            print(f"Template content error: {e}")
            return ""


template_manager = TemplateManager()