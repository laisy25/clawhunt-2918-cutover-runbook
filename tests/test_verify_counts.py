"""Reconciliation logic: counts alone are not enough, content drift must be caught."""
from scripts.verify_counts import compare, snapshot


def make(row_count: int, checksum: str):
    return {"members": {"rows": row_count, "checksum": checksum}}


def test_identical_snapshots_report_zero_difference():
    report = compare(make(5, "abc"), make(5, "abc"))
    assert report["diff_total"] == 0
    assert report["verdict"] == "PASS"


def test_missing_row_is_reported_as_negative_difference():
    report = compare(make(5, "abc"), make(4, "abc"))
    assert report["tables"]["members"]["row_diff"] == -1
    assert report["verdict"] == "FAIL"


def test_checksum_detects_same_row_count_edit():
    """The rehearsal bug: 5 rows on both sides but one display_name was edited."""
    report = compare(make(5, "abc"), make(5, "abd"))
    assert report["tables"]["members"]["row_diff"] == 0
    assert report["tables"]["members"]["checksum_equal"] is False
    assert report["verdict"] == "FAIL", "an edited row must not pass as reconciled"


def test_reconcile_evidence_from_the_rehearsal_is_green():
    import conftest

    report = conftest.read_json("evidence/reconcile.json")
    if report is None:
        import pytest

        pytest.skip("run the rehearsal first")
    assert report["diff_total"] == 0
    assert all(item["row_diff"] == 0 for item in report["tables"].values())
    assert all(item["checksum_equal"] for item in report["tables"].values())
