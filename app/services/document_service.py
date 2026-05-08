import datetime
import os
from typing import List, Dict, Optional
import uuid
import traceback
import logging

from app.models.document import DocumentMetadata
from app.services.azure_document_service import AzureDocumentService
from app.services.extraction_service import (
    extraction_service,
    ExtractionContext,
)

logger = logging.getLogger(__name__)

class DocumentService:
    def __init__(self):
        self.azure_storage = AzureDocumentService()
        self.DOCS_CONTAINER = os.getenv("AZURE_BLOB_DOCS_CONTAINER", "docs")

    def _generate_document_id(self) -> str:
        return str(uuid.uuid4())

    def _build_blob_path(self, user_id: str, document_id: str) -> str:
        if not user_id or not document_id:
            raise ValueError("user_id and document_id cannot be empty")
        return f"{user_id}/{document_id}"

    def _sanitize_filename(self, filename: str) -> str:
        return filename.replace(" ", "_")

    async def get_user_documents(
        self,
        user_id: str,
        tenant_id: str,
        skip: int = 0,
        limit: int = 100,
        search_query: Optional[str] = None
    ) -> Dict[str, any]:
        try:
            query_filter = {
                "user_id": user_id,
                "tenant_id": tenant_id,
            }
            if search_query:
                query_filter["$text"] = {"$search": search_query}

            total_count = await DocumentMetadata.find(query_filter).count()

            documents = await DocumentMetadata.find(query_filter) \
                .sort(-DocumentMetadata.uploaded_at) \
                .skip(skip) \
                .limit(limit) \
                .to_list()

            return {
                "documents": [
                    {
                        "id": doc.document_id,
                        "name": doc.original_filename,
                        "size": doc.file_size,
                        "created_at": doc.uploaded_at.isoformat(),
                        "document_type": doc.file_extension.replace('.', '').upper(),
                    }
                    for doc in documents
                ],
                "total_count": total_count,
                "skip": skip,
                "limit": limit
            }

        except Exception as e:
            logger.error(f"Error getting user documents: {e}")
            raise

    async def upload_user_document(
        self,
        file_content: bytes,
        filename: str,
        user_id: str,
        tenant_id: str,
        content_type: str,
        metadata: Optional[Dict] = None
    ) -> Dict[str, any]:
        try:
            document_id = self._generate_document_id()
            file_extension = os.path.splitext(filename)[1].lower()
            blob_path = self._build_blob_path(user_id, document_id)

            await self.azure_storage.upload_document(
                container=self.DOCS_CONTAINER,
                blob_path=blob_path,
                file_content=file_content,
                content_type=content_type,
                metadata=metadata or {}
            )

            existing = await DocumentMetadata.find_one(
                DocumentMetadata.document_id == document_id
            )
            if existing:
                logger.warning(f"Document metadata already exists for {document_id}")
                return {
                    "id": document_id,
                    "filename": filename,
                    "text_content": existing.extracted_content,
                    "created_at": existing.uploaded_at.isoformat()
                }

            extraction_result = extraction_service.extract_from_bytes(
                file_content=file_content,
                filename=filename,
                context=ExtractionContext.DOCUMENT_UPLOAD
            )

            text_content = extraction_result.content

            doc_metadata = DocumentMetadata(
                document_id=document_id,
                user_id=user_id,
                tenant_id=tenant_id,
                extracted_content=text_content,
                original_filename=filename,
                file_extension=file_extension,
                content_type=content_type,
                file_size=len(file_content),
                blob_path=blob_path,
            )

            await doc_metadata.insert()

            logger.info(f"Document uploaded and text extracted: {document_id} for user {user_id}")
            
            # Trigger Celery background task to generate embeddings
            try:
                from app.tasks.embedding_tasks import generate_document_embeddings
                generate_document_embeddings.apply_async(
                    kwargs={
                        "document_id": document_id,
                        "user_id": user_id,
                        "tenant_id": tenant_id,
                        "filename": filename,
                        "text_content": text_content,
                    },
                    queue="embeddings"
                )
                logger.info(f"Embedding task queued for document {document_id}")
            except Exception as e:
                logger.warning(f"Failed to queue embedding task for {document_id}: {e}")

            return {
                "id": document_id,
                "filename": filename,
                "text_content": text_content,
                "created_at": doc_metadata.uploaded_at.isoformat()
            }

        except Exception as e:
            logger.error(f"Error uploading document: {e}")
            traceback.print_exc()
            raise

    async def delete_user_document(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str,
    ) -> bool:
        try:
            doc = await DocumentMetadata.find_one(
                DocumentMetadata.document_id == document_id,
                DocumentMetadata.user_id == user_id,
                DocumentMetadata.tenant_id == tenant_id
            )

            if not doc:
                return False

            await self.azure_storage.delete_document(
                container=self.DOCS_CONTAINER,
                blob_path=doc.blob_path
            )

            await doc.delete()

            logger.info(f"Deleted document {document_id}")
            return True

        except Exception as e:
            logger.error(f"Error deleting document {document_id}: {e}")
            raise

    async def get_download_url(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str,
        expiry_hours: int = 24
    ) -> Optional[str]:
        try:
            doc = await DocumentMetadata.find_one(
                DocumentMetadata.document_id == document_id,
                DocumentMetadata.user_id == user_id,
                DocumentMetadata.tenant_id == tenant_id,
                DocumentMetadata.deleted_at == None
            )

            if not doc:
                return None

            sas_url = await self.azure_storage.generate_sas_url(
                container=self.DOCS_CONTAINER,
                blob_path=doc.blob_path,
                expiry_hours=expiry_hours
            )

            return sas_url

        except Exception as e:
            logger.error(f"Error generating download URL for {document_id}: {e}")
            raise

    async def get_document_metadata(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str
    ) -> Optional[Dict[str, any]]:
        try:
            doc = await DocumentMetadata.find_one(
                DocumentMetadata.document_id == document_id,
                DocumentMetadata.user_id == user_id,
                DocumentMetadata.tenant_id == tenant_id,
                DocumentMetadata.deleted_at == None
            )

            if not doc:
                return None

            return {
                "id": doc.document_id,
                "name": doc.original_filename,
                "size": doc.file_size,
                "file_extension": doc.file_extension,
                "content_type": doc.content_type,
                "created_at": doc.uploaded_at.isoformat(),
            }

        except Exception as e:
            logger.error(f"Error getting document metadata {document_id}: {e}")
            raise


# Instance
document_service = DocumentService()