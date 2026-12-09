"""The composition root for the phase 0 demo: the one place that imports both sides.

It runs the Loan System in process and drives it through the same HTTP client the vendor
side always uses, so the one-command demo needs no server, no keys and no setup beyond the
databases. Nothing imports this package (checked by import-linter).
"""
