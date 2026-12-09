from fastapi import FastAPI

from loan_system.api.envelope import ok
from loan_system.settings import LoanSettings


def create_app(settings: LoanSettings) -> FastAPI:
    app = FastAPI(title="Kartavya Finance Loan System")
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        return ok({"status": "up"})

    return app
