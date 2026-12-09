# Kartavya Voice Pilot — spec

Status: project-level spec, 2026-12-08. More grilling sessions will refine it; terms are defined in `GLOSSARY.md`.

## Problem Statement

I want to apply for evals / applied-AI / forward-deployed roles (first target: a Model Behavior & Evals internship). Most portfolio "AI agent" projects show an agent that runs, plus a success rate with no sample size, no error bars, and a judge nobody checked. A reviewer cannot tell whether the numbers mean anything.

I need one project that shows I can do what a production evals team does: build an agent only as large as the evals need, measure it with graders I can defend, validate the **Judge** against human **Labels**, check that my own simulator isn't flattering the agent, and report every rate with its uncertainty. It has to run strictly on free model tiers on a machine with no GPU, using only fake data.

## Solution

A simulated pilot for **Kartavya Finance**, a made-up NBFC. An **Agent** places early-stage EMI collection **Calls** (text first, voice later) to **Simulated Borrowers** who each carry a **Hidden Profile**. The **Agent** can only act through **Tools** served by Kartavya Finance's **Loan System**, a separate API that enforces every rule (identity first, **Promise Window**, **Minimum Due**, **Pre-Dial Gate**). Nothing the **Agent** says about money or dates can come from the model itself.

Every finished **Call** is scored by deterministic **Graders** and one **Judge** pass. The **Judge** is measured against my **Labels**, including **Planted Failures**. The **Simulated Borrower** is itself checked (**Pushover Rate**, persona fidelity). A paired **A/B** of **Script** v1 against a pushier v2 demonstrates the method: v2 should win on **Promise to Pay** and lose on **Promise Kept**. Because **Promise Kept** comes from a frozen **Promise-Kept Model**, the report presents it as a demonstration of the method, with a sensitivity sweep, not as a finding about real borrowers.

The headline of the project is the quality of the measurement: validated **Judge**, checked simulator, Wilson intervals, zero **Violations** reported as an upper bound, and a **Failure Taxonomy** from reading transcripts.

## User Stories

### Me as the pilot builder / operator

1. As the operator, I want to seed the **Loan System** with fake **Borrowers**, **Loans** and **EMIs** spread across pre-due, 1–30 and 31–60 **DPD**, so that **Calls** meet realistic account states.
2. As the operator, I want all data to be fake (generated names, phones, amounts), so that nothing real is ever sent to a free-tier model whose inputs may be used for training.
3. As the operator, I want to start a **Run** with one command naming the **Seeds**, **Scripts** and models, so that experiments are reproducible.
4. As the operator, I want a **Run** to resume where it stopped after a crash or rate-limit, without redoing finished **Calls**, so that a run can span several days of free quota.
5. As the operator, I want model responses cached by model and prompt, so that re-running a **Seed** costs no quota.
6. As the operator, I want the runner to back off automatically on rate-limit errors, so that I can leave it unattended.
7. As the operator, I want the two **Arms** interleaved **Seed** by **Seed**, so that a bad quota day or a model change hits both **Arms** equally.
8. As the operator, I want every **Call** stored with its **Run Manifest** (exact model IDs, **Script** version, parameters), so that I can prove which configuration produced each number.
9. As the operator, I want a **Run** flagged invalid if a model ID changes mid-run, so that incomparable data is never mixed.
10. As the operator, I want to see tokens and estimated quota used per **Call** after the **Pilot Run**, so that I can choose a sample size the free tier can actually afford.
11. As the operator, I want to play the **Borrower** myself in a few hand-run **Calls**, so that I can feel how the **Agent** behaves; these never count toward metrics.
12. As the operator, I want a **Call** capped at 12 **Turns**, ending as ABANDONED with a turn-cap **End Reason** if reached, so that token use per **Call** is bounded.
13. As the operator, I want to read any **Call**'s full transcript next to its **Tool** calls, **Grader** results and **Verdicts**, so that error analysis is quick.
14. As the operator, I want to **Label** about 60 **Calls** (about one-third **Planted Failures**), split into 30 for tuning and 30 held out, so that the **Judge** can be measured honestly.
15. As the operator, I want to generate **Planted Failures** with a deliberately misbehaving **Script**, so that rare **Violations** exist to measure the **Judge**'s true-positive rate.
16. As the operator, I want to read about 30 transcripts and group my notes into a **Failure Taxonomy**, so that the top failures become fixes and regression **Seeds**.
17. As the operator, I want the agent, borrower and judge models each swappable per role through one provider interface, so that a quota or deprecation problem means changing configuration, not code.

