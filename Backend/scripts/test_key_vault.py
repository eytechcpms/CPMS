import asyncio
from app.services.key_vault import KeyVaultService


async def main():
    async with KeyVaultService() as service:
        print(await service.check_connectivity())
        # Do not print a secret value. This only verifies retrieval.
        value = await service.get_secret_value("mssql-password")
        print("Secret retrieved successfully; length:", len(value))


if __name__ == "__main__":
    asyncio.run(main())
