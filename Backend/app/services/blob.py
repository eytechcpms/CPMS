import re, uuid
from pathlib import Path
from azure.identity.aio import DefaultAzureCredential
from azure.storage.blob.aio import BlobServiceClient
from fastapi import UploadFile, HTTPException
from app.core.config import settings
class BlobService:
    def __init__(self): self.client=None; self.credential=None
    async def __aenter__(self):
        if settings.azure_storage_use_managed_identity:
            if not settings.azure_storage_account_url: raise RuntimeError('AZURE_STORAGE_ACCOUNT_URL is required')
            self.credential=DefaultAzureCredential(); self.client=BlobServiceClient(settings.azure_storage_account_url,credential=self.credential)
        elif settings.azure_storage_connection_string:
            self.client=BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)
        else: raise RuntimeError('Azure Blob configuration is missing')
        return self
    async def __aexit__(self,*args):
        if self.client: await self.client.close()
        if self.credential: await self.credential.close()
    async def upload(self,file:UploadFile,folder:str='general'):
        ext=Path(file.filename or '').suffix.lower().lstrip('.')
        if ext not in settings.allowed_extensions: raise HTTPException(415,f'Extension .{ext} is not allowed')
        content=await file.read(settings.max_upload_size_mb*1024*1024+1)
        if len(content)>settings.max_upload_size_mb*1024*1024: raise HTTPException(413,'File too large')
        safe=re.sub(r'[^A-Za-z0-9._-]','_',Path(file.filename or 'upload').name)
        blob_name=f'{folder.strip("/")}/{uuid.uuid4()}-{safe}'
        container=self.client.get_container_client(settings.azure_storage_container)
        try: await container.create_container()
        except Exception as exc:
            if 'ContainerAlreadyExists' not in str(exc): raise
        blob=container.get_blob_client(blob_name); await blob.upload_blob(content,overwrite=False,content_type=file.content_type)
        return {'container':settings.azure_storage_container,'blob_name':blob_name,'url':blob.url,'size':len(content)}
