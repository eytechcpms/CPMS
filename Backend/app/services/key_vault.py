import logging
import time
from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.identity.aio import DefaultAzureCredential
from azure.keyvault.secrets.aio import SecretClient
from app.core.config import settings

logger = logging.getLogger(__name__)


class KeyVaultService:
    """Async Azure Key Vault client using DefaultAzureCredential.

    In Azure, use Managed Identity. Locally, DefaultAzureCredential can use
    Azure CLI credentials after `az login`.
    """

    def __init__(self) -> None:
        if not settings.azure_key_vault_url:
            raise ValueError("AZURE_KEY_VAULT_URL environment variable is missing")
        self.vault_url = settings.azure_key_vault_url
        self.credential = DefaultAzureCredential()
        self.client = SecretClient(vault_url=self.vault_url, credential=self.credential)
        self._cache: dict[str, tuple[float, str]] = {}
        logger.info("KeyVaultService initialized for vault URL %s", self.vault_url)

    async def close(self) -> None:
        await self.client.close()
        await self.credential.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        await self.close()

    async def get_secret_value(self, secret_name: str, use_cache: bool = True) -> str:
        """Return only the secret value for internal service-to-service use."""
        now = time.monotonic()
        cached = self._cache.get(secret_name)
        if use_cache and cached and cached[0] > now:
            return cached[1]
        try:
            secret = await self.client.get_secret(secret_name)
            self._cache[secret_name] = (
                now + settings.akv_cache_ttl_seconds,
                secret.value,
            )
            logger.info("Secret '%s' fetched successfully", secret_name)
            return secret.value
        except ResourceNotFoundError:
            logger.error("Secret '%s' was not found", secret_name)
            raise
        except AzureError:
            logger.exception("Azure error while fetching secret '%s'", secret_name)
            raise

    async def check_connectivity(self) -> dict:
        """Verify authentication and list permission without exposing secrets."""
        try:
            count = 0
            async for _ in self.client.list_properties_of_secrets():
                count += 1
                break
            return {"status": "connected", "vault_url": self.vault_url, "secret_visible": count > 0}
        except AzureError as exc:
            logger.exception("Azure Key Vault connectivity check failed")
            return {"status": "disconnected", "message": str(exc)}
