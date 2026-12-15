"""
state.py — SHARED STATE FOR THE LANGGRAPH WORKFLOW
===================================================

Every node in the graph reads from and writes to this same state dictionary.
Think of it as a shared blackboard that all agents can read and write to.
"""

from typing import TypedDict, List, Optional, Dict, Any
from datetime import datetime
import uuid


class InvoiceState(TypedDict, total=False):
    """
    The shared state passed between every node in the LangGraph workflow.

    Fields marked total=False means they are optional — nodes fill them in
    as the workflow progresses.
    """

    # --- Input ---
    invoice_id: str                      # The invoice ID from the test case
    case_id: str                         # The test case ID (for scoring)

    # --- Run metadata ---
    trace_id: str                        # Unique ID for this run
    step: str                            # Current step (for logging/debugging)
    error: Optional[str]                 # Error message if something failed

    # --- Data loaded from the database (by Data Reader specialist) ---
    invoice_data: Optional[Dict[str, Any]]
    invoice_lines: List[Dict[str, Any]]
    po_data: Optional[Dict[str, Any]]
    po_lines: List[Dict[str, Any]]
    grn_data: Optional[Dict[str, Any]]
    grn_lines: List[Dict[str, Any]]
    vendor_data: Optional[Dict[str, Any]]
    items: List[Dict[str, Any]]          # Item master (for GST rates)
    payments: List[Dict[str, Any]]       # Past payments (for duplicate check)

    # --- Documents (from docs/ folder) ---
    ap_policy_text: str
    vendor_agreements: List[Dict[str, str]]   # Signed price revision agreements
    vendor_email: Optional[str]               # Covering email from vendor (if any)

    # --- Specialist results ---
    policy_results: List[Dict[str, Any]]      # Results from Policy Checker
    fraud_results: List[Dict[str, Any]]       # Results from Fraud Checker

    # --- Final decision (by Decider) ---
    decision: Optional[str]                   # "pay" | "hold" | "escalate"
    reason_code: List[str]                    # e.g. ["CLEAN_MATCH"] or ["QTY_SHORT"]
    amount: Optional[float]                   # Invoice total
    citations: List[str]                      # Records the decision rests on
    needs_human: bool                         # True if AP manager must approve


def initial_state(invoice_id: str) -> InvoiceState:
    """Create a fresh state for a new invoice run."""
    return {
        "invoice_id": invoice_id,
        "trace_id": f"run-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{str(uuid.uuid4())[:8]}",
        "step": "start",
        "invoice_data": None,
        "invoice_lines": [],
        "po_data": None,
        "po_lines": [],
        "grn_data": None,
        "grn_lines": [],
        "vendor_data": None,
        "items": [],
        "payments": [],
        "ap_policy_text": "",
        "vendor_agreements": [],
        "vendor_email": None,
        "policy_results": [],
        "fraud_results": [],
        "decision": None,
        "reason_code": [],
        "amount": None,
        "citations": [],
        "needs_human": False,
        "error": None,
    }
