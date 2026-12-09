from pydantic_settings import BaseSettings, SettingsConfigDict


class LoanSettings(BaseSettings):
    """Loan System settings, read from the environment or `.env`.

    Defaults point at the local Docker Postgres (docker-compose.yml) with dev-only passwords.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    loan_database_url: str = (
        "postgresql+psycopg://loan_app:loan_app_dev@127.0.0.1:5435/kartavya_loan"
    )
    loan_owner_database_url: str = (
        "postgresql+psycopg://loan_owner:loan_owner_dev@127.0.0.1:5435/kartavya_loan"
    )
    loan_simulation_mode: bool = False
