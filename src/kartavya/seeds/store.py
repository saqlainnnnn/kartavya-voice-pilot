"""Storing a generated seed set: templates in the Loan System, Seeds in the eval database.

Idempotent. A Seed already stored with the same content is left alone, and its template is
re-created if the loan database lost it (as the demo does). A Seed stored with *different*
content (another faker seed or start date) is a conflict, and nothing is written.
"""

from dataclasses import dataclass, field, replace

from kartavya.evaldb.repo import EvalRepo
from kartavya.seeds.generate import PLACEHOLDER_TEMPLATE, GeneratedSeed
from kartavya.tools.client import LoanConnection


class SeedSetConflict(RuntimeError):
    pass


@dataclass
class SetReport:
    created: list[str] = field(default_factory=list)
    existing: list[str] = field(default_factory=list)
    restored: list[str] = field(default_factory=list)  # template re-created

    def summary(self, name: str) -> str:
        total = len(self.created) + len(self.existing) + len(self.restored)
        return (
            f"Set {name}: {total} seeds ({len(self.created)} created, "
            f"{len(self.existing)} already there, {len(self.restored)} templates re-created)."
        )


def store_set(generated: list[GeneratedSeed], loan: LoanConnection, repo: EvalRepo) -> SetReport:
    stored = {g.seed.id: repo.find_seed(g.seed.id) for g in generated}
    conflicts = []
    for g in generated:
        found = stored[g.seed.id]
        if found is None:
            continue
        seed, profile = found
        if (replace(seed, template_borrower_id=PLACEHOLDER_TEMPLATE), profile) != (
            g.seed,
            g.profile,
        ):
            conflicts.append(g.seed.id)
    if conflicts:
        raise SeedSetConflict(
            f"{len(conflicts)} seed(s) already exist with different content "
            f"({', '.join(conflicts[:3])}{', …' if len(conflicts) > 3 else ''}): "
            "was the set made with another --faker-seed or --start?"
        )

    report = SetReport()
    for g in generated:
        runner = loan.runner(g.seed.simulated_now)
        found = stored[g.seed.id]
        if found is None:
            template_id = runner.create_template(g.template)
            repo.add_seed(replace(g.seed, template_borrower_id=template_id), g.profile)
            report.created.append(g.seed.id)
        elif runner.borrower_exists(found[0].template_borrower_id):
            report.existing.append(g.seed.id)
        else:
            repo.set_seed_template(g.seed.id, runner.create_template(g.template))
            report.restored.append(g.seed.id)
    return report
