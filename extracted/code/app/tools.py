"""
tools.py — DATA LOADER TOOLS
=============================

These are the "tools" that specialist agents call to get data.
Agents get data ONLY through these tools — they never query the
database directly. This matches the assignment requirement.

All functions read from the SQLite database at DATA_DIR/data/ap.sqlite
and from Markdown documents in DATA_DIR/docs/.
"""

from __future__ import annotations

import sqlite3
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


DATA_DIR = Path(os.environ.get("DATA_DIR", "."))
DB_PATH = DATA_DIR / "data" / "ap.sqlite"
DOCS_DIR = DATA_DIR / "docs"


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def _connect() -> sqlite3.Connection:
    """Open a read-only connection to the SQLite database."""
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row  # lets us access columns by name
    return con


def _row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    """Convert a sqlite3.Row to a plain dict."""
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def _rows_to_dicts(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    """Convert a list of sqlite3.Row to a list of plain dicts."""
    return [{key: row[key] for key in row.keys()} for row in rows]


# ---------------------------------------------------------------------------
# Tool: Load invoice + its lines
# ---------------------------------------------------------------------------
def load_invoice(invoice_id: str) -> Dict[str, Any]:
    """
    Load an invoice and its line items from the database.

    Args:
        invoice_id: The invoice ID (e.g. "INV-21834")

    Returns:
        Dict with "invoice" (header info) and "lines" (line items)
    """
    con = _connect()
    try:
        invoice = con.execute(
            "SELECT * FROM invoices WHERE invoice_id = ?", (invoice_id,)
        ).fetchone()

        lines = con.execute(
            "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY line_no",
            (invoice_id,),
        ).fetchall()

        return {
            "invoice": _row_to_dict(invoice),
            "lines": _rows_to_dicts(lines),
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load purchase order + its lines
# ---------------------------------------------------------------------------
def load_purchase_order(po_id: str) -> Dict[str, Any]:
    """
    Load a purchase order and its line items.

    Args:
        po_id: The PO ID (e.g. "PO-7855")

    Returns:
        Dict with "po" (header info) and "lines" (line items)
    """
    con = _connect()
    try:
        po = con.execute(
            "SELECT * FROM purchase_orders WHERE po_id = ?", (po_id,)
        ).fetchone()

        lines = con.execute(
            "SELECT * FROM po_lines WHERE po_id = ? ORDER BY line_no",
            (po_id,),
        ).fetchall()

        return {
            "po": _row_to_dict(po),
            "lines": _rows_to_dicts(lines),
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load goods receipt note + its lines
# ---------------------------------------------------------------------------
def load_goods_receipt(grn_id: str) -> Dict[str, Any]:
    """
    Load a goods receipt note (GRN) and its line items.

    Args:
        grn_id: The GRN ID (e.g. "GRN-5801")

    Returns:
        Dict with "grn" (header info) and "lines" (line items)
    """
    con = _connect()
    try:
        grn = con.execute(
            "SELECT * FROM goods_receipts WHERE grn_id = ?", (grn_id,)
        ).fetchone()

        lines = con.execute(
            "SELECT * FROM grn_lines WHERE grn_id = ? ORDER BY po_line_no",
            (grn_id,),
        ).fetchall()

        return {
            "grn": _row_to_dict(grn),
            "lines": _rows_to_dicts(lines),
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load goods receipt note by PO ID
# ---------------------------------------------------------------------------
def load_goods_receipt_by_po(po_id: str) -> Dict[str, Any]:
    """
    Load a goods receipt note (GRN) by its PO ID.

    Args:
        po_id: The PO ID (e.g. "PO-7855")

    Returns:
        Dict with "grn" (header info) and "lines" (line items)
    """
    con = _connect()
    try:
        grn = con.execute(
            "SELECT * FROM goods_receipts WHERE po_id = ?", (po_id,)
        ).fetchone()

        if grn is None:
            return {"grn": None, "lines": []}

        grn_id = grn["grn_id"]
        lines = con.execute(
            "SELECT * FROM grn_lines WHERE grn_id = ? ORDER BY po_line_no",
            (grn_id,),
        ).fetchall()

        return {
            "grn": _row_to_dict(grn),
            "lines": _rows_to_dicts(lines),
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load vendor info
# ---------------------------------------------------------------------------
def load_vendor(vendor_id: str) -> Optional[Dict[str, Any]]:
    """
    Load vendor information.

    Args:
        vendor_id: The vendor ID (e.g. "V-1019")

    Returns:
        Vendor dict or None if not found
    """
    con = _connect()
    try:
        vendor = con.execute(
            "SELECT * FROM vendors WHERE vendor_id = ?", (vendor_id,)
        ).fetchone()
        return _row_to_dict(vendor)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load item master (for GST rates)
# ---------------------------------------------------------------------------
def load_items(item_codes: List[str]) -> List[Dict[str, Any]]:
    """
    Load item master records for given item codes.

    Args:
        item_codes: List of item codes (e.g. ["IT-2041", "IT-2038"])

    Returns:
        List of item dicts
    """
    if not item_codes:
        return []

    con = _connect()
    try:
        placeholders = ",".join("?" for _ in item_codes)
        items = con.execute(
            f"SELECT * FROM items WHERE item_code IN ({placeholders})",
            item_codes,
        ).fetchall()
        return _rows_to_dicts(items)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Load past payments (for duplicate check)
# ---------------------------------------------------------------------------
def load_payments() -> List[Dict[str, Any]]:
    """Load all past payments (used to detect duplicate invoices)."""
    con = _connect()
    try:
        payments = con.execute("SELECT * FROM payments").fetchall()
        return _rows_to_dicts(payments)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Tool: Read a Markdown document
# ---------------------------------------------------------------------------
def read_document(relative_path: str) -> str:
    """
    Read a Markdown document from the docs/ folder.

    Args:
        relative_path: Path relative to DATA_DIR/docs/ (e.g. "ap_policy.md")

    Returns:
        The document text, or empty string if not found
    """
    doc_path = DOCS_DIR / relative_path
    if not doc_path.exists():
        return ""
    return doc_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Tool: Read all vendor agreements
# ---------------------------------------------------------------------------
def read_vendor_agreements() -> List[Dict[str, str]]:
    """
    Read all signed vendor price agreements from docs/vendor_agreements/.

    Returns:
        List of dicts with "vendor_id", "filename", and "content"
    """
    agreements_dir = DOCS_DIR / "vendor_agreements"
    if not agreements_dir.exists():
        return []

    agreements = []
    for md_file in sorted(agreements_dir.glob("*.md")):
        # Extract vendor ID from filename like V-1001.md
        vendor_id = md_file.stem
        content = md_file.read_text(encoding="utf-8")
        agreements.append({
            "vendor_id": vendor_id,
            "filename": md_file.name,
            "content": content,
        })
    return agreements


# ---------------------------------------------------------------------------
# Tool: Read vendor email for an invoice (if one exists)
# ---------------------------------------------------------------------------
def read_vendor_email(invoice_id: str) -> Optional[str]:
    """
    Read a vendor's covering email for an invoice, if one exists.

    Args:
        invoice_id: The invoice ID (e.g. "INV-21834")

    Returns:
        Email text, or None if no email exists for this invoice
    """
    email_path = DOCS_DIR / "vendor_emails" / f"{invoice_id}.md"
    if not email_path.exists():
        return None
    return email_path.read_text(encoding="utf-8")
