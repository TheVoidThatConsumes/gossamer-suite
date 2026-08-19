"""gate_passed() semantics — the fail-closed contract every CI consumer
relies on. These are the regression tests for the non_scored change
(DECISIONS.md): a repo that was never meaningfully evaluated must not
report a passing gate, regardless of severity threshold."""

import pytest

from gossamer.aggregate import SEVERITIES, gate_passed


def _report(severity_counts=None, non_scored_count=0):
    counts = {s: 0 for s in SEVERITIES}
    counts.update(severity_counts or {})
    counts["total"] = sum(counts[s] for s in SEVERITIES)
    return {"summary": {"non_scored_count": non_scored_count, **counts}}


def test_clean_report_passes_at_every_threshold():
    report = _report()
    for threshold in SEVERITIES:
        assert gate_passed(report, threshold) is True


def test_finding_at_threshold_fails():
    report = _report({"HIGH": 1})
    assert gate_passed(report, "HIGH") is False
    assert gate_passed(report, "MEDIUM") is False
    assert gate_passed(report, "CRITICAL") is True  # HIGH < CRITICAL threshold


def test_finding_below_threshold_passes():
    report = _report({"LOW": 2, "INFO": 1})
    assert gate_passed(report, "HIGH") is True
    assert gate_passed(report, "LOW") is False


def test_critical_fails_at_every_threshold():
    report = _report({"CRITICAL": 1})
    for threshold in SEVERITIES:
        assert gate_passed(report, threshold) is False


@pytest.mark.parametrize("threshold", SEVERITIES)
def test_non_scored_fails_closed_at_every_threshold(threshold):
    # The bug DECISIONS.md was written to fix: all findings non-scored
    # (e.g. coverage-gap placeholders) must never pass the gate.
    report = _report(non_scored_count=1)
    assert gate_passed(report, threshold) is False


def test_non_scored_count_zero_missing_key_ok():
    # Summary without the key (older reports) must behave like zero.
    report = {"summary": {"total": 0, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}}
    assert gate_passed(report, "HIGH") is True


def test_severity_and_non_scored_both_fail():
    report = _report({"HIGH": 1}, non_scored_count=2)
    assert gate_passed(report, "HIGH") is False
