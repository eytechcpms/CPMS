from fastapi import APIRouter,Depends,File,Form,UploadFile
from app.services.blob import BlobService
from app.services.access_control import require,Principal
router=APIRouter(prefix='/blobs',tags=['Azure Blob'])
@router.post('/upload')
async def upload(file:UploadFile=File(...),folder:str=Form('general'),_:Principal=Depends(require('blob:upload','DOCUMENTS'))):
    async with BlobService() as service: return await service.upload(file,folder)
