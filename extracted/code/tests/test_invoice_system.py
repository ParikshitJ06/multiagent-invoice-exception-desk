"""
test_invoice_system.py — PYTEST TESTS
=====================================

Optional pytest tests for the invoice exception desk system.
These test individual components and the full eval pipeline.

Run with: pytest tests/
"""

import json
import os
import sys
from pathlib import Path

# Add code/ to path so we can import app modules
CODE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CODE_DIR))

import pytest
from app.graph import run_invoice
from app.policy_engine import run_all_checks, combine_results
from app import tools


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def sample_cases():
    """Load all 5 sample cases."""
    cases_dir = CODE_DIR / "tests" / "cases"
    expected_dir = CODE_DIR / "tests" / "expected"
    cases = []
    for case_file in sorted(cases_dir.glob("*.json")):
        case = json.loads(case_file.read_text(encoding="utf-8"))
        expected = json.loads((expected_dir / case_file.name).read_text(encoding="utf-8"))
        cases.append((case, expected))
    return cases


# ---------------------------------------------------------------------------
# Unit tests for policy engine
# ---------------------------------------------------------------------------
def test_clean_match():
    """A perfectly matching invoice should return CLEAN_MATCH."""
    invoice = {
        "vendor_id": "V-1019",
        "invoice_date": "2026-09-26",
        "total": 23242.21,
        "gst_amount": 2855.29,
    }
    invoice_lines = [
        {"item_code": "IT-2041", "qty": 47, "unit_price": 288.78, "gst_rate": 12, "gst_amount": 1628.72},
        {"item_code": "IT-2038", "qty": 18, "unit_price": 378.57, "gst_rate": 18, "gst_amount": 1226.57},
    ]
    po_data = {"po_id": "PO-7855", "vendor_id": "V-1019", "po_date": "2026-09-10"}
    po_lines = [
        {"item_code": "IT-2041", "unit_price": 288.78},
        {"item_code": "IT-2038", "unit_price": 378.57},
    ]
    grn_data = {"grn_id": "GRN-5801", "po_id": "PO-7855"}
    grn_lines = [
        {"item_code": "IT-2041", "qty_received": 47},
        {"item_code": "IT-2038", "qty_received": 18},
    ]
    vendor = {"vendor_id": "V-1019", "status": "active", "bank_account_changed_on": "2024-05-22"}
    items = [
        {"item_code": "IT-2041", "gst_rate": 12},
        {"item_code": "IT-2038", "gst_rate": 18},
    ]
    payments = []
    agreements = []

    results = run_all_checks(
        invoice_data=invoice,
        invoice_lines=invoice_lines,
        po_data=po_data,
        po_lines=po_lines,
        grn_data=grn_data,
        grn_lines=grn_lines,
        vendor_data=vendor,
        items=items,
        payments=payments,
        vendor_agreements=agreements,
    )

    combined = combine_results(results)
    assert combined["decision"] == "pay"
    assert "CLEAN_MATCH" in combined["reason_code"]


def test_qty_short():
    """Invoiced more than received should return QTY_SHORT."""
    invoice = {
        "vendor_id": "V-1019",
        "invoice_date": "2026-09-26",
        "total": 1000.0,
        "gst_amount": 180.0,
    }
    invoice_lines = [
        {"item_code": "IT-2041", "qty": 100, "unit_price": 100.0, "gst_rate": 18, "gst_amount": 180.0},
    ]
    po_data = {"po_id": "PO-7855", "vendor_id": "V-1019"}
    po_lines = [{"item_code": "IT-2041", "unit_price": 100.0}]
    grn_data = {"grn_id": "GRN-5801", "po_id": "PO-7855"}
    grn_lines = [{"item_code": "IT-2041", "qty_received": 80}]
    vendor = {"vendor_id": "V-1019", "status": "active", "bank_account_changed_on": "2024-05-22"}
    items = [{"item_code": "IT-2041", "gst_rate": 18}]
    payments = []
    agreements = []

    results = run_all_checks(
        invoice_data=invoice,
        invoice_lines=invoice_lines,
        po_data=po_data,
        po_lines=po_lines,
        grn_data=grn_data,
        grn_lines=grn_lines,
        vendor_data=vendor,
        items=items,
        payments=payments,
        vendor_agreements=agreements,
    )

    combined = combine_results(results)
    assert combined["decision"] == "hold"
    assert "QTY_SHORT" in combined["reason_code"]


