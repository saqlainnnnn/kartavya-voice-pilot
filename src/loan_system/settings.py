from typing import Annotated

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ApiKey = Annotated[SecretStr, Field(min_length=16)]


class LoanDatabaseSettings(BaseSettings):
    """Where the loan database is, read from the environment or `.env`.

    Defaults point at the local Docker Postgres (docker-compose.yml) with dev-only passwords.
    Enough to migrate; serving needs `LoanSettings`.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    loan_database_url: str = (
        "postgresql+psycopg://loan_app:loan_app_dev@127.0.0.1:5435/kartavya_loan"
    )
    loan_owner_database_url: str = (
        "postgresql+psycopg://loan_owner:loan_owner_dev@127.0.0.1:5435/kartavya_loan"
    )


class LoanSettings(LoanDatabaseSettings):
    """Everything the Loan System needs to serve. The two API keys have no default: the Loan
    System refuses to start without them."""

    loan_simulation_mode: bool = False
    loan_agent_key: ApiKey
    loan_runner_key: ApiKey
