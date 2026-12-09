"""The Loan System's rules never read the real clock: `now` is always passed in (LLD §5.2)."""

import re
from pathlib import Path

import loan_system.service

REAL_CLOCK = re.compile(r"\b(datetime\.now|datetime\.utcnow|date\.today|time\.time|func\.now)\b")


def test_service_layer_never_reads_the_real_clock():
    service_dir = Path(loan_system.service.__file__).parent
    offenders = [
        f"{path.name}:{lineno}: {line.strip()}"
        for path in service_dir.rglob("*.py")
        for lineno, line in enumerate(path.read_text().splitlines(), start=1)
        if REAL_CLOCK.search(line)
    ]

    assert offenders == []
