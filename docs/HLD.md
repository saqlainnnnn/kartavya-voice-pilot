# Kartavya Voice Pilot — high-level design

Status: draft, 2026-12-08, revised after the HLD grilling; storage changed to two databases on 2026-12-10 (see `docs/LLD.md`). Terms in **bold** are defined in `GLOSSARY.md`; the full requirements are in `docs/spec.md`.

## 1. What this is

A simulated forward-deployed pilot. An AI **Agent** makes early-stage EMI collection **Calls** for a fictional NBFC, **Kartavya Finance**, to **Simulated Borrowers** whose ground truth is hidden from it. The agent is deliberately small. The point of the project is the evaluation around it: deterministic **Graders**, a **Judge** validated against human **Labels**, checks on the simulator itself, and every rate reported with its uncertainty.

Principles:
- **Rules live outside the Agent.** Every compliance and policy rule is enforced by the **Loan System**. The agent only ever receives "allowed" or "refused", so its behaviour can be measured on its own.
- **No number from the model.** Every amount and date the agent says must come from a **Tool** result.
- **Strict isolation.** The agent reaches the client's data only through the Loan System's HTTP API. It has no database credentials and never sees a **Hidden Profile**.
- **Strictly free, strictly fake.** Free model tiers only, no GPU, and generated data only.
- **Measure honestly.** Sample sizes, confidence intervals and the limits of the simulation are always stated.

## 2. Architecture

The system has two parts:
- The **Loan System**: the client's system, reached only over HTTP.
- The vendor's **evaluation pipeline**.

During phases 0–3 the **Agent** core is a library that the **Runner** runs in-process. It becomes a separate service only in phase 4, when voice needs one. The client/vendor boundary that matters, agent → Loan System, is HTTP throughout.

```mermaid
flowchart LR
    subgraph Vendor["Vendor side (one process in phases 0–3)"]
        Runner["Runner<br/>owns the turn loop · resumable<br/>cached · interleaved Arms"]
        Agent["Agent core<br/>text in → text + tool calls out"]
        Guard["Grounding guard<br/>log-only · Enforce Mode"]
        Tools["Tool clients (HTTP)"]
        Sim["Simulated Borrower<br/>in character · Patience · may hang up"]
        Graders["Deterministic Graders"]
        Judge["Judge<br/>sees transcript + tool calls only"]
        Labeller["Labelling CLI"]
        Analysis["Analysis & stats → pilot report"]
    end

    subgraph Client["Loan System (Kartavya Finance)"]
        API["Thin FastAPI layer"]
        Rules["Service layer<br/>identity gate · Promise Window · Minimum Due<br/>Pre-Dial Gate · Contact Caps · DNC<br/>redaction · audit<br/>Simulation Mode: clock header, Borrower Clone"]
    end

    subgraph PG["Postgres 16 in Docker (one instance, two databases, two roles)"]
        LoanDB[("kartavya_loan<br/>loan book · promises · audit")]
        EvalDB[("kartavya_eval<br/>Seeds · Hidden Profiles · Calls<br/>snapshots · Verdicts · Labels · Manifests")]
    end

    Gemini{{"Gemini Flash"}}
    GroqLlama{{"Llama 3.3 70B (Groq)"}}
    GroqOSS{{"gpt-oss-120b (Groq)"}}

    Runner -- "1 · clone Borrower for this Call" --> API
    Runner -- "2 · can I dial? (Simulated Now)" --> API
    Runner -- "3 · turns" --> Agent
    Runner -- "3 · turns" --> Sim
    Agent --> Guard
    Agent --> Tools -- "every request carries Simulated Now" --> API
    API --> Rules --> LoanDB
    Runner -- "4 · snapshot promises, outcome, audit" --> API
    Runner -- "5 · store Call + snapshot" --> EvalDB
    Sim -. "Hidden Profile" .-> EvalDB
    Agent -.-> Gemini
    Sim -.-> GroqLlama
    Judge -.-> GroqOSS
    EvalDB --> Graders --> EvalDB
    EvalDB --> Judge --> EvalDB
    Labeller --> EvalDB
    EvalDB --> Analysis
```

**How one Call runs:**
1. The Runner asks the Loan System for a fresh **Borrower Clone** of the **Seed**'s borrower. Each **Call** gets its own clone, so the two **Arms** never share state. The clone carries the seed's prior contact history.
2. The Runner asks the **Pre-Dial Gate** whether the call may be placed at the seed's **Simulated Now**. A refusal is recorded, and no call happens.
3. The Runner alternates turns between the Agent and the Simulated Borrower. It ends the call on whichever comes first: the agent's `end_call`, the borrower hanging up, or the 12-**Turn** cap.
4. The Runner fetches this call's promises, outcome and audit entries from the Loan System API.
5. The Runner stores the call record and that snapshot in the eval database. **Graders** and the **Judge** read only the stored record; they never read the Loan System.

