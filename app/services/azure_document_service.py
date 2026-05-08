import os
import tempfile
from typing import List, Dict, Optional
from datetime import datetime, timedelta, timezone
from azure.storage.blob import BlobServiceClient, BlobClient, ContainerClient, generate_blob_sas, BlobSasPermissions ,ContentSettings
from azure.core.exceptions import ResourceNotFoundError
 
 
class AzureDocumentService:
    def __init__(self):
        connection_string = os.getenv('AZURE_STORAGE_CONNECTION_STRING')
        if not connection_string:
            raise ValueError("AZURE_STORAGE_CONNECTION_STRING environment variable is not set")
       
        self.blob_service_client = BlobServiceClient.from_connection_string(connection_string)
        self.connection_string = connection_string
        self.account_name, self.account_key = self._parse_connection_string(connection_string)
    
    def _parse_connection_string(self, conn_str: str) -> tuple[str, str]:
        """Extract AccountName and AccountKey from a connection string."""
        if not conn_str:
            raise ValueError("Azure Storage connection string is not set.")
        
        parts = dict(
            segment.split("=", 1)
            for segment in conn_str.split(";")
            if "=" in segment
        )
        account_name = parts.get("AccountName")
        account_key = parts.get("AccountKey")
        
        if not account_name or not account_key:
            raise ValueError(
                "Could not parse AccountName or AccountKey from connection string."
            )
        return account_name, account_key
   
    async def list_documents(
        self,
        container: str,
        prefix: Optional[str] = None
    ) -> List[dict]:
       
        try:
            container_client = self.blob_service_client.get_container_client(container)
            blobs = container_client.list_blobs(name_starts_with=prefix)
           
            documents = []
            for blob in blobs:
                if blob.name.endswith('/'):
                    continue
               
                blob_client = self.blob_service_client.get_blob_client(
                    container=container,
                    blob=blob.name
                )
               
                documents.append({
                    'name': os.path.basename(blob.name),
                    'url': blob_client.url,
                    'blob_path': blob.name,
                    'size': blob.size,
                    'last_modified': blob.last_modified.isoformat() if blob.last_modified else None,
                    'content_type': blob.content_settings.content_type if blob.content_settings else None,
                    'metadata': blob.metadata or {}
                })
           
            return documents
       
        except Exception as e:
            print(f"Error listing documents: {e}")
            return []
   
    async def upload_document(
        self,
        container: str,
        blob_path: str,
        file_content: bytes,
        content_type: str,
        metadata: Optional[Dict] = None
    ) -> dict:
       
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            blob_client.upload_blob(
                file_content,
                overwrite=True,
                metadata=metadata or {},
                content_settings= ContentSettings(content_type=content_type)
            )
           
            return {
                'url': blob_client.url,
                'blob_path': blob_path
            }
       
        except Exception as e:
            print(f"Error uploading document: {e}")
            raise
   
    async def delete_document(
        self,
        container: str,
        blob_path: str
    ) -> bool:
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            blob_client.delete_blob()
            return True
       
        except ResourceNotFoundError:
            print(f"Blob not found: {blob_path}")
            return False
        except Exception as e:
            print(f"Error deleting document: {e}")
            return False
   
    async def download_content(
        self,
        container: str,
        blob_path: str
    ) -> Optional[str]:
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            download_stream = blob_client.download_blob()
            content = download_stream.readall().decode('utf-8', errors='ignore')
            return content
       
        except Exception as e:
            print(f"Error downloading content: {e}")
            return None
   
    async def download_file(
        self,
        container: str,
        blob_path: str
    ) -> str:
       
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            ext = os.path.splitext(blob_path)[1]
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
           
            with open(temp_file.name, 'wb') as f:
                download_stream = blob_client.download_blob()
                f.write(download_stream.readall())
           
            return temp_file.name
       
        except Exception as e:
            print(f"Error downloading file: {e}")
            raise
   
    async def generate_sas_url(
        self,
        container: str,
        blob_path: str,
        expiry_hours: int = 24
    ) -> Optional[str]:
       
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            if not blob_client.exists():
                return None
           
            sas_token = generate_blob_sas(
                account_name=self.account_name,
                container_name=container,
                blob_name=blob_path,
                account_key=self.account_key,
                permission=BlobSasPermissions(read=True),
                expiry=datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
            )
           
            # Construct full URL 
            sas_url = f"{blob_client.url}?{sas_token}"
            return sas_url
       
        except Exception as e:
            print(f"Error generating SAS URL: {e}")
            return None
   
    async def get_document_metadata(
        self,
        container: str,
        blob_path: str
    ) -> Optional[dict]:
       
        try:
            blob_client = self.blob_service_client.get_blob_client(
                container=container,
                blob=blob_path
            )
           
            properties = blob_client.get_blob_properties()
           
            return {
                'name': os.path.basename(blob_path),
                'blob_path': blob_path,
                'size': properties.size,
                'content_type': properties.content_settings.content_type,
                'last_modified': properties.last_modified.isoformat(),
                'metadata': properties.metadata or {}
            }
       
        except ResourceNotFoundError:
            return None
        except Exception as e:
            print(f"Error getting document metadata: {e}")
            return None