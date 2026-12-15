"""
graph.py — LANGGRAPH WORKFLOW DEFINITION
========================================

Defines the agent workflow as a graph:
  START → Orchestrator → Data Reader → Policy Checker → Fraud Checker → Decider → Save Result → END

Each node is a specialist agent. The orchestrator coordinates the flow.
"""

from typing import Dict, Any
from langgraph.graph import StateGraph, END

from app.state import InvoiceState, initial_state
from app.nodes import (
    orchestrator_node,
    data_reader_node,
    policy_checker_node,
    fraud_checker_node,
    decider_node,
    save_result_node,
)


def build_graph():
    """
    Build and return the LangGraph workflow.

    Graph structure:
        START → orchestrator → data_reader → policy_checker → fraud_checker → decider → save_result → END
    """
    workflow = StateGraph(InvoiceState)

    # Add all nodes
    workflow.add_node("orchestrator", orchestrator_node)
    workflow.add_node("data_reader", data_reader_node)
    workflow.add_node("policy_checker", policy_checker_node)
    workflow.add_node("fraud_checker", fraud_checker_node)
    workflow.add_node("decider", decider_node)
    workflow.add_node("save_result", save_result_node)

    # Define the flow (linear for Part A)
    workflow.set_entry_point("orchestrator")
    workflow.add_edge("orchestrator", "data_reader")
    workflow.add_edge("data_reader", "policy_checker")
    workflow.add_edge("policy_checker", "fraud_checker")
    workflow.add_edge("fraud_checker", "decider")
    workflow.add_edge("decider", "save_result")
    workflow.add_edge("save_result", END)

    return workflow.compile()


def run_invoice(invoice_id: str, case_id: str = "") -> Dict[str, Any]:
    """
    Run the full agent workflow for one invoice.

    Args:
        invoice_id: The invoice ID to check
        case_id: The test case ID (for scoring)

    Returns:
        The final result dict
    """
    app = build_graph()

    # Create initial state
    state = initial_state(invoice_id)
    state["case_id"] = case_id

    # Set DATA_DIR in state for save_result_node
    import os
    state["DATA_DIR"] = os.environ.get("DATA_DIR", ".")

    # Run the graph
    final_state = app.invoke(state)

    # Build the result dict matching schema/result.schema.json
    result = {
        "case_id": final_state.get("case_id", ""),
        "decision": final_state.get("decision"),
        "reason_code": final_state.get("reason_code", []),
        "amount": final_state.get("amount"),
        "citations": final_state.get("citations", []),
        "needs_human": final_state.get("needs_human", False),
        "trace_id": final_state.get("trace_id", ""),
    }

    return result
