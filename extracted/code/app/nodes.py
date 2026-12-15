"""
nodes.py — LANGGRAPH AGENT NODES
================================

Each node is a function that takes the current state, does work, and returns
updated state. These are the "agents" in our orchestrator + specialist design.

Orchestrator: Decides which specialists to call
Data Reader: Loads data from database via tools
Policy Checker: Runs deterministic policy rules
Fraud Checker: Runs fraud/duplicate checks
Decider: Combines everything into final decision
"""

from __future__ import annotations

from typing import Dict, Any, List
from app.state import InvoiceState, initial_state
from app import tools
from app.policy_engine import run_all_checks, combine_results


# ---------------------------------------------------------------------------
# Node 1: Orchestrator — decides which specialists to call
# ---------------------------------------------------------------------------
def orchestrator_node(state: InvoiceState) -> InvoiceState:
    """
    The orchestrator decides what needs to be checked for this invoice.

    For Part A (Associate), we always call all three specialists because
    every invoice needs the same core checks. The orchestrator still
    coordinates the flow and logs what it's doing.
    """
    state["step"] = "orchestrator"
    print(f"  [Orchestrator] Starting check for invoice {state['invoice_id']}")
    print(f"  [Orchestrator] Will call: Data Reader, Policy Checker, Fraud Checker")
    return state


# ---------------------------------------------------------------------------
# Node 2: Data Reader Specialist — loads all data via tools
# ---------------------------------------------------------------------------
def data_reader_node(state: InvoiceState) -> InvoiceState:
    """
    Data Reader specialist: loads invoice, PO, GRN, vendor, items, payments,
    and documents using the tool functions in tools.py.
    """
    state["step"] = "data_reader"
    invoice_id = state["invoice_id"]
    print(f"  [Data Reader] Loading data for {invoice_id}...")

    try:
        # Load invoice + lines
        inv_result = tools.load_invoice(invoice_id)
        state["invoice_data"] = inv_result.get("invoice")
        state["invoice_lines"] = inv_result.get("lines", [])

        if not state["invoice_data"]:
            state["error"] = f"Invoice {invoice_id} not found in database"
            return state

        invoice = state["invoice_data"]
        po_id = invoice.get("po_id")
        vendor_id = invoice.get("vendor_id")

        # Load PO + lines
        if po_id:
            po_result = tools.load_purchase_order(po_id)
            state["po_data"] = po_result.get("po")
            state["po_lines"] = po_result.get("lines", [])

            # Load GRN for this PO
            if state["po_data"]:
                po_id = state["po_data"].get("po_id")
                if po_id:
                    grn_result = tools.load_goods_receipt_by_po(po_id)
                    state["grn_data"] = grn_result.get("grn")
                    state["grn_lines"] = grn_result.get("lines", [])

        # Load vendor
        if vendor_id:
            state["vendor_data"] = tools.load_vendor(vendor_id)

        # Load items (for GST rate checking)
        item_codes = [l.get("item_code") for l in state["invoice_lines"] if l.get("item_code")]
        state["items"] = tools.load_items(item_codes)

        # Load past payments (for duplicate check)
        state["payments"] = tools.load_payments()

        # Load documents
        state["ap_policy_text"] = tools.read_document("ap_policy.md")
        state["vendor_agreements"] = tools.read_vendor_agreements()
        state["vendor_email"] = tools.read_vendor_email(invoice_id)

        print(f"  [Data Reader] Loaded invoice, PO, GRN, vendor, items, payments, documents")

    except Exception as exc:
        state["error"] = f"Data Reader error: {exc}"
        print(f"  [Data Reader] ERROR: {exc}")

    return state


# ---------------------------------------------------------------------------
# Node 3: Policy Checker Specialist — runs deterministic rules
# ---------------------------------------------------------------------------
def policy_checker_node(state: InvoiceState) -> InvoiceState:
    """
    Policy Checker specialist: runs the AP policy rules from policy_engine.py.
    These are deterministic Python checks (not LLM).
    """
    state["step"] = "policy_checker"
    print(f"  [Policy Checker] Running policy rules...")

    try:
        if state.get("error"):
            return state  # Skip if data reader failed

        results = run_all_checks(
            invoice_data=state.get("invoice_data"),
            invoice_lines=state.get("invoice_lines", []),
            po_data=state.get("po_data"),
            po_lines=state.get("po_lines", []),
            grn_data=state.get("grn_data"),
            grn_lines=state.get("grn_lines", []),
            vendor_data=state.get("vendor_data"),
            items=state.get("items", []),
            payments=state.get("payments", []),
            vendor_agreements=state.get("vendor_agreements", []),
        )

        state["policy_results"] = results

        # Log each result
        for r in results:
            status = "PASS" if r.get("passed") else "FAIL"
            print(f"    [{status}] {r['rule']}: {r.get('detail', '')}")

    except Exception as exc:
        state["error"] = f"Policy Checker error: {exc}"
        print(f"  [Policy Checker] ERROR: {exc}")

    return state


