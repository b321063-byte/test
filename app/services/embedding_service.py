import os
import json
import asyncio
import logging
from uuid import uuid4
from typing import List, Dict, Any, Optional
 
from dotenv import load_dotenv
from fastapi import HTTPException
 
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SearchField,
    SearchFieldDataType,
    SimpleField,
    SearchableField,
    VectorSearch,
    HnswAlgorithmConfiguration,
    VectorSearchProfile,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch
)
from openai import AzureOpenAI
 
load_dotenv()
logger = logging.getLogger(__name__)
 
 
class EmbeddingService:
 
    def __init__(self):
        try:
            self.search_endpoint = os.getenv("AZURE_SEARCH_URL")
            self.search_api_key = os.getenv("AZURE_SEARCH_KEY")
            self.search_index_name = os.getenv("AZURE_SEARCH_INDEX_NAME")
            self.embedding_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
            self.embedding_key = os.getenv("AZURE_OPENAI_API_KEY")
            self.embedding_model = "text-embedding-3-small"
 
            self.max_chunk_chars = 4500
            self.batch_size = 100
            if not all([
                self.search_endpoint,
                self.search_api_key,
                self.search_index_name,
                self.embedding_endpoint,
                self.embedding_key
            ]):
                raise RuntimeError("Missing Azure environment credentials")
 
            self.search_client = SearchClient(
                endpoint=self.search_endpoint,
                index_name=self.search_index_name,
                credential=AzureKeyCredential(self.search_api_key)
            )

            self.index_client = SearchIndexClient(
                endpoint=self.search_endpoint,
                credential=AzureKeyCredential(self.search_api_key)
            )
 
            self.aoai_client = AzureOpenAI(
                azure_endpoint=self.embedding_endpoint,
                api_key=self.embedding_key,
                api_version="2024-12-01-preview"
            )
            logger.info(f"EmbeddingService initialized: {self.search_index_name}")
            
            self._ensure_index_exists()
 
        except Exception as e:
            logger.exception("Failed to initialize EmbeddingService")
            raise HTTPException(
                status_code=500,
                detail=f"EmbeddingService initialization failed: {str(e)}"
            )
 
    def _ensure_index_exists(self):
        
        try:
            try:
                existing_index = self.index_client.get_index(self.search_index_name)
                logger.info(f"Index '{self.search_index_name}' already exists, skipping creation to preserve embeddings.")
                return
            except Exception as e:
                if "not found" not in str(e).lower():
                    logger.warning(f"Could not retrieve index: {str(e)}")
                logger.info(f"Index '{self.search_index_name}' does not exist, creating...")
            
            vector_search = VectorSearch(
                algorithms=[
                    HnswAlgorithmConfiguration(name="hnsw")
                ],
                profiles=[
                    VectorSearchProfile(
                        name="myHnswProfile",
                        algorithm_configuration_name="hnsw",
                        vectorizer=None
                    )
                ]
            )
            
            semantic_search = SemanticSearch(
                configurations=[
                    SemanticConfiguration(
                        name="my-semantic-config",
                        prioritized_fields=SemanticPrioritizedFields(
                            content_fields=[SemanticField(field_name="content")]
                        )
                    )
                ]
            )
            
            fields = [
                SimpleField(name="id", type=SearchFieldDataType.String, key=True),
                SearchableField(name="user_id", type=SearchFieldDataType.String, filterable=True),
                SearchableField(name="tenant_id", type=SearchFieldDataType.String, filterable=True),
                SearchableField(name="document_id", type=SearchFieldDataType.String, filterable=True),
                SearchableField(name="filename", type=SearchFieldDataType.String),
                SearchableField(name="content", type=SearchFieldDataType.String),
                SearchField(
                    name="content_vector",
                    type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    searchable=True,
                    vector_search_dimensions=1536,
                    vector_search_profile_name="myHnswProfile"
                ),
                SimpleField(name="chunk_index", type=SearchFieldDataType.Int32, filterable=True),
                SimpleField(name="total_chunks", type=SearchFieldDataType.Int32, filterable=True)
            ]
            
            index = SearchIndex(
                name=self.search_index_name,
                fields=fields,
                vector_search=vector_search,
                semantic_search=semantic_search
            )
            
            self.index_client.create_index(index)
            logger.info(f"Successfully created index '{self.search_index_name}' with correct schema")
            
        except Exception as e:
            logger.error(f"Failed to create/ensure index: {str(e)}")
 
    def _ensure_clients_connection(self):
        if not self.aoai_client:
            raise HTTPException(
                status_code=500,
                detail="Azure OpenAI client is not initialized"
            )
        if not self.search_client:
            raise HTTPException(
                status_code=500,
                detail="Azure Search client is not initialized"
            )
 
    def _split_long_segment(self, text: str, max_chunk_chars: int) -> List[str]:
        if len(text) <= max_chunk_chars:
            return [text]
 
        tokens = text.split(" ")
        chunks: List[str] = []
        current_tokens: List[str] = []
        current_len = 0
 
        for token in tokens:
            if not token:
                continue
 
            token_len = len(token)
            if current_len + token_len + (1 if current_tokens else 0) <= max_chunk_chars:
                current_tokens.append(token)
                current_len += token_len + (1 if current_tokens else 0)
                continue
 
            if current_tokens:
                chunks.append(" ".join(current_tokens).strip())
                current_tokens = []
                current_len = 0
 
            if token_len > max_chunk_chars:
                start = 0
                while start < token_len:
                    chunks.append(token[start:start + max_chunk_chars])
                    start += max_chunk_chars
                continue
 
            current_tokens.append(token)
            current_len = token_len
 
        if current_tokens:
            chunks.append(" ".join(current_tokens).strip())
 
        return [chunk for chunk in chunks if chunk.strip()]
 
    def _split_text_logically(
        self,
        text: str,
        max_chunk_chars: int = 4500
    ) -> List[str]:
        if not text or not text.strip():
            return []
 
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        chunks: List[str] = []
 
        for para in paragraphs:
            if len(para) <= max_chunk_chars:
                chunks.append(para)
            else:
                chunks.extend(self._split_long_segment(para, max_chunk_chars))
 
        return [chunk for chunk in chunks if chunk.strip()]
 
    def _get_embedding(self, text: str) -> List[float]:
        try:
            response = self.aoai_client.embeddings.create(
                model=self.embedding_model,
                input=[text.replace("\n", " ")]
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Embedding generation failed: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail="Failed to generate embeddings"
            )
 
    async def find_embeddings_by_document_id(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str
    ) -> List[Dict]:
        self._ensure_clients_connection()
        try:
            filter_expr = (
                f"user_id eq '{user_id}' and "
                f"tenant_id eq '{tenant_id}' and "
                f"document_id eq '{document_id}'"
            )
            results = self.search_client.search(
                search_text="*",
                filter=filter_expr
            )
            docs = list(results)
            logger.debug(
                f"Found {len(docs)} embeddings for document {document_id} "
                f"(user: {user_id}, tenant: {tenant_id})"
            )
            
            return docs
        except Exception as e:
            logger.error(f"Search failed for document_id={document_id}: {e}")
            raise HTTPException(
                status_code=500,
                detail="Failed to retrieve embeddings"
            )
        
    
    
    async def check_existing(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str
    ) -> bool:
        try:
            docs = await self.find_embeddings_by_document_id(
                user_id, tenant_id, document_id
            )
            return len(docs) > 0
        except Exception:
            return False

 
    async def delete_document_embeddings(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str
    ) -> Dict[str, Any]:
        self._ensure_clients_connection()
 
        try:
            docs = await self.find_embeddings_by_document_id(
                user_id, tenant_id, document_id
            )

            print(f"Found {len(docs)} embeddings to delete for document {document_id}")
            if not docs:
                logger.info(
                    f"No embeddings found for document {document_id} "
                    f"(user: {user_id}, tenant: {tenant_id})"
                )
                return {
                    "status": "success",
                    "message": "No embeddings to delete",
                    "deleted_count": 0
                }

            self.search_client.delete_documents(documents=docs)

            print(f"Deleted {len(docs)} embeddings for document {document_id}")
            logger.info(
                f"Deleted {len(docs)} embeddings for document {document_id} "
                f"(user: {user_id}, tenant: {tenant_id})"
            )

            return {
                "status": "success",
                "message": f"Successfully deleted {len(docs)} embeddings",
                "deleted_count": len(docs)
            }
            
        except Exception as e:
            logger.error(f"Failed to delete embeddings: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to delete embeddings: {str(e)}"
            )
 
    def _sync_upload_batch(self, batch: List[Dict[str, Any]]) -> int:
        try:
            self.search_client.upload_documents(batch)
            logger.info(f"Uploaded batch of {len(batch)} records")
            return len(batch)
        except Exception as e:
            logger.error(f"Batch upload failed: {e}")
            raise
 
    async def upload_batches(
        self,
        records: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        if not records:
            return {
                "status": "success",
                "message": "No records to upload",
                "total_uploaded": 0
            }

        batches = [
            records[i:i + self.batch_size]
            for i in range(0, len(records), self.batch_size)
        ]

        tasks = [
            asyncio.to_thread(self._sync_upload_batch, batch)
            for batch in batches
        ]

        try:
            results = await asyncio.gather(*tasks)
            total = sum(results)
            
            logger.info(
                f"Uploaded {total} embeddings in {len(batches)} batches"
            )
            
            return {
                "status": "success",
                "message": f"{total} embeddings uploaded in {len(batches)} batches",
                "total_uploaded": total,
                "batches": len(batches)
            }
            
        except Exception as e:
            logger.exception("Parallel upload failed")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to upload embeddings: {str(e)}"
            )

    
    async def generate_and_store_embeddings(
        self,
        user_id: str,
        tenant_id: str,
        document_id: str,
        filename: str,
        text_content: str
    ) -> Dict[str, Any]:
        try:
            existing = await self.check_existing(user_id, tenant_id, document_id)
            if existing:
                logger.info(
                    f"Embeddings already exist for document {document_id} "
                    f"(user: {user_id}, tenant: {tenant_id})"
                )
                return {
                    "status": "success",
                    "message": "Embeddings already exist",
                    "action": "skipped",
                    "chunks_processed": 0,
                    "embeddings_generated": 0
                }

