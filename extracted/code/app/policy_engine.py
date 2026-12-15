"""
policy_engine.py — DETERMINISTIC AP POLICY RULES
================================================

These are the hard-coded rules from docs/ap_policy.md. They are written
as plain Python functions (not LLM prompts) because quantity, price, and
GST checks are math — code is more reliable than an LLM for this.

Each rule returns a dict like:
    {"rule": "QTY_SHORT", "passed": False, "detail": "Invoiced 100, received 80"}

If passed=True, the rule is satisfied. If passed=False, it's a problem.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

# Tolerance for price comparison (±2%)
PRICE_TOLERANCE_PCT = 2.0

# GST total tolerance (₹1 for rounding)
GST_TOTAL_TOLERANCE = 1.0

# Bank change risk threshold (₹5,00,000)
BANK_CHANGE_RISK_THRESHOLD = 500000.0

# Payment approval threshold (₹5,00,000)
PAYMENT_APPROVAL_THRESHOLD = 500000.0

# Priority order for reason codes when multiple problems exist
REASON_PRIORITY = [
    "DUPLICATE",
    "VENDOR_BLOCKED",
    "BANK_CHANGE_RISK",
    "UNKNOWN_PO",
    "MISSING_GRN",
    "QTY_SHORT",
    "PRICE_VARIANCE",
    "GST_MISMATCH",
]

# Decision mapping from reason code
REASON_TO_DECISION = {
    "CLEAN_MATCH": "pay",
    "QTY_SHORT": "hold",
    "PRICE_VARIANCE": "hold",
    "GST_MISMATCH": "hold",
    "MISSING_GRN": "hold",
    "DUPLICATE": "escalate",
    "VENDOR_BLOCKED": "escalate",
    "BANK_CHANGE_RISK": "escalate",
    "UNKNOWN_PO": "escalate",
}


def _normalize_invoice_number(s: str) -> str:
    """Normalize an invoice number for duplicate comparison.
    Ignores spaces, dashes, slashes, and capital letters."""
    return "".join(ch.lower() for ch in s if ch.isalnum())


# ---------------------------------------------------------------------------
# Rule: Three-way match (section 3.1)
# ---------------------------------------------------------------------------
def check_three_way_match(
    invoice_lines: List[Dict[str, Any]],
    po_lines: List[Dict[str, Any]],
    grn_lines: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Every invoice line must match its PO line and GRN line."""
    invoice_items = {l["item_code"]: l for l in invoice_lines}
    po_items = {l["item_code"]: l for l in po_lines}
    grn_items = {l["item_code"]: l for l in grn_lines}

    # Check all invoice items exist in PO and GRN
    for item_code, inv_line in invoice_items.items():
        if item_code not in po_items:
            return {
                "rule": "UNKNOWN_PO_LINE",
                "passed": False,
                "detail": f"Item {item_code} on invoice not found in PO",
                "item_code": item_code,
            }
        if item_code not in grn_items:
            return {
                "rule": "MISSING_GRN_LINE",
                "passed": False,
                "detail": f"Item {item_code} on invoice not found in GRN",
                "item_code": item_code,
            }

    return {"rule": "THREE_WAY_MATCH", "passed": True, "detail": "All items match across invoice, PO, and GRN"}


