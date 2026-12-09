# Kartavya Voice Pilot

A simulated forward-deployed pilot: an AI agent that makes early-stage EMI collection calls for a
made-up NBFC, Kartavya Finance, built to show rigorous evals. All data is fake.

- Design: [docs/HLD.md](docs/HLD.md)
- Spec: [docs/spec.md](docs/spec.md)
- Terms: [GLOSSARY.md](GLOSSARY.md)

## Setup

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
docker compose up -d --wait   # Postgres 16 on 127.0.0.1:5435, loan + eval databases
uv sync
cp .env.example .env          # add your keys
uv run pytest                 # tests need the container running
```
