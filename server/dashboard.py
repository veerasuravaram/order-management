"""Current stock, with filters for vendor, type and low stock. Both roles."""

import uuid

from fastapi import APIRouter, Depends

from .deps import Database, active_user, text
from .items import SELECT, item_out

router = APIRouter(
    prefix="/api/dashboard", tags=["dashboard"], dependencies=[Depends(active_user)]
)


@router.get("")
def dashboard(
    db: Database,
    vendor_id: uuid.UUID | None = None,
    type: text(60, 1) | None = None,
    low_stock: bool = False,
) -> dict:
    conditions, params = [], []
    if vendor_id:
        conditions.append("i.vendor_id = ?")
        params.append(str(vendor_id))
    if type:
        conditions.append("i.type = ?")
        params.append(type)
    if low_stock:
        conditions.append("i.qty <= i.reorder_at")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = db.execute(f"{SELECT} {where} ORDER BY i.name COLLATE NOCASE, i.id", tuple(params))
    totals = db.one(
        "SELECT COUNT(*) AS items, COALESCE(SUM(qty <= reorder_at), 0) AS low FROM items"
    )
    # Filter choices come from everything in stock, not from the filtered rows.
    vendors = db.execute(
        """SELECT DISTINCT v.id, v.name FROM vendors v JOIN items i ON i.vendor_id = v.id
           ORDER BY v.name COLLATE NOCASE"""
    )
    types = db.execute("SELECT DISTINCT type FROM items ORDER BY type COLLATE NOCASE")
    return {
        "items": [
            {
                **item_out(row),
                # A reorder level of 0 is allowed, and has no ratio.
                "stock_ratio": round(row["qty"] / row["reorder_at"], 2) if row["reorder_at"] else None,
            }
            for row in rows
        ],
        "total_items": totals["items"],
        "low_items": totals["low"],
        "vendors": [dict(row) for row in vendors],
        "types": [row["type"] for row in types],
    }