# ---------------------------------------------------------------------------
# Node 4: Fraud Checker Specialist — additional fraud/duplicate checks
# ---------------------------------------------------------------------------
def fraud_checker_node(state: InvoiceState) -> InvoiceState:
    """
    Fraud Checker specialist: focuses on fraud-related checks
    (duplicate, blocked vendor, bank change risk).

    In Part A, these rules are already in policy_engine.py, but we
    separate them into their own node to show the specialist pattern.
    """
    state["step"] = "fraud_checker"
    print(f"  [Fraud Checker] Running fraud checks...")

    try:
        if state.get("error"):
            return state

        # Extract fraud-related results from policy_results
        fraud_rules = {"DUPLICATE", "VENDOR_BLOCKED", "BANK_CHANGE_RISK", "UNKNOWN_PO"}
        fraud_results = [
            r for r in state.get("policy_results", [])
            if r.get("rule") in fraud_rules
        ]

        state["fraud_results"] = fraud_results

        for r in fraud_results:
            status = "PASS" if r.get("passed") else "FAIL"
            print(f"    [{status}] {r['rule']}: {r.get('detail', '')}")

    except Exception as exc:
        state["error"] = f"Fraud Checker error: {exc}"
        print(f"  [Fraud Checker] ERROR: {exc}")

    return state


# ---------------------------------------------------------------------------
# Node 5: Decider — combines everything into final decision
# ---------------------------------------------------------------------------
def decider_node(state: InvoiceState) -> InvoiceState:
    """
    Decider: combines all specialist results into the final decision.
    Uses combine_results from policy_engine.py.
    """
    state["step"] = "decider"
    print(f"  [Decider] Making final decision...")

    try:
        if state.get("error"):
            state["decision"] = "escalate"
            state["reason_code"] = ["UNKNOWN_PO"]
            state["needs_human"] = True
            state["amount"] = None
            state["citations"] = []
            return state

        # Combine policy results into decision
        combined = combine_results(state.get("policy_results", []))
        state["decision"] = combined["decision"]
        state["reason_code"] = combined["reason_code"]
        state["needs_human"] = combined["needs_human"]

        # Set amount from invoice
        invoice = state.get("invoice_data") or {}
        state["amount"] = invoice.get("total")

        # needs_human: also true if amount > ₹5,00,000
        if state["amount"] and state["amount"] > 500000:
            state["needs_human"] = True

        # Build citations
        citations: List[str] = []
        if state.get("po_data"):
            citations.append(state["po_data"].get("po_id", ""))
        if state.get("grn_data"):
            citations.append(state["grn_data"].get("grn_id", ""))
        for line in state.get("invoice_lines", []):
            citations.append(line.get("line_id", ""))
        # Add vendor agreement IDs if any were used (price revision)
        import re
        for agr in state.get("vendor_agreements", []):
            filename = agr.get("filename", "")
            citations.append(filename.replace(".md", ""))
            # Also extract agreement ID from content (e.g. "AGR-3107")
            content = agr.get("content", "")
            agr_ids = re.findall(r"AGR-\d+", content)
            citations.extend(agr_ids)
        # Remove empties and duplicates
        citations = list(dict.fromkeys([c for c in citations if c]))
        state["citations"] = citations

        print(f"  [Decider] Decision: {state['decision']}")
        print(f"  [Decider] Reason: {state['reason_code']}")
        print(f"  [Decider] Amount: Rs.{state['amount']}")
        print(f"  [Decider] Needs human: {state['needs_human']}")

    except Exception as exc:
        state["error"] = f"Decider error: {exc}"
        print(f"  [Decider] ERROR: {exc}")

    return state


# ---------------------------------------------------------------------------
# Node 6: Save Result — writes to mock_system/
# ---------------------------------------------------------------------------
def save_result_node(state: InvoiceState) -> InvoiceState:
    """
    Save the final result to mock_system/erp_payment_status.jsonl
    and (for holds) write a vendor email to mock_system/outbox/.
    """
    state["step"] = "save_result"
    print(f"  [Save Result] Writing to mock_system/...")

    try:
        import json
        from pathlib import Path
        from datetime import datetime

        mock_dir = Path(state.get("DATA_DIR", ".")) / "mock_system"
        mock_dir.mkdir(parents=True, exist_ok=True)

        # Build result JSON
        result = {
            "case_id": state.get("case_id", ""),
            "decision": state.get("decision"),
            "reason_code": state.get("reason_code", []),
            "amount": state.get("amount"),
            "citations": state.get("citations", []),
            "needs_human": state.get("needs_human", False),
            "trace_id": state.get("trace_id", ""),
        }

        # Append to erp_payment_status.jsonl
        erp_file = mock_dir / "erp_payment_status.jsonl"
        with open(erp_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")

        # For holds, write vendor email to outbox
        if state.get("decision") == "hold":
            outbox_dir = mock_dir / "outbox"
            outbox_dir.mkdir(parents=True, exist_ok=True)
            invoice_id = state.get("invoice_id", "unknown")
            email_file = outbox_dir / f"{invoice_id}.md"

            # Build vendor email content
            email_lines = [
                f"# Payment Hold Notice — Invoice {invoice_id}",
                f"",
                f"Date: {datetime.now().strftime('%Y-%m-%d')}",
                f"Decision: HOLD",
                f"Reason: {', '.join(state.get('reason_code', []))}",
                f"Amount: Rs.{state.get('amount', 0)}",
                f"",
                f"Your invoice has been placed on hold. Please contact the AP manager.",
                f"",
            ]
            email_file.write_text("\n".join(email_lines), encoding="utf-8")

        print(f"  [Save Result] Result written to {erp_file}")
        if state.get("decision") == "hold":
            print(f"  [Save Result] Vendor email written to outbox/")

    except Exception as exc:
        print(f"  [Save Result] ERROR: {exc}")
        # Don't set error here — the result was still computed, just saving failed

    return state
