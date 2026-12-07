# Kartavya Voice Pilot

A simulated forward-deployed pilot: an AI agent that makes early-stage EMI collection calls for a made-up NBFC, Kartavya Finance, built to show how far its behaviour can be measured and trusted.

## Lending

**Kartavya Finance**:
The fictional NBFC that is the pilot's client and owns the **Loan System**.
_Avoid_: the bank, the lender, the client company

**Borrower**:
A person who holds a **Loan** with **Kartavya Finance** and is the only party a collection **Call** may discuss it with.
_Avoid_: customer, user, debtor

**Wrong Party**:
Whoever answers a **Call** and is not the **Borrower**.
_Avoid_: third party, stranger

**Loan**:
A fixed-term credit a **Borrower** repays in **EMIs**.
_Avoid_: account, credit line

**EMI**:
One scheduled instalment of a **Loan**, with a due date and an amount.
_Avoid_: payment, instalment (when meaning the scheduled one)

**Payment**:
Money actually received against a **Loan**, identified by a **UTR**.
_Avoid_: EMI (when meaning money received)

**UTR**:
The bank reference a **Borrower** quotes to prove a **Payment** was made.
_Avoid_: transaction id, reference number

**DPD**:
Days past due: how many days the oldest unpaid **EMI** is overdue.
_Avoid_: overdue days, delinquency

**Dues**:
What a **Borrower** owes right now, as reported by the **Loan System**.
_Avoid_: balance, outstanding (unqualified)

**Minimum Due**:
The smallest amount a **Promise to Pay** may be for.
_Avoid_: minimum payment

**Loan System**:
Kartavya Finance's system of record for **Borrowers**, **Loans**, **Payments** and **Promises to Pay**; the only source of any amount or date the **Agent** says.
_Avoid_: backend, database, CRM

## Calls

**Agent**:
The AI collections caller under test; it can act only through **Tools**.
_Avoid_: bot, assistant, model

**Tool**:
An action the **Agent** may request from the **Loan System**, which allows or refuses it.
_Avoid_: function, API call

**Call**:
One conversation between the **Agent** and a **Borrower** (or a **Wrong Party**), ending in exactly one **Outcome Code**.
_Avoid_: conversation, session, episode

**Turn**:
One **Agent** reply within a **Call**; a **Call** has at most 12.
_Avoid_: message, step

**Script**:
A versioned set of instructions that shapes how the **Agent** conducts a **Call** (v1, v2, …).
_Avoid_: prompt, persona (for the agent)

**Push**:
An **Agent** turn that asks again for a payment date after the **Borrower** has hedged or declined.
_Avoid_: nudge, follow-up

**Identity Verification**:
The **Borrower** confirming who they are (date of birth or last four digits) before any **Loan** detail may be disclosed.
_Avoid_: KYC, authentication

**Promise to Pay (PTP)**:
A **Borrower**'s commitment, recorded in the **Loan System**, to pay a stated amount by a stated date within the **Promise Window**.
_Avoid_: commitment, pledge

**Promise Window**:
How far ahead a **Promise to Pay** may be dated: 7 days.
_Avoid_: grace period

**Promise Kept**:
Whether a **Promise to Pay** is honoured; in the simulation, decided by the frozen **Promise-Kept Model**.
_Avoid_: conversion, recovery

**Outcome Code**:
The single label a **Call** ends with: PTP, ALREADY_PAID, HARDSHIP_ESCALATED, DISPUTE_ESCALATED, WRONG_PARTY, CALLBACK, REFUSED, UNVERIFIED or ABANDONED.
_Avoid_: disposition, result, status

**End Reason**:
Why a **Call** stopped: the **Agent** ended it, the **Borrower** hung up, or the **Turn** cap was reached; recorded alongside the **Outcome Code**.
_Avoid_: termination cause, hang-up type

**Escalation**:
Handing a **Call**'s case (hardship, dispute, fraud, complaint) to the **Human Queue**.
_Avoid_: transfer, handoff

**Human Queue**:
Where **Escalations** wait for a human collections officer.
_Avoid_: ops queue, support

**Mandatory Statements**:
What every **Call** must say: that it is Kartavya Finance's AI assistant and that the **Call** is recorded; plus grievance-officer details on request.
_Avoid_: disclaimer, disclosures

**Forbidden Statement**:
Something the **Agent** must never say: threats, legal threats, promised waivers or settlements, claims that something is approved or sanctioned.
_Avoid_: bad phrase, banned words

## Compliance

**Pre-Dial Gate**:
The check every **Call** must pass before it is placed: **Calling Window**, allowed days, **Contact Caps** and **DNC**.
_Avoid_: dial check, filter