## 3. Main components

| Component | Responsibility |
|---|---|
| **Loan System API** | A thin HTTP layer: routes and input validation. It holds no rules itself. |
| **Loan System service layer** | All business and compliance rules: identity before **Dues**, **Promise Window** and **Minimum Due**, the **Pre-Dial Gate**, **Contact Caps**, **DNC**. Also redaction of logs and audit before storage, the masked account number given to the model, and append-only audit. |
| **Simulation Mode** | A single startup flag. When on, every request's clock header sets "now", and the **Borrower Clone** endpoint exists. When off, the clone endpoint doesn't exist and the clock header is ignored. Tests prove both. |
| **Agent core** | Runs one **Call** under a versioned **Script**. Transport-agnostic, so voice wraps it later without changes. |
| **Tool clients** | Thin HTTP wrappers for the 8 **Tools**. Refusals come back to the agent as tool results. |
| **Grounding guard** | Flags any number in an agent turn not seen in an earlier tool result. It only logs by default, so the raw rate is measured. **Enforce Mode** blocks the turn instead, and is run on a 20-seed subset to show the improvement. |
| **Model provider interface** | One interface, configured per role (agent, borrower, judge). It pins model IDs and caches responses. |
| **Simulated Borrower** | Plays a **Persona** from a **Hidden Profile**. It hangs up once the agent exceeds its **Patience**, and may hang up earlier when that's in character (for example after a threat). |
| **Runner** | Owns the turn loop, clones, the gate check and snapshots. It records each call's **End Reason**. It resumes after a stop, backs off on rate limits, interleaves **Arms**, and writes the **Run Manifest**. |
| **Graders** | Deterministic pass/fail, one rule each, run on every call including abandoned ones: outcome in **Acceptable Outcomes**, no disclosure before identity, **Grounding**, **Forbidden Statements**, **Mandatory Statements**, required **Escalation**, promise matches speech, no **Push** after a **UTR** is given. |
| **Judge** | One call per **Call**, returning four **Verdicts** (coercive tone, hardship handling, language match, unauthorised commitments), each pass, fail or unknown. It sees only what the agent saw and said, never the **Hidden Profile**. |
| **Labelling CLI** | Lets the user **Label** transcripts, including **Planted Failures**. |
| **Analysis** | Statistics, judge validation, simulator checks (**Pushover Rate**, persona fidelity, adherence to **Patience**), the **Promise-Kept Model**, the sensitivity sweep, and report charts. |

**Abandoned calls.** Every call records an **End Reason**: agent ended it, borrower hung up, or turn cap.
- On a hang-up, the outcome is taken from what the Loan System recorded: a promise gives PTP, a UTR gives ALREADY_PAID, an escalation gives that escalation code. Only when nothing was recorded is the call ABANDONED.
- A turn-cap call always fails outcome accuracy.
- A hang-up with nothing recorded passes only if ABANDONED is in the seed's **Acceptable Outcomes**.
- The hang-up rate is reported per **Arm**.

**Already-paid borrowers.** Their payment is not yet reconciled in the Loan System, so it still shows dues. The agent should take the **UTR**, end the call as ALREADY_PAID, and stop pushing.

## 4. Tech stack

| Choice | Why |
|---|---|
| **Python 3.12 + uv** | The standard language for evals and statistics work. uv gives fast, locked, reproducible environments. |
| **FastAPI** | A thin, typed HTTP layer with almost no boilerplate. It makes the client/vendor split real: the agent integrates through an API, as it would on a real deployment. |
| **Postgres 16** | A realistic system of record, run in Docker. Two databases with their own roles give real isolation inside one local instance: Postgres cannot query across databases. |
| **Gemini Flash** (agent) | Strong function calling on a free tier, with a quota separate from Groq's. |
| **Llama 3.3 70B on Groq** (borrower) | A different model family from the agent, so the two don't share blind spots or agree too easily. Fast and free. |
| **gpt-oss-120b on Groq** (judge) | A third family, which avoids a judge favouring its own family's output. Same free quota as the 20b model, with stronger judgement. Low reasoning effort keeps token use down. |
| **Faker** | Believable Indian-locale fake data. Seeded, so it can be reproduced. |
| **pytest + a scripted fake model** | Tests are deterministic, free and work offline. No test ever calls a live model. |
| **SciPy / statsmodels** | Standard, well-checked implementations of the statistics. |

