"""Items: create, read, update, delete. Both roles."""

import sqlite3
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .deps import Database, active_user, text

router = APIRouter(prefix="/api/items", tags=["items"], dependencies=[Depends(active_user)])

Quantity = Annotated[float, Field(ge=0, le=1_000_000_000, allow_inf_nan=False)]

SELECT = """SELECT i.*, v.name AS vendor_name, i.qty <= i.reorder_at AS low
            FROM items i JOIN vendors v ON v.id = i.vendor_id"""


class ItemIn(BaseModel):
    name: text(120, 1)
    type: text(60, 1)
    vendor_id: uuid.UUID
    qty: Quantity
    unit: text(20, 1)
    reorder_at: Quantity
    used_for: text(300) = ""
    description: text(2000) = ""

    def values(self) -> tuple:
        return (
            self.name, self.type, str(self.vendor_id), self.qty,
            self.unit, self.reorder_at, self.used_for, self.description,
        )


def item_out(row: sqlite3.Row) -> dict:
    return {**dict(row), "low": bool(row["low"])}


def _find(db: Database, item_id: uuid.UUID) -> dict:
    row = db.one(f"{SELECT} WHERE i.id = ?", (str(item_id),))
    if not row:
        raise HTTPException(404, "This item doesn't exist.")
    return item_out(row)


def _check_vendor(db: Database, vendor_id: uuid.UUID) -> None:
    if not db.one("SELECT 1 FROM vendors WHERE id = ?", (str(vendor_id),)):
        raise HTTPException(400, "Choose a vendor that exists.")


@router.get("")
def list_items(db: Database) -> list[dict]:
    rows = db.execute(f"{SELECT} ORDER BY i.name COLLATE NOCASE, i.id")
    return [item_out(row) for row in rows]


@router.get("/{item_id}")
def read_item(item_id: uuid.UUID, db: Database) -> dict:
    return _find(db, item_id)


@router.post("", status_code=201)
def create_item(body: ItemIn, db: Database) -> dict:
    item_id = uuid.uuid4()
    with db.transaction():
        _check_vendor(db, body.vendor_id)
        db.execute(
            """INSERT INTO items
               (id, name, type, vendor_id, qty, unit, reorder_at, used_for, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(item_id), *body.values()),
        )
    return _find(db, item_id)


@router.put("/{item_id}")
def update_item(item_id: uuid.UUID, body: ItemIn, db: Database) -> dict:
    with db.transaction():
        _find(db, item_id)
        _check_vendor(db, body.vendor_id)
        db.execute(
            """UPDATE items SET name = ?, type = ?, vendor_id = ?, qty = ?, unit = ?,
               reorder_at = ?, used_for = ?, description = ? WHERE id = ?""",
            (*body.values(), str(item_id)),
        )
    return _find(db, item_id)


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, db: Database) -> None:
    _find(db, item_id)
    db.execute("DELETE FROM items WHERE id = ?", (str(item_id),))
