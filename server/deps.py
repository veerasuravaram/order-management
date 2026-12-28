"""Shared request dependencies: database, signed-in user and role checks."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from . import security
from .db import Db

COOKIE = "session"


def get_db(request: Request) -> Iterator[Db]:
    db = request.app.state.open_db()
    try:
        yield db
    finally:
        db.close()


Database = Annotated[Db, Depends(get_db)]


def signed_in(request: Request, db: Database) -> sqlite3.Row:
    """Any valid session, even one that still has to change its password."""
    token = request.cookies.get(COOKIE)
    user = security.session_user(db, token) if token else None
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


SignedIn = Annotated[sqlite3.Row, Depends(signed_in)]


def active_user(user: SignedIn) -> sqlite3.Row:
    if user["must_change_password"]:
        raise HTTPException(403, "Change your temporary password first.")
    return user


ActiveUser = Annotated[sqlite3.Row, Depends(active_user)]


def admin_only(user: ActiveUser) -> sqlite3.Row:
    if user["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user