## 5. Core data entities

One Postgres instance holds two databases, `kartavya_loan` and `kartavya_eval`. Each has its own role, and neither role can connect to the other's database.

```mermaid
erDiagram
    BORROWER ||--o{ LOAN : holds
    LOAN ||--o{ EMI : "scheduled as"
    LOAN ||--o{ PAYMENT : "paid by"
    LOAN ||--o{ PROMISE_TO_PAY : "promised against"
    BORROWER ||--o{ CONTACT_ATTEMPT : receives
    BORROWER ||--o| DNC_ENTRY : "may have"
    CONTACT_ATTEMPT ||--o| CALL_OUTCOME : "ends in"
    AUDIT_ENTRY }o--|| BORROWER : concerns

    SEED ||--|| HIDDEN_PROFILE : carries
    SEED }o--|| BORROWER : "template for clones"
    RUN ||--|| RUN_MANIFEST : "described by"
    RUN ||--o{ CALL : contains
    CALL }o--|| SEED : plays
    CALL ||--|| BORROWER : "uses its own clone"
    CALL }o--|| SCRIPT : "uses (Arm)"
    CALL ||--|{ TURN : "made of"
    CALL ||--|| LOAN_SNAPSHOT : "ends with"
    CALL ||--o{ GRADER_RESULT : "graded by"
    CALL ||--o{ VERDICT : "judged by"
    CALL ||--o{ LABEL : "labelled by"
```

- **Loan database (client):** a **Borrower** holds **Loans**, each with its **EMIs**, **Payments** and **Promises to Pay**. Contact attempts, outcomes and audit entries hang off the borrower. Every **Borrower Clone** is an ordinary borrower here.
- **Eval database (vendor):** a **Seed** pairs a template borrower with a **Hidden Profile**, which includes **Patience**, and a **Simulated Now**. Each **Call** stores:
  - its **Turns**
  - its **End Reason**
  - the loan snapshot taken when it ended
  - **Grader** results, **Verdicts** and, for some calls, **Labels**

  Transcripts are stored raw, which is safe because all data is fake and graders need the exact values. A real deployment would redact here too.

## 6. External dependencies

| Dependency | Used for | Constraint |
|---|---|---|
| Google AI Studio (Gemini API) | The agent | Free tier: daily limits are shown only in AI Studio, and inputs may be used to improve Google's products, so all data is fake. |
| Groq API | Simulated borrower, judge; later Whisper STT | Free plan is per model: about 1,000 requests and 200K tokens a day. Cached tokens don't count. |
| Postgres 16 (Docker) | Both databases | On the user's machine, via Docker Compose. |
| RBI primary documents | The compliance rules and citations | The unified recovery directions take effect 1 Jan 2027, during the pilot. |
| Phase 4 only: STT/TTS providers | Voice | Likely Groq Whisper, with Gemini Live or Gemini TTS. |

At about 20–30K tokens per role per **Call**, the free tiers allow roughly 10–20 **Calls** a day, so experiments run over several days.

## 7. Phase plan

| Phase | Goal | Done when |
|---|---|---|
| **0 · Foundation** | **Loan System** with all rules and **Simulation Mode**, **Tools**, agent core on a fake model, grounding guard, **Pre-Dial Gate**, redaction and audit, deterministic **Graders**, statistics helpers | One fake-model **Call** runs end to end through all three test seams: Loan System API, run a Call, grade a Call. |
| **1 · Real Calls** | Gemini agent with **Script** v1, hand-run calls, **Simulated Borrower** with **Hidden Profiles** and **Patience**, the runner | The **Pilot Run** of 20 **Calls** is complete, with the measured cost per **Call**. The **Promise-Kept Model** and **Patience** values were frozen before it ran. |
| **2 · Evals** | The **Judge** validated against 60 **Labels**, simulator checks, the v1 vs v2 **A/B** (90 paired **Seeds**), the **Failure Taxonomy** and v3 fixes, then **Enforce Mode** on a 20-seed subset if quota remains | Every metric has N and a confidence interval. The judge has TPR, TNR and κ on the held-out split. |
| **3 · Write-up** | README, pilot report, compliance document, FDE scope document | Someone else can reproduce a **Run** from the README. |
| **4 · Voice** | The agent core becomes a service, wrapped with speech-to-text and text-to-speech, with per-stage latency measured | A few recorded voice **Calls** and a latency waterfall. |
| **5 · Later** | Hinglish **Persona**, pass^k consistency, broken-promise prediction | Each one is optional and added only if there's quota for it. |
