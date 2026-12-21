import time

from fastapi import APIRouter, Depends, HTTPException
from azure.core.exceptions import AzureError
from app.services.access_control import Principal, require
from app.services.key_vault import KeyVaultService

router = APIRouter(prefix="/key-vault", tags=["Azure Key Vault"])
_conn = {'at': 0.0, 'val': None}


@router.get("/connectivity")
async def connectivity(
    _: Principal = Depends(require("keyvault:read", "ADMIN")),
):
    if _conn['val'] is None or time.monotonic() - _conn['at'] > 300:   # the external check is slow: keep its answer 5 min
        async with KeyVaultService() as service:
            _conn['val'] = await service.check_connectivity()
        _conn['at'] = time.monotonic()
    result = _conn['val']
    if result["status"] != "connected":
        raise HTTPException(status_code=503, detail=result)
    return result


@router.get("/secrets/{secret_name}/exists")
async def secret_exists(
    secret_name: str,
    _: Principal = Depends(require("keyvault:read", "ADMIN")),
):
    """Checks secret access without returning the confidential value."""
    try:
        async with KeyVaultService() as service:
            await service.get_secret_value(secret_name, use_cache=False)
        return {"success": True, "name": secret_name, "exists": True}
    except AzureError:
        raise HTTPException(status_code=502, detail="Unable to access the requested Key Vault secret")
