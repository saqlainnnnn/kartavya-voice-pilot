from pydantic_settings import BaseSettings, SettingsConfigDict


class VendorSettings(BaseSettings):
    """Vendor-side settings, read from the environment or `.env`.

    Defaults point at the local Docker Postgres (docker-compose.yml) with dev-only passwords.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    eval_database_url: str = (
        "postgresql+psycopg://eval_app:eval_app_dev@127.0.0.1:5435/kartavya_eval"
    )
    eval_owner_database_url: str = (
        "postgresql+psycopg://eval_owner:eval_owner_dev@127.0.0.1:5435/kartavya_eval"
    )
    loan_system_url: str = "http://127.0.0.1:8000"
