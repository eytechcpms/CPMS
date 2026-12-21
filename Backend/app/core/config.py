from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # =========================================================
    # Application
    # =========================================================
    app_name: str = "KPI Access Platform"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # =========================================================
    # SQLite (local development alternative to SQL Server)
    # =========================================================
    use_sqlite: bool = False
    sqlite_path: str = "kpi_platform.db"

    # =========================================================
    # Microsoft SQL Server
    # =========================================================
    mssql_host: str = "localhost"
    mssql_port: int | None = None
    mssql_database: str = "kpi_platform"

    # Windows Authentication or SQL Authentication
    mssql_trusted_connection: bool = False
    mssql_user: str | None = None
    mssql_password: str | None = None

    # ODBC settings
    mssql_driver: str = "ODBC Driver 18 for SQL Server"
    mssql_encrypt: str = "yes"
    mssql_trust_server_certificate: str = "no"

    # SQLAlchemy connection pool
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout_seconds: int = 30
    db_pool_recycle_seconds: int = 1800
    db_echo: bool = False

    # =========================================================
    # Application authentication mode
    # =========================================================
    # False: authenticate using employee_master password hash.
    # True: authenticate using Windows Active Directory.
    window_ad: bool = False

    # =========================================================
    # Windows Active Directory
    # =========================================================
    ad_server: str | None = None
    ad_port: int = 636
    ad_use_ssl: bool = True

    # Example: MEA
    ad_domain: str | None = None

    # Example: DC=mea,DC=company,DC=local
    ad_base_dn: str | None = None

    ad_user_search_attribute: str = "sAMAccountName"
    ad_connect_timeout_seconds: int = 10

    # If false, the authenticated AD user must already exist
    # in employee_master.
    ad_auto_provision_users: bool = False

    # Assigned only when automatic provisioning is enabled.
    ad_default_role_code: str | None = "EMPLOYEE"

    # Default employee type for an auto-provisioned AD user.
    ad_default_employee_type: str = "CI"

    # =========================================================
    # JWT authentication
    # =========================================================
    jwt_secret_key: str = "change-this-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 300  # 5 hours; the browser renews it with the refresh token before it ends
    refresh_token_expire_hours: int = 24  # a refresh token not used for this long ends the session
    initial_admin_password: str = "ChangeMe!123"
    # Initial password for employees created via Employee Master when none is supplied.
    employee_default_password: str = "Welcome@123"

    # Action Tracker
    action_attachment_max_mb: int = 20
    action_attachment_max_count: int = 10
    action_attachment_extensions: str = "pdf,docx,xlsx,pptx,png,jpg,jpeg"
    # Local fallback when Azure Blob is not configured/reachable (relative to the Backend folder).
    local_storage_path: str = "storage"
    action_allow_past_target_date: bool = False
    # Run the hourly follow-up reminder loop inside the API process (disable when a separate job runs it).
    action_follow_up_scheduler: bool = True

    # Check-in Management
    checkin_accepting_default: bool = True  # default of the "Accepting Responses" toggle on create
    checkin_allow_resubmit: bool = True  # submitted responses may be changed while the check-in is Accepting
    checkin_notify_on_close: bool = False  # notify assignees when responses are closed
    app_base_url: str = "http://localhost:5173"  # used for deep links in notifications

    # =========================================================
    # Azure Blob Storage
    # =========================================================
    azure_storage_connection_string: str | None = None
    azure_storage_container: str = "uploads"
    azure_storage_account_url: str | None = None
    azure_storage_use_managed_identity: bool = False

    # =========================================================
    # Azure Key Vault
    # =========================================================
    azure_key_vault_url: str | None = None

    akv_db_password_secret_name: str = "mssql-password"

    akv_storage_connection_secret_name: str = (
        "storage-connection-string"
    )

    akv_sendgrid_api_key_secret_name: str = (
        "sendgrid-api-key"
    )

    akv_jwt_secret_name: str = "kpi-jwt-secret-key"

    akv_initial_admin_password_secret_name: str = (
        "kpi-initial-admin-password"
    )

    akv_cache_ttl_seconds: int = 300

    # =========================================================
    # SendGrid
    # =========================================================
    sendgrid_api_key: str | None = None
    sendgrid_from_email: str = "noreply@example.com"
    sendgrid_from_name: str = "KPI Access Platform"

    # =========================================================
    # Upload validation
    # =========================================================
    max_upload_size_mb: int = 25

    allowed_upload_extensions: str = (
        "csv,xlsx,pdf,png,jpg,jpeg"
    )

    # =========================================================
    # CORS
    # =========================================================
    # Comma-separated values can be supplied in .env.
    cors_origins: str = "http://localhost:3000"

    # =========================================================
    # Logging
    # =========================================================
    log_level: str = "INFO"

    # =========================================================
    # Validators
    # =========================================================
    @field_validator(
        "mssql_host",
        "mssql_database",
        "mssql_driver",
        mode="before",
    )
    @classmethod
    def strip_required_strings(
        cls,
        value: object,
    ) -> object:
        if isinstance(value, str):
            return value.strip()

        return value

    @field_validator(
        "mssql_user",
        "mssql_password",
        "azure_key_vault_url",
        "azure_storage_connection_string",
        "azure_storage_account_url",
        "sendgrid_api_key",
        "ad_server",
        "ad_domain",
        "ad_base_dn",
        "ad_default_role_code",
        mode="before",
    )
    @classmethod
    def convert_empty_string_to_none(
        cls,
        value: object,
    ) -> object:
        if isinstance(value, str):
            stripped_value = value.strip()

            if not stripped_value:
                return None

            return stripped_value

        return value

    @field_validator("mssql_port", mode="before")
    @classmethod
    def parse_optional_mssql_port(
        cls,
        value: object,
    ) -> object:
        # Handles:
        # MSSQL_PORT=
        # MSSQL_PORT=None
        # or a missing MSSQL_PORT value.
        if value is None:
            return None

        if isinstance(value, str):
            stripped_value = value.strip()

            if not stripped_value:
                return None

            if stripped_value.lower() in {
                "none",
                "null",
            }:
                return None

        return value

    # =========================================================
    # SQL Server connection strings
    # =========================================================
    @property
    def odbc_connect(self) -> str:
        """
        Build the Microsoft SQL Server ODBC connection string.

        Supported modes:

        Windows Authentication:
            MSSQL_TRUSTED_CONNECTION=true

        SQL Server Authentication:
            MSSQL_TRUSTED_CONNECTION=false
            MSSQL_USER=<username>
            MSSQL_PASSWORD=<password>
        """

        server = self.mssql_host

        # Do not produce SERVER=host,None.
        if self.mssql_port is not None:
            server = f"{server},{self.mssql_port}"

        parts = [
            f"DRIVER={{{self.mssql_driver}}}",
            f"SERVER={server}",
            f"DATABASE={self.mssql_database}",
            f"Encrypt={self.mssql_encrypt}",
            (
                "TrustServerCertificate="
                f"{self.mssql_trust_server_certificate}"
            ),
        ]

        if self.mssql_trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            if not self.mssql_user:
                raise ValueError(
                    "MSSQL_USER is required when "
                    "MSSQL_TRUSTED_CONNECTION=false"
                )

            if not self.mssql_password:
                raise ValueError(
                    "MSSQL_PASSWORD is required when "
                    "MSSQL_TRUSTED_CONNECTION=false"
                )

            parts.extend(
                [
                    f"UID={self.mssql_user}",
                    f"PWD={self.mssql_password}",
                ]
            )

        return ";".join(parts)

    @property
    def database_url(self) -> str:
        """
        Async SQLAlchemy URL used by FastAPI.
        """

        if self.use_sqlite:
            return f"sqlite+aiosqlite:///{self.sqlite_path}"

        encoded_connection = quote_plus(
            self.odbc_connect
        )

        return (
            "mssql+aioodbc:///?odbc_connect="
            f"{encoded_connection}"
        )

    @property
    def sync_database_url(self) -> str:
        """
        Synchronous SQLAlchemy URL used by Alembic.
        """

        if self.use_sqlite:
            return f"sqlite:///{self.sqlite_path}"

        encoded_connection = quote_plus(
            self.odbc_connect
        )

        return (
            "mssql+pyodbc:///?odbc_connect="
            f"{encoded_connection}"
        )

    # =========================================================
    # Authentication properties
    # =========================================================
    @property
    def authentication_mode(self) -> str:
        if self.window_ad:
            return "WINDOWS_AD"

        return "LOCAL"

    @property
    def ad_configured(self) -> bool:
        return all(
            [
                self.ad_server,
                self.ad_domain,
                self.ad_base_dn,
            ]
        )

    def validate_ad_configuration(self) -> None:
        """
        Validate AD configuration only when Windows AD mode
        is enabled.
        """

        if not self.window_ad:
            return

        missing_settings: list[str] = []

        if not self.ad_server:
            missing_settings.append("AD_SERVER")

        if not self.ad_domain:
            missing_settings.append("AD_DOMAIN")

        if not self.ad_base_dn:
            missing_settings.append("AD_BASE_DN")

        if missing_settings:
            raise ValueError(
                "WINDOW_AD=true, but the following settings "
                "are missing: "
                + ", ".join(missing_settings)
            )

        if self.ad_port < 1 or self.ad_port > 65535:
            raise ValueError(
                "AD_PORT must be between 1 and 65535"
            )

        if (
            self.environment.lower() == "production"
            and not self.ad_use_ssl
        ):
            raise ValueError(
                "AD_USE_SSL must be true in production"
            )

    # =========================================================
    # Azure properties
    # =========================================================
    @property
    def key_vault_enabled(self) -> bool:
        return bool(self.azure_key_vault_url)

    @property
    def blob_managed_identity_enabled(self) -> bool:
        return (
            self.azure_storage_use_managed_identity
            and bool(self.azure_storage_account_url)
        )

    # =========================================================
    # File upload and CORS properties
    # =========================================================
    @property
    def allowed_extensions(self) -> set[str]:
        return {
            extension.strip()
            .lower()
            .lstrip(".")
            for extension
            in self.allowed_upload_extensions.split(",")
            if extension.strip()
        }

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    configured_settings = Settings()

    # Fail during application startup when Windows AD is
    # enabled but required AD values are missing.
    configured_settings.validate_ad_configuration()

    return configured_settings


settings = get_settings()