# Split text into logical chunks using paragraph boundaries
            chunks = self._split_text_logically(text_content)
            
            if not chunks:
                logger.warning(
                    f"No chunks generated for document {document_id}"
                )
                return {
                    "status": "failure",
                    "message": "No text content to embed",
                    "chunks_processed": 0,
                    "embeddings_generated": 0
                }

            logger.info(
                f"Generated {len(chunks)} chunks for document {document_id}"
            )

            records: List[Dict[str, Any]] = []

            for idx, chunk in enumerate(chunks):
                if not chunk.strip():
                    continue

                try:
                    embedding = self._get_embedding(chunk)
                    record_id = str(uuid4())

                    record = {
                        "id": record_id,
                        "user_id": user_id,
                        "tenant_id": tenant_id,
                        "document_id": document_id,
                        "filename": filename,
                        "content": chunk,
                        "content_vector": embedding,
                        "chunk_index": idx,
                        "total_chunks": len(chunks)
                    }
                    
                    records.append(record)
                    
                except Exception as e:
                    logger.error(
                        f"Failed to generate embedding for chunk {idx}: {e}"
                    )
                    continue

            if not records:
                raise Exception("Failed to generate any embeddings")

            logger.info(
                f"Generated {len(records)} embedding records for document {document_id}"
            )

            # Upload embeddings
            result = await self.upload_batches(records)
            
            return {
                **result,
                "chunks_processed": len(chunks),
                "embeddings_generated": len(records)
            }

        except Exception as e:
            logger.exception(
                f"Failed to generate embeddings for document {document_id}"
            )
            raise HTTPException(
                status_code=500,
                detail=f"Failed to process embeddings: {str(e)}"
            )

    async def process_and_embed_documents(
        self,
        parsed_doc: List[Dict[str, Any]],
        document_id: str,
        jurisdiction: str
    ) -> Dict[str, str]:
 
        self._ensure_clients_connection()
 
        records: List[Dict[str, Any]] = []
 
        try:
            for page in parsed_doc:
                page_number = page.get("page_number")
                text = page.get("text", "")
 
                if not text.strip():
                    continue
 
                chunks = self._split_text_logically(text)
 
                for chunk in chunks:
                    if not chunk.strip():
                        continue
 
                    embedding = self._get_embedding(chunk)
                    record_id = str(uuid4())
 
                    records.append({
                        "id": record_id,
                        "content": chunk,
                        "content_vector": embedding,
                        "jurisdiction": jurisdiction,
                        "document_id": document_id,
                        "page_number": page_number
                    })
 
        except Exception as e:
            logger.exception("Document processing failed")
            raise HTTPException(
                status_code=500,
                detail=f"Failed during document processing: {str(e)}"
            )
 
        return await self.upload_batches(records)

    async def search_user_documents(
        self,
        user_id: str,
        tenant_id: str,
        query_text: str,
        document_ids: Optional[List[str]] = None,
        top_k: int = 10
    ) -> List[Dict[str, Any]]:
       
        self._ensure_clients_connection()

        try:
            # Generate query embedding
            query_embedding = self._get_embedding(query_text)

            filters = [
                f"user_id eq '{user_id}'",
                f"tenant_id eq '{tenant_id}'"
            ]
            
            if document_ids:
                escaped_ids = [doc_id.replace("'", "''") for doc_id in document_ids]
                doc_filter = " or ".join([
                    f"document_id eq '{doc_id}'" for doc_id in escaped_ids
                ])
                filters.append(f"({doc_filter})")

            filter_expr = " and ".join(filters)

            logger.debug(f"Search filter: {filter_expr}")

            # Create vector query
            vector_query = VectorizedQuery(
                vector=query_embedding,
                k_nearest_neighbors=top_k,
                fields="content_vector"
            )

            # Execute hybrid search
            results = self.search_client.search(
                search_text=query_text,
                vector_queries=[vector_query],
                filter=filter_expr,
                top=top_k,
                select=[
                    "id", "user_id", "tenant_id", "document_id", "filename",
                    "content", "chunk_index", "total_chunks"
                ]
            )

            # Process results
            search_results = []
            for result in results:
                search_results.append({
                    "id": result.get("id"),
                    "document_id": result.get("document_id"),
                    "filename": result.get("filename"),
                    "content": result.get("content"),
                    "score": result.get("@search.score", 0.0),
                    "chunk_index": result.get("chunk_index"),
                    "total_chunks": result.get("total_chunks")
                })

            logger.info(
                f"Found {len(search_results)} results for query "
                f"(user: {user_id}, tenant: {tenant_id})"
            )
            
            return search_results

        except Exception as e:
            logger.exception(f"Search failed")
            raise HTTPException(
                status_code=500,
                detail=f"Search operation failed: {str(e)}"
            )

embedding_service = EmbeddingService()