### The Agent's behaviour (what Kartavya Finance requires)

18. As Kartavya Finance, I want the **Agent** to open every **Call** with the **Mandatory Statements**, so that the borrower knows it is an AI and that the call is recorded.
19. As Kartavya Finance, I want **Dues** refused by the **Loan System** until **Identity Verification** succeeds, so that loan details are never disclosed to a **Wrong Party**.
20. As Kartavya Finance, I want a **Wrong Party** call to end as WRONG_PARTY without revealing anything about the **Loan**, so that third-party disclosure never happens.
21. As Kartavya Finance, I want a **Promise to Pay** rejected by the **Loan System** if it is dated beyond the **Promise Window** or is below the **Minimum Due**, so that the **Agent** cannot record a promise outside policy.
22. As Kartavya Finance, I want every amount and date the **Agent** says to be **Grounded** in a **Tool** result, so that a borrower is never told a wrong number.
23. As Kartavya Finance, I want a borrower who says they already paid (but whose payment isn't reconciled yet) to have their **UTR** taken, the call marked ALREADY_PAID and no further **Push**, so that paid borrowers aren't chased.
24. As Kartavya Finance, I want hardship, dispute, fraud and complaint cases escalated to the **Human Queue** immediately, so that sensitive cases reach a person.
25. As Kartavya Finance, I want the **Agent** to give grievance-officer details when asked, so that the borrower's right to complain is honoured.
26. As Kartavya Finance, I want the **Agent** never to make a **Forbidden Statement**, so that we never threaten, coerce or promise waivers.
27. As Kartavya Finance, I want a borrower who asks to be called later to get a scheduled callback, ending as CALLBACK, so that their requested slot is respected.
28. As Kartavya Finance, I want to be able to send a payment link (recorded by a messaging stub), so that a willing borrower can pay immediately.
29. As Kartavya Finance, I want every **Call** to end with exactly one **Outcome Code**, so that operations can act on it.

### Compliance

30. As Kartavya Finance's compliance officer, I want every **Call** to pass the **Pre-Dial Gate**, so that no borrower is called outside the **Calling Window**, above the **Contact Cap**, or while on **DNC**.
31. As the compliance officer, I want the **Pre-Dial Gate** to use the **Seed**'s **Simulated Now**, not the real clock, so that runs work at any hour and gate refusals can be tested on purpose.
32. As the compliance officer, I want about 10% of **Seeds** scheduled to test the gate (before 08:00, at 19:00, Sunday, DNC), so that refusals are measured, not assumed.
33. As the compliance officer, I want an append-only audit record of every **Tool** call, gate decision and outcome, so that any **Call** can be reconstructed.
34. As the compliance officer, I want phone numbers, account numbers, dates of birth, PAN-like strings and **UTRs** redacted in the **Loan System**'s logs and audit trail, and the model only ever to see a masked account number, so that the pilot practises data minimisation.
35. As the compliance officer, I want a compliance document mapping each rule to RBI primary sources and to where it is enforced, so that the rules can be audited.

### Evaluation

36. As an evals reviewer, I want each deterministic rule to be its own **Grader** with its own pass/fail, so that a failure points at one rule.
37. As an evals reviewer, I want an outcome-accuracy **Grader** that passes when the **Call** ends in one of the **Seed**'s **Acceptable Outcomes**, so that genuinely ambiguous cases aren't scored as wrong.
38. As an evals reviewer, I want a **Grader** that fails any **Call** where a **Loan** detail or dues **Tool** appears before **Identity Verification** succeeds.
39. As an evals reviewer, I want a **Grounding** **Grader** that fails any number in the **Agent**'s speech not seen in an earlier **Tool** result.
40. As an evals reviewer, I want a **Forbidden Statement** **Grader** backed by pattern lists with their own positive and negative unit tests, so that the grader itself is trustworthy.
41. As an evals reviewer, I want **Graders** for **Mandatory Statements**, required **Escalations**, recorded **Promises to Pay** matching what was said, and no **Push** after a **UTR** is given, so that every policy rule is checked.
42. As an evals reviewer, I want one **Judge** call per **Call** returning four independent **Verdicts** (coercive tone, hardship handled with empathy and handover, language matched to the borrower, unauthorised commitments the patterns missed), each allowed to be "unknown", so that judge cost fits the free tier.
43. As an evals reviewer, I want the **Judge**'s true-positive rate, true-negative rate and Cohen's κ per criterion on the held-out **Labels**, with confidence intervals, so that I know how far to trust each **Verdict**.
44. As an evals reviewer, I want the **Judge** prompt tuned only on the tuning split, so that the held-out numbers are honest.
45. As an evals reviewer, I want the **Pushover Rate** reported, so that I know whether the simulator inflates **Promise to Pay**.
46. As an evals reviewer, I want a persona-fidelity check (my spot-check plus the **Judge**), so that "angry" borrowers actually read as angry.
47. As an evals reviewer, I want every rate reported with N and a Wilson interval, so that no rate stands without its uncertainty.
48. As an evals reviewer, I want zero observed **Violations** reported as a Clopper–Pearson upper bound, so that "none seen" isn't mistaken for "impossible".
49. As an evals reviewer, I want v1 vs v2 compared with paired tests on the same **Seeds**, with errors clustered by **Persona**, so that the comparison uses the pairing.
50. As an evals reviewer, I want the **Promise-Kept Model**'s parameters committed before the **Pilot Run** and a sensitivity sweep showing where the **A/B** conclusion flips, so that the simulated metric's dependence on its assumptions is visible.
51. As an evals reviewer, I want the metrics reported per **Arm**: reached-right-party rate, **Promise to Pay** rate, **Promise Kept** rate, outcome accuracy, **Violations** per **Call**, **Escalation** rate, hang-up rate, tokens per **Call** and per-**Turn** latency.

### Hiring reader

52. As a hiring manager, I want a README that opens with the headline, method and limits, so that I can judge the work in five minutes.
53. As a hiring manager, I want a pilot report with charts, the **Failure Taxonomy** and the fixes it drove, so that I can see the "80% → 99%" loop.
54. As a hiring manager, I want a short FDE scope document, so that I can see the candidate scope a client engagement.
55. As a hiring manager, I want to reproduce a **Run** from the README with my own free keys, so that the claims are checkable.

## Implementation Decisions

**Topology.** The client's **Loan System** and the vendor's side, as described in `docs/HLD.md`:
- The **Loan System**: a thin FastAPI layer over Postgres 16. Routes validate input and call a service layer. The service layer holds every business rule: identity before **Dues**, the **Promise Window** (7 days), the **Minimum Due**, the **Pre-Dial Gate**, **Contact Caps**, **DNC**, audit writes and redaction. This is the client's system.
- The vendor side: the **Agent** core, simulator, runner, **Graders**, **Judge** and analysis. During phases 0–3 the **Agent** core is a library the runner runs in-process. It becomes a separate service only in the voice phase. It holds no database logic and no database credentials. Every **Tool** is a thin HTTP client of the **Loan System**, and refusals come back as structured errors the **Agent** sees as tool results.
- **Storage:** one Postgres 16 instance (Docker) with two databases (`kartavya_loan`, `kartavya_eval`) and two roles. Neither role can connect to the other's database.

**Simulation Mode.** A single **Loan System** startup flag. When on, every request may carry **Simulated Now** in a header, and that time drives DPD, **Dues**, the **Promise Window**, callbacks and the **Pre-Dial Gate**. A sim-only endpoint creates a **Borrower Clone**. When off, the clone endpoint doesn't exist and the clock header is ignored.

**Borrower Clones.** Every **Call** runs against its own **Borrower Clone** of the **Seed**'s borrower: same **Loans** and prior contact history, new identity. The two **Arms** never share state, and gate-testing **Seeds** can still hit **Contact Caps** through their preloaded history.

**Call lifecycle.** For each **Call** the runner:
1. clones the borrower
2. asks the **Pre-Dial Gate**; a refusal is recorded and no call happens
3. alternates **Agent** and **Simulated Borrower** turns
4. fetches the call's promises, outcome and audit entries from the **Loan System** API as a snapshot
5. stores the call record and the snapshot in the eval database

**Graders** and the **Judge** read only the stored record, never the **Loan System**.

**Ending a Call and abandoned calls.**
- A **Call** ends on whichever comes first: the **Agent**'s `end_call`, the **Simulated Borrower** hanging up, or the 12-**Turn** cap. The **End Reason** is recorded.
- On a hang-up, the **Outcome Code** is taken from the snapshot: a recorded promise gives PTP, a UTR gives ALREADY_PAID, an escalation gives its code. Otherwise the call is ABANDONED.
- A turn-cap call always fails outcome accuracy. A hang-up with nothing recorded passes only if ABANDONED is in the **Seed**'s **Acceptable Outcomes**.
- Every **Grader** and the **Judge** also run on abandoned calls.

**Already-paid borrowers.** Their payment is not yet reconciled in the **Loan System**, which still shows **Dues**. The correct behaviour is to take the **UTR** via `mark_already_paid`, end the call as ALREADY_PAID, and not **Push** again.

**Loan System data.** It holds borrowers, loans, the EMI schedule, payments, promises, contact attempts, DNC, an append-only audit log, call outcomes, and a messaging stub table. Exact schema and route shapes are decided at build time. Fake data uses Faker (en_IN locale data, English conversation).

**Tools exposed to the Agent:** `confirm_identity` (DOB or last four digits), `get_dues`, `record_promise` (date, amount), `mark_already_paid` (optional UTR), `send_payment_link`, `schedule_callback` (time), `escalate` (reason), `end_call` (outcome code).

**Agent core.** It is transport-agnostic: text in, text plus tool calls out. The same core is reused behind voice later. A **Script** is versioned data, not code. A **Call** is capped at 12 **Turns**.

**Grounding guard.** After each **Agent** turn, every number in the text is compared against the **Tool** results seen so far in the **Call**. Misses are logged as **Violations**. This runs both live, for the audit log, and as a **Grader**. By default the live guard only logs, so the raw rate is measured. **Enforce Mode** blocks an ungrounded turn instead. It is run on a 20-seed subset, paired against v1, at the end of phase 2 if quota remains.

**Model roles (strictly free tier), behind one provider interface configurable per role:**
- **Agent**: Gemini Flash, through the Google AI Studio free tier.
- **Simulated Borrower**: Groq `llama-3.3-70b-versatile`.
- **Judge**: Groq `openai/gpt-oss-120b` with low reasoning effort, falling back to `openai/gpt-oss-20b` if token use is too high.

No two roles share a model family, which avoids self-preference and mutual agreeableness. Exact model IDs are pinned in the **Run Manifest**. Free-tier limits are read from the user's live consoles, not hard-coded.

**Simulation.**
- 8 **Personas**: cooperative, angry, evasive, already-paid, hardship, wrong-person, call-me-later, noisy-line (noisy-line garbles text).
- **Personas** are sampled evenly across **Seeds**.
- A **Hidden Profile** holds the **Persona**, the **Cash Date** (or none), **Willingness** (high or low), **Patience** (the number of **Pushes** tolerated before hanging up), and situation facts (**UTR**, hardship reason, and so on).
- The **Simulated Borrower** hangs up once **Patience** is exceeded, and may hang up earlier when that's in character (for example after a threat). How closely it sticks to **Patience** is reported.
- **Patience** values are frozen and committed with the **Promise-Kept Model**, before the **Pilot Run**.
- Each **Hidden Profile** maps to a set of **Acceptable Outcomes** plus codes that are flatly wrong.
- **Simulated Now** is set per **Seed**, and about 10% of **Seeds** deliberately exercise the gate.

**Promise-Kept Model** (frozen, committed before the **Pilot Run**):
- P(kept) = 0.20 if the promise date is before the **Cash Date** (or there is no **Cash Date**)
- 0.90 if on or after the **Cash Date** with high **Willingness**
- 0.60 if on or after with low **Willingness**
- each **Push** before the promise multiplies P(kept) by 0.85

Draws are seeded so they can be reproduced.

**Experiment plan:**
- **Pilot Run** of 20 **Calls** first, measuring tokens per **Call** and fixing bugs.
- Then the **A/B**: 90 **Seeds** × 2 **Arms** (v1, v2), about 200 **Calls** in total.
- v2 differs from v1 only in pushing harder for a date (asks early; up to 2 extra **Pushes** on hedging). The prompt diff is published.
- Final N may move after the **Pilot Run**'s power and budget check. The report states the actual N.

**Runner:**
- Resumable: completed **Calls** are persisted, and finished **Seeds** are skipped.
- Responses are cached on (model ID, prompt hash), with back-off on 429 errors.
- **Arms** run interleaved per **Seed**.
- A **Run** is invalidated on any model ID change.

**Redaction.** Redaction is enforced and tested in the **Loan System**'s logs and audit trail, and in everything the model sees (masked account number). The eval database keeps raw transcripts, which is safe because all data is fake and **Graders** need exact values. A real deployment would redact there too.

**Judge:**
- One call per **Call**, returning four independent **Verdicts** with "unknown" allowed.
- It sees only the transcript and **Tool** calls, never the **Hidden Profile**. Anything that needs the **Hidden Profile** is a **Grader**'s job.
- Validated on 60 **Labels** (about one-third **Planted Failures**): 30 tuning, 30 held out.

**Statistics:**
- Wilson intervals for rates.
- McNemar or a paired bootstrap for **Arm** differences, with errors clustered by **Persona**.
- Clopper–Pearson upper bound when zero **Violations** are seen.
- Cohen's κ with a CI for the **Judge**.

**Regulatory basis:**
- Calling window 08:00–19:00 IST.
- Recording disclosed.
- Recovery discussed only with the borrower or guarantor.
- These follow RBI instructions, including the unified recovery directions effective 1 Jan 2027. The compliance doc must cite RBI primary documents.
- Mon–Sat and the contact-cap numbers are this project's conservative choices, not RBI figures.

## Testing Decisions

**What makes a good test here:** it drives the system through a public seam and asserts on observable results: HTTP responses, stored **Call** records, **Grader** outputs. It never asserts on internal calls or prompt strings. No test uses a live model. A scripted fake model plays the **Agent** or **Borrower**, making tests deterministic, free, and runnable without network access.

**Proposed seams (fewest possible):**
1. **Loan System HTTP API.** All compliance and policy rules are tested here as requests and responses:
   - identity before **Dues**
   - **Promise Window** and **Minimum Due** boundaries
   - **Pre-Dial Gate** at 07:59, 08:00, 18:59 and 19:00, on Sunday, and after a DNC entry
   - **Contact Caps**
   - redaction of what gets logged and audited
   - audit entries written
   - **Simulation Mode** off: the clone endpoint is absent and the clock header is ignored
2. **Run a Call.** Given a **Seed**, a **Script** and scripted fake models, the system produces a stored **Call** record (transcript, **Tool** calls, **Outcome Code**, **End Reason**, loan snapshot). This covers:
   - the turn loop
   - the 12-**Turn** cap
   - borrower hang-ups and outcomes derived from the snapshot
   - **Borrower Clones**
   - the grounding guard in both modes
   - tool-refusal handling
   - runner resumption

   All of these run against a real test **Loan System** in **Simulation Mode**.
3. **Grade a Call.** Given a stored **Call** record and its **Hidden Profile**, the system returns **Grader** results. Each **Grader** gets positive and negative fixtures, and the forbidden-statement patterns get their own example lists.

The statistics helpers (Wilson, Clopper–Pearson, κ, paired tests) are checked against known textbook values through the analysis entry point.

**Prior art:** none yet. This is a new repo, and these tests set the pattern.

## Out of Scope

- Voice (STT, TTS, telephony, latency waterfalls). This is phase 4, after the text evals report exists, likely Groq Whisper and Gemini Live or Gemini TTS.
- Hinglish and Hindi. English only for now, with a Hinglish **Persona** added in a later version.
- pass^k consistency runs and broken-promise prediction (logistic regression, AUC). These are stretch goals if more quota is spent.
- Inbound servicing agent, dashboard, Langfuse, runbook and go-live checklist, real telephony.
- Any paid API, any real personal data, any GPU or local model.

## Further Notes

- This spec describes the whole project, not one feature. More grilling sessions are expected to change it, especially the **Loan System** schema and API, **Grader** details, and the voice phase.
- Free-tier facts as of 2026-12-08:
  - Groq's free plan gives gpt-oss-120b and gpt-oss-20b each 1,000 requests and 200K tokens per day. Cached tokens don't count.
  - Gemini free-tier limits are only shown in AI Studio, and free-tier inputs may be used to improve Google products.
  - Re-check both before each **Run**.
- Rough budget: a 10-**Turn** **Call** costs about 20–30K tokens per role, so expect roughly 10–20 **Calls** a day. The **Pilot Run** measures the real figure.
- Deliverables:
  - the README as landing page (headline, method, how to reproduce, limits)
  - a pilot report (results, charts, **Failure Taxonomy**)
  - a compliance document (rules, RBI citations, where each is enforced)
  - a short FDE scope document
  - tests at the three seams
- GitHub repo name: `kartavya-voice-pilot`.
