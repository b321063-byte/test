import os
import logging
from typing import List, Dict, Any
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from openai import AzureOpenAI

logger = logging.getLogger(__name__)

class AzureVectorSearchTool:
    
    def __init__(
        self, 
        user_id: str,
        tenant_id: str,
        document_ids: List[str]=None
    ):
        
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.document_ids = document_ids or []
        endpoint = os.getenv("AZURE_SEARCH_URL")
        key = os.getenv("AZURE_SEARCH_KEY")
        index_name = os.getenv("AZURE_SEARCH_INDEX_NAME")
        
        self.aoai_client = AzureOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version="2024-12-01-preview"
        )
        self.embedding_model = "text-embedding-3-small"

        self.search_client = SearchClient(
            endpoint=endpoint,
            index_name=index_name,
            credential=AzureKeyCredential(key)
        )
        
        self._build_filter()

    def _build_filter(self):
        filters = [
            f"user_id eq '{self.user_id}'",
            f"tenant_id eq '{self.tenant_id}'"
        ]
        
        if self.document_ids:
            escaped_ids = [doc_id.replace("'", "''") for doc_id in self.document_ids]
            doc_filter = " or ".join([
                f"document_id eq '{doc_id}'" for doc_id in escaped_ids
            ])
            filters.append(f"({doc_filter})")
        
        self.filter = " and ".join(filters)
        
        logger.debug(
            f"Search filter: {self.filter} "
            f"(user: {self.user_id}, tenant: {self.tenant_id})"
        )


    def _get_embedding(self, text_query: str) -> List[float]:
        response = self.aoai_client.embeddings.create(
            input=[text_query.replace("\n", " ")],
            model=self.embedding_model
        )
        return response.data[0].embedding

    def search(self, query: str, top_k: int = 10) -> str:
        try:
            vector_query = VectorizedQuery(
                vector=self._get_embedding(query), 
                k_nearest_neighbors=top_k, 
                fields="content_vector"
            )
            
            logger.debug(f"Searching with filter: {self.filter}")
            
            results = self.search_client.search(
                search_text=query,
                vector_queries=[vector_query],
                filter=self.filter,
                select=["content"], 
                top=top_k
            )
            
            content_parts = [doc['content'] for doc in results]
            
            if not content_parts:
                logger.warning(
                    f"No search results found for query "
                    f"(user: {self.user_id}, tenant: {self.tenant_id}, "
                    f"filter: {self.filter})"
                )
            else:
                logger.info(
                    f"Found {len(content_parts)} results for query "
                    f"(user: {self.user_id}, tenant: {self.tenant_id})"
                )
            
            return "\n\n---\n\n".join(content_parts)
        except Exception as e:
            logger.error(
                f"Search failed for user={self.user_id}, tenant={self.tenant_id}, "
                f"filter={self.filter}: {str(e)}"
            )
            return ""
        

    def search_detailed(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        try:
            vector_query = VectorizedQuery(
                vector=self._get_embedding(query), 
                k_nearest_neighbors=top_k, 
                fields="content_vector"
            )
            
            results = self.search_client.search(
                search_text=query,
                vector_queries=[vector_query],
                filter=self.filter,  
                select=[
                    "id", "document_id", "filename", "content",
                    "chunk_index", "total_chunks"
                ],
                top=top_k
            )
            
            detailed_results = []
            for result in results:
                detailed_results.append({
                    "id": result.get("id"),
                    "document_id": result.get("document_id"),
                    "filename": result.get("filename"),
                    "content": result.get("content"),
                    "score": result.get("@search.score", 0.0),
                    "chunk_index": result.get("chunk_index"),
                    "total_chunks": result.get("total_chunks")
                })
            
            logger.info(
                f"Found {len(detailed_results)} detailed results "
                f"(user: {self.user_id}, tenant: {self.tenant_id})"
            )
            
            return detailed_results
            
        except Exception as e:
            logger.error(f"Detailed Search Error: {e}")
            return []


    def get_document_chunks(self) -> List[str]:
        """
        Retrieves all chunks for the specified document_ids
        and returns them in correct order.
        """
        try:
            if not self.document_ids:
                logger.warning("No document_ids provided for full chunk retrieval.")
                return []

            # Build filter already scoped by user + tenant + document_ids
            results = self.search_client.search(
                search_text="*",  # wildcard to fetch all
                filter=self.filter,
                select=[
                    "document_id",
                    "content",
                    "chunk_index"
                ],
                top=1000  # adjust if needed
            )

            # Group chunks per document
            docs = {}
            for r in results:
                doc_id = r.get("document_id")
                docs.setdefault(doc_id, []).append({
                    "index": r.get("chunk_index", 0),
                    "content": r.get("content", "")
                })

            # Sort and flatten
            ordered_chunks = []
            for doc_id, chunks in docs.items():
                chunks.sort(key=lambda x: x["index"])
                for c in chunks:
                    ordered_chunks.append(
                        f"[DOCUMENT: {doc_id} | CHUNK {c['index']}]\n{c['content']}"
                    )

            logger.info(f"Fetched {len(ordered_chunks)} chunks.")
            return ordered_chunks

        except Exception as e:
            logger.error(f"Full chunk retrieval error: {e}")
            return []