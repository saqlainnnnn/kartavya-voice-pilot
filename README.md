# Kartavya Voice Pilot

A simulated forward-deployed pilot: an AI agent that makes early-stage EMI collection calls for a
made-up NBFC, Kartavya Finance, built to show rigorous evals. All data is fake.

- Design: [docs/HLD.md](docs/HLD.md)
- Spec: [docs/spec.md](docs/spec.md)
- Terms: [GLOSSARY.md](GLOSSARY.md)

## Setup

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker. No API keys for phase 0.

```bash
docker compose up -d --wait   # Postgres 16 on 127.0.0.1:5435, loan + eval databases
uv sync
uv run loan-system migrate
uv run kartavya migrate
uv run pytest                 # tests need the container running
```

## Phase 0 demo

```bash
uv run kartavya call --seed demo --fake
```

One command seeds a cooperative demo Borrower 12 days past due, runs the Loan System in
process, plays a scripted fake-model Call through its API, stores the Call in a dev Run,
grades it, and prints the transcript, tool steps, Outcome Code and grader table.

The scripted model plants one number no tool returned (a "late fee of ₹590"). By default
the grounding guard only logs it, so it is spoken and the `grounding` grader fails the Call.
With `--enforce` the guard rejects that reply, the model says it again without the fee, and
every grader passes:

```bash
uv run kartavya call --seed demo --fake --enforce
uv run kartavya show <call_id>   # any stored Call again
uv run kartavya grade            # (re)grade every stored Call
```

The in-process Loan System's JSON audit log goes to `logs/loan-system.jsonl`.

To run the Loan System on its own, copy `.env.example` to `.env`, set `LOAN_AGENT_KEY` and
`LOAN_RUNNER_KEY` (16+ characters each), then `uv run loan-system serve`.
