"""Vendors: create, read, update, delete. Both roles."""

import sqlite3
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import images
from .deps import Database, Uploads, active_user, text

router = APIRouter(
    prefix="/api/vendors", tags=["vendors"], dependencies=[Depends(active_user)]
)


class VendorIn(BaseModel):
    name: text(120, 1)
    address: text(300) = ""
    description: text(2000) = ""
    contact_person: text(120) = ""


def _out(row: sqlite3.Row) -> dict:
    vendor = dict(row)
    name = vendor.pop("image")
    # The stored name changes with each upload, so browsers never show an old one.
    vendor["image_url"] = f"/api/vendors/{vendor['id']}/image?v={name[:8]}" if name else None
    return vendor


def _find(db: Database, vendor_id: uuid.UUID) -> sqlite3.Row:
    row = db.one("SELECT * FROM vendors WHERE id = ?", (str(vendor_id),))
    if not row:
        raise HTTPException(404, "This vendor doesn't exist.")
    return row


@router.get("")
def list_vendors(db: Database) -> list[dict]:
    rows = db.execute(
        """SELECT v.*, (SELECT COUNT(*) FROM items i WHERE i.vendor_id = v.id) AS item_count
           FROM vendors v ORDER BY v.name COLLATE NOCASE, v.id"""
    )
    return [_out(row) for row in rows]


@router.get("/{vendor_id}")
def read_vendor(vendor_id: uuid.UUID, db: Database) -> dict:
    return _out(_find(db, vendor_id))


@router.post("", status_code=201)
def create_vendor(body: VendorIn, db: Database) -> dict:
    vendor_id = uuid.uuid4()
    db.execute(
        """INSERT INTO vendors (id, name, address, description, contact_person)
           VALUES (?, ?, ?, ?, ?)""",
        (str(vendor_id), body.name, body.address, body.description, body.contact_person),
    )
    return _out(_find(db, vendor_id))


@router.put("/{vendor_id}")
def update_vendor(vendor_id: uuid.UUID, body: VendorIn, db: Database) -> dict:
    db.execute(
        """UPDATE vendors SET name = ?, address = ?, description = ?, contact_person = ?
           WHERE id = ?""",
        (body.name, body.address, body.description, body.contact_person, str(vendor_id)),
    )
    return _out(_find(db, vendor_id))


@router.delete("/{vendor_id}", status_code=204)
def delete_vendor(vendor_id: uuid.UUID, db: Database, uploads: Uploads) -> None:
    with db.transaction():
        vendor = _find(db, vendor_id)
        count = db.one(
            "SELECT COUNT(*) AS n FROM items WHERE vendor_id = ?", (str(vendor_id),)
        )["n"]
        if count:
            items = "1 item" if count == 1 else f"{count} items"
            them = "it" if count == 1 else "them"
            raise HTTPException(
                409,
                f"{vendor['name']} still has {items}. "
                f"Delete {them} or move {them} to another vendor first.",
            )
        db.execute("DELETE FROM vendors WHERE id = ?", (str(vendor_id),))
    images.remove(uploads, vendor["image"])


@router.get("/{vendor_id}/image")
def read_image(vendor_id: uuid.UUID, db: Database, uploads: Uploads) -> FileResponse:
    return images.respond(uploads, _find(db, vendor_id)["image"])


@router.put("/{vendor_id}/image")
def set_image(vendor_id: uuid.UUID, file: UploadFile, db: Database, uploads: Uploads) -> dict:
    old = _find(db, vendor_id)["image"]
    name = images.save(uploads, file)
    db.execute("UPDATE vendors SET image = ? WHERE id = ?", (name, str(vendor_id)))
    images.remove(uploads, old)
    return _out(_find(db, vendor_id))


@router.delete("/{vendor_id}/image", status_code=204)
def delete_image(vendor_id: uuid.UUID, db: Database, uploads: Uploads) -> None:
    old = _find(db, vendor_id)["image"]
    db.execute("UPDATE vendors SET image = NULL WHERE id = ?", (str(vendor_id),))
    images.remove(uploads, old)
