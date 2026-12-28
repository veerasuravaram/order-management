"""Users: create, read, update, delete, reset password. Admin only."""

import sqlite3
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import images, security
from .db import Db
from .deps import Database, Uploads, admin_only, text
from .setup import USERNAME_PATTERN

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(admin_only)])


class UserIn(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    first_name: text(60, 1)
    last_name: text(60, 1)
    role: Literal["admin", "inventory_specialist"]


class NewUser(UserIn):
    temporary_password: security.NewPassword


class ResetPassword(BaseModel):
    temporary_password: security.NewPassword


def _out(row: sqlite3.Row) -> dict:
    name = row["profile_pic"]
    return {
        "id": row["id"],
        "username": row["username"],
        "first_name": row["first_name"],
        "last_name": row["last_name"],
        "role": row["role"],
        "must_change_password": bool(row["must_change_password"]),
        "image_url": f"/api/users/{row['id']}/image?v={name[:8]}" if name else None,
    }


SELECT = "SELECT u.*, r.name AS role FROM users u JOIN roles r ON r.id = u.role_id"


def _find(db: Db, user_id: uuid.UUID) -> sqlite3.Row:
    row = db.one(f"{SELECT} WHERE u.id = ?", (str(user_id),))
    if not row:
        raise HTTPException(404, "This user doesn't exist.")
    return row


def _keep_an_admin(db: Db, user: sqlite3.Row, message: str) -> None:
    """Call inside a transaction, before an admin is removed or demoted."""
    if user["role"] != "admin":
        return
    others = db.one(
        """SELECT 1 FROM users u JOIN roles r ON r.id = u.role_id
           WHERE r.name = 'admin' AND u.id <> ? LIMIT 1""",
        (user["id"],),
    )
    if not others:
        raise HTTPException(409, message)


def _check_username(db: Db, username: str, user_id: uuid.UUID) -> None:
    if db.one(
        "SELECT 1 FROM users WHERE username = ? AND id <> ?", (username, str(user_id))
    ):
        raise HTTPException(409, "That username is taken. Choose another.")


@router.get("")
def list_users(db: Database) -> list[dict]:
    return [_out(row) for row in db.execute(f"{SELECT} ORDER BY u.username")]


@router.get("/{user_id}")
def read_user(user_id: uuid.UUID, db: Database) -> dict:
    return _out(_find(db, user_id))


@router.post("", status_code=201)
def create_user(body: NewUser, db: Database) -> dict:
    user_id = uuid.uuid4()
    password_hash = security.hash_password(body.temporary_password)
    with db.transaction():
        _check_username(db, body.username, user_id)
        db.execute(
            """INSERT INTO users (id, username, first_name, last_name, role_id,
                                  password_hash, must_change_password)
               SELECT ?, ?, ?, ?, id, ?, 1 FROM roles WHERE name = ?""",
            (
                str(user_id), body.username, body.first_name, body.last_name,
                password_hash, body.role,
            ),
        )
    return _out(_find(db, user_id))


@router.put("/{user_id}")
def update_user(user_id: uuid.UUID, body: UserIn, db: Database) -> dict:
    with db.transaction():
        user = _find(db, user_id)
        _check_username(db, body.username, user_id)
        if body.role != "admin":
            _keep_an_admin(
                db, user, "This is the last admin. Make someone else an admin first."
            )
        db.execute(
            """UPDATE users SET username = ?, first_name = ?, last_name = ?,
               role_id = (SELECT id FROM roles WHERE name = ?) WHERE id = ?""",
            (body.username, body.first_name, body.last_name, body.role, str(user_id)),
        )
    return _out(_find(db, user_id))


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: uuid.UUID, db: Database, uploads: Uploads) -> None:
    with db.transaction():
        user = _find(db, user_id)
        _keep_an_admin(db, user, "The last admin can't be deleted.")
        db.execute("DELETE FROM users WHERE id = ?", (str(user_id),))
    images.remove(uploads, user["profile_pic"])


@router.post("/{user_id}/reset-password", status_code=204)
def reset_password(user_id: uuid.UUID, body: ResetPassword, db: Database) -> None:
    password_hash = security.hash_password(body.temporary_password)
    with db.transaction():
        _find(db, user_id)
        db.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 1 WHERE id = ?",
            (password_hash, str(user_id)),
        )
        security.end_all_sessions(db, str(user_id))


@router.get("/{user_id}/image")
def read_image(user_id: uuid.UUID, db: Database, uploads: Uploads) -> FileResponse:
    return images.respond(uploads, _find(db, user_id)["profile_pic"])


@router.put("/{user_id}/image")
def set_image(user_id: uuid.UUID, file: UploadFile, db: Database, uploads: Uploads) -> dict:
    old = _find(db, user_id)["profile_pic"]
    name = images.save(uploads, file)
    db.execute("UPDATE users SET profile_pic = ? WHERE id = ?", (name, str(user_id)))
    images.remove(uploads, old)
    return _out(_find(db, user_id))


@router.delete("/{user_id}/image", status_code=204)
def delete_image(user_id: uuid.UUID, db: Database, uploads: Uploads) -> None:
    old = _find(db, user_id)["profile_pic"]
    db.execute("UPDATE users SET profile_pic = NULL WHERE id = ?", (str(user_id),))
    images.remove(uploads, old)