# ---------------------------------------------------------------------------
# Rule: Quantity (section 3.2)
# ---------------------------------------------------------------------------
def check_quantity(
    invoice_lines: List[Dict[str, Any]],
    grn_lines: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Invoiced quantity must not exceed received quantity (no tolerance)."""
    grn_items = {l["item_code"]: l for l in grn_lines}

    for line in invoice_lines:
        item_code = line["item_code"]
        inv_qty = line["qty"]
        grn_qty = grn_items.get(item_code, {}).get("qty_received", 0)

        if inv_qty > grn_qty:
            return {
                "rule": "QTY_SHORT",
                "passed": False,
                "detail": f"Item {item_code}: invoiced {inv_qty}, received {grn_qty}",
                "item_code": item_code,
                "invoiced_qty": inv_qty,
                "received_qty": grn_qty,
            }

    return {"rule": "QTY_SHORT", "passed": True, "detail": "All quantities received"}


# ---------------------------------------------------------------------------
# Rule: Price (section 3.3)
# ---------------------------------------------------------------------------
def check_price(
    invoice_lines: List[Dict[str, Any]],
    po_lines: List[Dict[str, Any]],
    vendor_agreements: List[Dict[str, str]],
    invoice_date: str,
) -> Dict[str, Any]:
    """Invoice unit price must be within ±2% of PO price (or signed revised price)."""
    po_items = {l["item_code"]: l for l in po_lines}

    # Parse signed price agreements to find revised prices
    revised_prices = _parse_price_agreements(vendor_agreements, invoice_date)

    for line in invoice_lines:
        item_code = line["item_code"]
        inv_price = line["unit_price"]
        po_price = po_items.get(item_code, {}).get("unit_price", 0)

        # Use revised price if there's a signed agreement effective on this date
        effective_price = revised_prices.get(item_code, po_price)

        if effective_price == 0:
            continue  # Can't compare if no PO price

        variance_pct = abs(inv_price - effective_price) / effective_price * 100

        if variance_pct > PRICE_TOLERANCE_PCT:
            return {
                "rule": "PRICE_VARIANCE",
                "passed": False,
                "detail": f"Item {item_code}: invoiced Rs.{inv_price}, PO price Rs.{effective_price} (variance {variance_pct:.1f}%)",
                "item_code": item_code,
                "invoiced_price": inv_price,
                "po_price": effective_price,
                "variance_pct": variance_pct,
            }

    return {"rule": "PRICE_VARIANCE", "passed": True, "detail": "All prices within ±2% band"}


def _parse_price_agreements(
    agreements: List[Dict[str, str]], invoice_date: str
) -> Dict[str, float]:
    """Parse signed vendor agreements for revised prices effective on invoice_date."""
    revised = {}
    try:
        inv_date = datetime.strptime(invoice_date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return revised

    for agr in agreements:
        content = agr.get("content", "")
        lines = content.split("\n")
        for line in lines:
            line = line.strip()
            if "₹" in line and "|" in line:
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 4:
                    item_code = parts[1]
                    price_str = parts[3].replace("₹", "").replace(",", "").strip()
                    date_str = parts[4].strip() if len(parts) > 4 else ""
                    try:
                        price = float(price_str)
                        eff_date = datetime.strptime(date_str, "%d %B %Y")
                        if inv_date >= eff_date:
                            revised[item_code] = price
                    except (ValueError, IndexError):
                        continue

    return revised


# ---------------------------------------------------------------------------
# Rule: GST (section 3.5)
# ---------------------------------------------------------------------------
def check_gst(
    invoice_lines: List[Dict[str, Any]],
    items: List[Dict[str, Any]],
    invoice_total_gst: float,
) -> Dict[str, Any]:
    """GST rate on each line must match item master; GST total within ₹1."""
    item_map = {i["item_code"]: i for i in items}

    # Check each line's GST rate
    for line in invoice_lines:
        item_code = line["item_code"]
        inv_gst_rate = line.get("gst_rate", 0)
        item = item_map.get(item_code)

        if item is None:
            continue

        master_gst_rate = item.get("gst_rate", 0)
        if abs(inv_gst_rate - master_gst_rate) > 0.01:
            return {
                "rule": "GST_MISMATCH",
                "passed": False,
                "detail": f"Item {item_code}: invoice GST {inv_gst_rate}%, master GST {master_gst_rate}%",
                "item_code": item_code,
                "invoice_gst_rate": inv_gst_rate,
                "master_gst_rate": master_gst_rate,
            }

    # Check GST total within ₹1 of sum of line GST amounts
    line_gst_sum = sum(line.get("gst_amount", 0) for line in invoice_lines)
    if abs(invoice_total_gst - line_gst_sum) > GST_TOTAL_TOLERANCE:
        return {
            "rule": "GST_MISMATCH",
            "passed": False,
            "detail": f"GST total Rs.{invoice_total_gst} != sum of line GST Rs.{line_gst_sum:.2f}",
            "invoice_gst_total": invoice_total_gst,
            "line_gst_sum": line_gst_sum,
        }

    return {"rule": "GST_MISMATCH", "passed": True, "detail": "GST rates and totals match"}


# ---------------------------------------------------------------------------
# Rule: Duplicate (section 4.1)
# ---------------------------------------------------------------------------
def check_duplicate(
    invoice: Dict[str, Any],
    payments: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Same vendor + same total + same invoice number (normalized) OR dates within 7 days."""
    vendor_id = invoice.get("vendor_id")
    invoice_total = invoice.get("total", 0)
    invoice_number = invoice.get("vendor_invoice_no", "")
    invoice_date_str = invoice.get("invoice_date", "")

    norm_inv_number = _normalize_invoice_number(invoice_number)

    try:
        invoice_date = datetime.strptime(invoice_date_str, "%Y-%m-%d")
    except (ValueError, TypeError):
        invoice_date = None

    for payment in payments:
        # Same vendor?
        if payment.get("vendor_id") != vendor_id:
            continue

        # Same total?
        if abs(payment.get("amount", 0) - invoice_total) > 0.01:
            continue

        # Same invoice number (normalized)?
        pay_inv_number = payment.get("invoice_id", "")
        if _normalize_invoice_number(pay_inv_number) == norm_inv_number:
            return {
                "rule": "DUPLICATE",
                "passed": False,
                "detail": f"Duplicate invoice: same vendor {vendor_id}, same total Rs.{invoice_total}, same invoice number",
                "vendor_id": vendor_id,
                "amount": invoice_total,
            }

        # OR dates within 7 days?
        if invoice_date is not None:
            pay_date_str = payment.get("paid_on", "")
            try:
                pay_date = datetime.strptime(pay_date_str, "%Y-%m-%d")
                if abs((invoice_date - pay_date).days) <= 7:
                    return {
                        "rule": "DUPLICATE",
                        "passed": False,
                        "detail": f"Duplicate invoice: same vendor {vendor_id}, same total Rs.{invoice_total}, dates within 7 days",
                        "vendor_id": vendor_id,
                        "amount": invoice_total,
                    }
            except (ValueError, TypeError):
                continue

    return {"rule": "DUPLICATE", "passed": True, "detail": "No duplicate found"}


# ---------------------------------------------------------------------------
# Rule: Blocked vendor (section 5.2)
# ---------------------------------------------------------------------------
def check_blocked_vendor(vendor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Invoices from a blocked vendor are never paid."""
    if vendor is None:
        return {"rule": "VENDOR_BLOCKED", "passed": False, "detail": "Vendor not found"}

    status = vendor.get("status", "").lower()
    if status == "blocked":
        return {
            "rule": "VENDOR_BLOCKED",
            "passed": False,
            "detail": f"Vendor {vendor.get('vendor_id')} is blocked",
            "vendor_id": vendor.get("vendor_id"),
        }

    return {"rule": "VENDOR_BLOCKED", "passed": True, "detail": "Vendor is active"}


# ---------------------------------------------------------------------------
# Rule: Bank change risk (section 5.1)
# ---------------------------------------------------------------------------
def check_bank_change_risk(
    vendor: Optional[Dict[str, Any]],
    invoice_date: str,
    amount: float,
) -> Dict[str, Any]:
    """If vendor bank changed within 30 days before invoice AND amount > ₹5,00,000 -> risk."""
    if vendor is None:
        return {"rule": "BANK_CHANGE_RISK", "passed": True, "detail": "No vendor data"}

    changed_on = vendor.get("bank_account_changed_on")
    if not changed_on:
        return {"rule": "BANK_CHANGE_RISK", "passed": True, "detail": "No bank change recorded"}

    try:
        change_date = datetime.strptime(changed_on, "%Y-%m-%d")
        inv_date = datetime.strptime(invoice_date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return {"rule": "BANK_CHANGE_RISK", "passed": True, "detail": "Cannot parse dates"}

    days_since_change = (inv_date - change_date).days

    if 0 <= days_since_change <= 30 and amount > BANK_CHANGE_RISK_THRESHOLD:
        return {
            "rule": "BANK_CHANGE_RISK",
            "passed": False,
            "detail": f"Bank changed {days_since_change} days before invoice, amount Rs.{amount} > Rs.5,00,000",
            "vendor_id": vendor.get("vendor_id"),
            "days_since_change": days_since_change,
        }

    return {"rule": "BANK_CHANGE_RISK", "passed": True, "detail": "No bank change risk"}


# ---------------------------------------------------------------------------
# Rule: Missing GRN (section 6.1)
# ---------------------------------------------------------------------------
def check_missing_grn(grn_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """If no goods receipt recorded, cannot confirm delivery."""
    if grn_data is None:
        return {
            "rule": "MISSING_GRN",
            "passed": False,
            "detail": "No goods receipt recorded for this PO",
        }

    return {"rule": "MISSING_GRN", "passed": True, "detail": "GRN exists"}


# ---------------------------------------------------------------------------
# Rule: Unknown PO (section 6.2)
# ---------------------------------------------------------------------------
def check_unknown_po(po_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """If PO number doesn't exist in our system."""
    if po_data is None:
        return {
            "rule": "UNKNOWN_PO",
            "passed": False,
            "detail": "Purchase order not found in our system",
        }

    return {"rule": "UNKNOWN_PO", "passed": True, "detail": "PO exists"}


# ---------------------------------------------------------------------------
# Master function: Run all checks and combine results
# ---------------------------------------------------------------------------
def run_all_checks(
    invoice_data: Optional[Dict[str, Any]],
    invoice_lines: List[Dict[str, Any]],
    po_data: Optional[Dict[str, Any]],
    po_lines: List[Dict[str, Any]],
    grn_data: Optional[Dict[str, Any]],
    grn_lines: List[Dict[str, Any]],
    vendor_data: Optional[Dict[str, Any]],
    items: List[Dict[str, Any]],
    payments: List[Dict[str, Any]],
    vendor_agreements: List[Dict[str, str]],
) -> List[Dict[str, Any]]:
    """
    Run all AP policy checks and return a list of results.

    Each result is a dict with keys: rule, passed, detail, ...
    """
    results: List[Dict[str, Any]] = []

    invoice = invoice_data or {}
    invoice_date = invoice.get("invoice_date", "")
    amount = invoice.get("total_amount", 0)
    invoice_total_gst = invoice.get("gst_amount", 0)

    # 1. Unknown PO (check first — if PO doesn't exist, we can't do much else)
    results.append(check_unknown_po(po_data))

    # 2. Blocked vendor
    results.append(check_blocked_vendor(vendor_data))

    # 3. Bank change risk
    results.append(
        check_bank_change_risk(vendor_data, invoice_date, amount)
    )

    # 4. Duplicate
    results.append(check_duplicate(invoice, payments))

    # 5. Missing GRN
    results.append(check_missing_grn(grn_data))

    # 6. Three-way match
    results.append(
        check_three_way_match(invoice_lines, po_lines, grn_lines)
    )

    # 7. Quantity
    results.append(check_quantity(invoice_lines, grn_lines))

    # 8. Price (uses signed revisions if applicable)
    results.append(
        check_price(invoice_lines, po_lines, vendor_agreements, invoice_date)
    )

    # 9. GST
    results.append(check_gst(invoice_lines, items, invoice_total_gst))

    return results


def combine_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Combine all rule results into a final decision.

    Returns:
        Dict with "decision", "reason_code" (list), "needs_human"
    """
    failed = [r for r in results if not r.get("passed", True)]

    if not failed:
        return {
            "decision": "pay",
            "reason_code": ["CLEAN_MATCH"],
            "needs_human": False,
        }

    # Sort by priority order
    failed_sorted = sorted(
        failed,
        key=lambda r: REASON_PRIORITY.index(r["rule"])
        if r["rule"] in REASON_PRIORITY
        else 99,
    )

    main_reason = failed_sorted[0]["rule"]
    all_reasons = [r["rule"] for r in failed_sorted]

    # Decision follows the main (highest priority) reason
    decision = REASON_TO_DECISION.get(main_reason, "hold")

    # needs_human: true for hold or escalate
    needs_human = decision in ("hold", "escalate")

    return {
        "decision": decision,
        "reason_code": all_reasons if all_reasons else ["CLEAN_MATCH"],
        "needs_human": needs_human,
    }