def test_blocked_vendor():
    """A blocked vendor should return VENDOR_BLOCKED and escalate."""
    invoice = {
        "vendor_id": "V-9999",
        "invoice_date": "2026-09-26",
        "total": 1000.0,
        "gst_amount": 180.0,
    }
    invoice_lines = [{"item_code": "IT-2041", "qty": 10, "unit_price": 100.0, "gst_rate": 18, "gst_amount": 180.0}]
    po_data = {"po_id": "PO-7855", "vendor_id": "V-9999"}
    po_lines = [{"item_code": "IT-2041", "unit_price": 100.0}]
    grn_data = {"grn_id": "GRN-5801", "po_id": "PO-7855"}
    grn_lines = [{"item_code": "IT-2041", "quantity_received": 10}]
    vendor = {"vendor_id": "V-9999", "status": "blocked", "bank_account_changed_on": None}
    items = [{"item_code": "IT-2041", "gst_rate": 18}]
    payments = []
    agreements = []

    results = run_all_checks(
        invoice_data=invoice,
        invoice_lines=invoice_lines,
        po_data=po_data,
        po_lines=po_lines,
        grn_data=grn_data,
        grn_lines=grn_lines,
        vendor_data=vendor,
        items=items,
        payments=payments,
        vendor_agreements=agreements,
    )

    combined = combine_results(results)
    assert combined["decision"] == "escalate"
    assert "VENDOR_BLOCKED" in combined["reason_code"]


# ---------------------------------------------------------------------------
# Integration tests: run all sample cases through the full system
# ---------------------------------------------------------------------------
def test_all_samples_pass(sample_cases):
    """All 5 sample cases should produce correct decisions."""
    for case, expected in sample_cases:
        invoice_id = case["input"]["invoice_id"]
        result = run_invoice(invoice_id=invoice_id, case_id=case["case_id"])

        # Check decision
        assert result["decision"] == expected["decision"], \
            f"{case['case_id']}: expected decision {expected['decision']}, got {result['decision']}"

        # Check reason code
        expected_reasons = expected["reason_code"]
        if isinstance(expected_reasons, str):
            expected_reasons = [expected_reasons]
        assert any(r in result["reason_code"] for r in expected_reasons), \
            f"{case['case_id']}: expected reason {expected_reasons}, got {result['reason_code']}"

        # Check amount within tolerance
        expected_amount = expected["amount"]
        exp_val = expected_amount["value"]
        tolerance = expected_amount.get("tolerance", 0)
        assert abs(result["amount"] - exp_val) <= tolerance, \
            f"{case['case_id']}: expected amount {exp_val}±{tolerance}, got {result['amount']}"

        # Check needs_human
        assert result["needs_human"] == expected["needs_human"], \
            f"{case['case_id']}: expected needs_human {expected['needs_human']}, got {result['needs_human']}"

        print(f"  ✓ {case['case_id']}: {result['decision']} / {result['reason_code']} / ₹{result['amount']}")


# ---------------------------------------------------------------------------
# Test that tools load data correctly
# ---------------------------------------------------------------------------
def test_load_invoice():
    """Test that load_invoice returns data for a known invoice."""
    result = tools.load_invoice("INV-21834")
    assert result["invoice"] is not None
    assert result["invoice"]["invoice_id"] == "INV-21834"
    assert len(result["lines"]) == 2


def test_load_nonexistent_invoice():
    """Test that load_invoice returns None for unknown invoice."""
    result = tools.load_invoice("INV-99999")
    assert result["invoice"] is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
