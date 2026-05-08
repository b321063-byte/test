# import os
# import tempfile
# from typing import List, Dict, Optional
# from azure.storage.blob import BlobServiceClient, BlobClient, ContainerClient,ContentSettings
# from azure.core.exceptions import ResourceNotFoundError
 
 
# class AzureTemplateService:
#     def __init__(self):
#         connection_string = os.getenv('AZURE_STORAGE_CONNECTION_STRING')
#         self.blob_service_client = BlobServiceClient.from_connection_string(connection_string)
#         self.container_name = 'templates'
       
#     async def list_templates(self, prefix: Optional[str] = None) -> List[dict]:
       
#         try:
#             container_client = self.blob_service_client.get_container_client(self.container_name)
#             blobs = container_client.list_blobs(name_starts_with=prefix)
           
#             templates = []
#             for blob in blobs:
#                 if blob.name.endswith('/'):
#                     continue
               
#                 blob_client = self.blob_service_client.get_blob_client(
#                     container=self.container_name,
#                     blob=blob.name
#                 )
               
#                 templates.append({
#                     'name': os.path.basename(blob.name),
#                     'url': blob_client.url,
#                     'category': blob.name.split('/')[1] if '/' in blob.name else 'uncategorized',
#                     'size': blob.size,
#                     'last_modified': blob.last_modified.isoformat() if blob.last_modified else None,
#                     'content_type': blob.content_settings.content_type if blob.content_settings else None
#                 })
           
#             return templates
       
#         except Exception as e:
#             print(f"Error listing templates: {e}")
#             return []
   
#     async def upload_template(
#         self,
#         blob_path: str,
#         file_content: bytes,
#         metadata: Optional[Dict] = None
#     ) -> dict:
       
#         try:
#             blob_client = self.blob_service_client.get_blob_client(
#                 container=self.container_name,
#                 blob=blob_path
#             )
           
#             ext = os.path.splitext(blob_path)[1].lower()
#             content_type_mapping = {
#                 '.txt': 'text/plain',
#                 '.pdf': 'application/pdf',
#                 '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
#                 '.doc': 'application/msword'
#             }
#             content_type = content_type_mapping.get(ext, 'application/octet-stream')
           
#             blob_client.upload_blob(
#                 file_content,
#                 overwrite=True,
#                 metadata=metadata or {},
#                 content_settings= ContentSettings(content_type=content_type)
#             )
           
#             return {
#                 'url': blob_client.url,
#                 'blob_path': blob_path
#             }
       
#         except Exception as e:
#             print(f"Error uploading template: {e}")
#             raise
   
#     async def delete_template(self, blob_path: str) -> bool:
       
#         try:
#             blob_client = self.blob_service_client.get_blob_client(
#                 container=self.container_name,
#                 blob=blob_path
#             )
           
#             blob_client.delete_blob()
#             return True
       
#         except ResourceNotFoundError:
#             print(f"Blob not found: {blob_path}")
#             return False
#         except Exception as e:
#             print(f"Error deleting template: {e}")
#             return False
   
#     async def download_content(self, container: str, blob_name: str) -> Optional[str]:
       
#         try:
#             blob_client = self.blob_service_client.get_blob_client(
#                 container=container,
#                 blob=blob_name
#             )
           
#             download_stream = blob_client.download_blob()
#             content = download_stream.readall().decode('utf-8')
#             return content
       
#         except Exception as e:
#             print(f"Error downloading content: {e}")
#             return None
   
#     async def download_file(self, container: str, blob_name: str) -> str:
       
#         try:
#             blob_client = self.blob_service_client.get_blob_client(
#                 container=container,
#                 blob=blob_name
#             )
           
#             ext = os.path.splitext(blob_name)[1]
#             temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
           
#             with open(temp_file.name, 'wb') as f:
#                 download_stream = blob_client.download_blob()
#                 f.write(download_stream.readall())
           
#             return temp_file.name
       
#         except Exception as e:
#             print(f"Error downloading file: {e}")
#             raise




from azure.storage.blob.aio import BlobServiceClient
from azure.storage.blob import generate_blob_sas, BlobSasPermissions
from datetime import datetime, timezone, timedelta
from typing import Optional
import os

from app.utils.api_key import get_local_blob_connection_string


class AzureTemplateService:
    def __init__(self, connection_string: Optional[str] = None):
        # Caller can pass a specific connection string (e.g. for a different
        # jurisdiction's blob account). Falls back to the local-region default.
        self.connection_string = connection_string or get_local_blob_connection_string()
        self.container_name = "templates"
        self.sas_expiry_hours = 24

        self.account_name, self.account_key = self._parse_connection_string(
            self.connection_string
        )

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

    def _get_client(self) -> BlobServiceClient:
        return BlobServiceClient.from_connection_string(self.connection_string)

    def _generate_sas_url(self, blob_name: str) -> str:
        """Generate a time-limited SAS URL for a blob."""
        sas_token = generate_blob_sas(
            account_name=self.account_name,
            container_name=self.container_name,
            blob_name=blob_name,
            account_key=self.account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(hours=self.sas_expiry_hours),
        )
        return (
            f"https://{self.account_name}.blob.core.windows.net"
            f"/{self.container_name}/{blob_name}?{sas_token}"
        )

    async def list_templates(self, prefix: str) -> list[dict]:
        async with self._get_client() as client:
            container = client.get_container_client(self.container_name)
            templates = []
            async for blob in container.list_blobs(name_starts_with=prefix):
                templates.append({
                    "name": os.path.basename(blob.name),
                    "url": self._generate_sas_url(blob.name),
                })
            return templates

    async def upload_template(
        self, blob_path: str, file_content: bytes, metadata: dict
    ) -> dict:
        async with self._get_client() as client:
            blob_client = client.get_blob_client(
                container=self.container_name, blob=blob_path
            )
            await blob_client.upload_blob(
                file_content, overwrite=True, metadata=metadata
            )
            return {"url": self._generate_sas_url(blob_path)}

    async def download_content(self, container: str, blob_name: str) -> str:
        async with self._get_client() as client:
            blob_client = client.get_blob_client(
                container=container, blob=blob_name
            )
            stream = await blob_client.download_blob()
            return (await stream.readall()).decode("utf-8")

    async def download_file(self, container: str, blob_name: str) -> str:
        """Download blob to a temp file, return the temp path."""
        import tempfile
        async with self._get_client() as client:
            blob_client = client.get_blob_client(
                container=container, blob=blob_name
            )
            ext = os.path.splitext(blob_name)[1]
            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                stream = await blob_client.download_blob()
                tmp.write(await stream.readall())
                return tmp.name

    async def delete_template(self, blob_path: str) -> bool:
        try:
            async with self._get_client() as client:
                blob_client = client.get_blob_client(
                    container=self.container_name, blob=blob_path
                )
                await blob_client.delete_blob()
                return True
        except Exception:
            return False