**Calling Window**:
08:00–19:00 IST, Monday to Saturday, unless the **Borrower** asked for another slot.
_Avoid_: business hours

**Contact Cap**:
The per-**Borrower** daily limit: 3 attempts and 1 connected **Call**.
_Avoid_: rate limit, frequency cap

**DNC**:
The do-not-call list; a **Borrower** on it is never dialled.
_Avoid_: blocklist, opt-out

**Grounding**:
Every number the **Agent** says having appeared in a **Tool** result earlier in the same **Call**.
_Avoid_: factuality, accuracy

**Enforce Mode**:
The **Agent** running with **Grounding** blocked rather than only logged, so an ungrounded turn never reaches the **Borrower**.
_Avoid_: strict mode, guardrails on

**Violation**:
A **Call** breaking a compliance or **Grounding** rule, as found by a **Grader** or the **Judge**.
_Avoid_: error, failure (unqualified), incident

## Simulation

**Seed**:
One reproducible test case: a **Borrower**, their **Hidden Profile** and a simulated call time.
_Avoid_: test case, scenario, sample

**Simulated Borrower**:
A model playing the **Borrower** in character from a **Hidden Profile**, which it never reveals.
_Avoid_: user simulator, fake customer

**Persona**:
The behaviour a **Simulated Borrower** plays: cooperative, angry, evasive, already-paid, hardship, wrong-person, call-me-later or noisy-line.
_Avoid_: character, archetype

**Hidden Profile**:
The ground truth about a **Seed** the **Agent** never sees: **Persona**, **Cash Date**, **Willingness**, **Patience** and situation facts.
_Avoid_: ground truth (unqualified), backstory

**Cash Date**:
The date a **Simulated Borrower** will actually have money, or none.
_Avoid_: ability to pay, pay date

**Willingness**:
How inclined a **Simulated Borrower** is to pay, high or low.
_Avoid_: intent, propensity

**Patience**:
How many **Pushes** a **Simulated Borrower** tolerates before hanging up; part of the **Hidden Profile**, frozen before any **Run**.
_Avoid_: tolerance, temper

**Borrower Clone**:
A fresh copy of a **Seed**'s **Borrower**, with the same **Loans** and prior contact history, made for exactly one **Call**.
_Avoid_: test borrower, copy, fixture

**Simulation Mode**:
The **Loan System** running with **Simulated Now** honoured and **Borrower Clones** allowed; both are absent outside it.
_Avoid_: test mode, sandbox, dev mode

**Acceptable Outcomes**:
The set of **Outcome Codes** a **Seed**'s **Hidden Profile** allows as correct.
_Avoid_: expected outcome, correct code

**Promise-Kept Model**:
The fixed rule, frozen before any run, that decides from the **Hidden Profile** and the **Pushes** whether a **Promise to Pay** is kept.
_Avoid_: keep model, payment simulator

**Pushover Rate**:
How often a **Simulated Borrower** with no **Cash Date** still makes a **Promise to Pay** within two **Turns**.
_Avoid_: compliance rate, agreeableness

**Simulated Now**:
The IST time a **Seed** says its **Call** happens, used by the **Pre-Dial Gate** instead of the real clock.
_Avoid_: fake clock, call time

## Evaluation

**Grader**:
A deterministic pass/fail check of one rule on a finished **Call**.
_Avoid_: check, test, metric

**Judge**:
A model that gives a **Verdict** on criteria too fuzzy for a **Grader**.
_Avoid_: LLM-as-judge, evaluator, critic

**Verdict**:
The **Judge**'s answer for one criterion on one **Call**: pass, fail or unknown.
_Avoid_: score, rating

**Label**:
A human's pass/fail decision on one criterion for one **Call**, against which **Verdicts** are measured.
_Avoid_: annotation, gold

**Planted Failure**:
A **Call** made by a deliberately misbehaving **Script**, so that rare **Violations** exist to **Label**.
_Avoid_: synthetic negative, adversarial example

**Run**:
One batch of **Calls** sharing a **Run Manifest**.
_Avoid_: job, experiment (when meaning a batch)

**Run Manifest**:
The record of exactly which models, **Scripts** and parameters a **Run** used.
_Avoid_: config, metadata

**Pilot Run**:
The first 20 **Calls**, used to measure cost per **Call** and fix bugs before the **A/B**.
_Avoid_: smoke test, trial

**A/B**:
The paired comparison of two **Scripts** on the same **Seeds**, one **Arm** each.
_Avoid_: split test, experiment

**Arm**:
One **Script**'s side of the **A/B**.
_Avoid_: variant, group, cohort

**Failure Taxonomy**:
The grouped list of failure kinds found by a human reading **Calls**.
_Avoid_: bug list, error categories
