from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://hc:hc_dev@localhost:5432/hellocounsel"

    clio_client_id: str = ""
    clio_client_secret: str = ""
    clio_redirect_uri: str = "http://127.0.0.1:8000/api/v1/auth/clio/callback"
    clio_base_url: str = "https://app.clio.com"

    filevine_base_url: str = "http://127.0.0.1:8000"

    # Live Filevine gateway credentials (leave blank to use mock)
    filevine_identity_url: str = "https://identity.filevine.com"
    filevine_gateway_url: str = "https://api.filevine.io"

    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_deployment: str = ""
    azure_openai_api_version: str = "2024-12-01-preview"

    default_sync_interval_minutes: int = 15

    app_env: str = "development"
    log_level: str = "INFO"


settings = Settings()
