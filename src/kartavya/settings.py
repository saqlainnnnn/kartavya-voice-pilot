from pydantic import SecretStr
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
    # The served Loan System's keys (D16, D49); the same variables `loan-system serve` reads.
    loan_runner_key: SecretStr | None = None
    loan_agent_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None

    def provider_keys(self) -> dict[str, str | None]:
        """The keys as `build_provider` takes them; empty values count as unset."""
        return {
            "gemini_api_key": _reveal(self.gemini_api_key),
            "groq_api_key": _reveal(self.groq_api_key),
        }


def _reveal(secret: SecretStr | None) -> str | None:
    return (secret.get_secret_value() or None) if secret is not None else None
