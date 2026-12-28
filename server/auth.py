"""Log in, log out, and change your own password."""

import sqlite3

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import security
from .deps import COOKIE, Database, SignedIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: security.NewPassword


def me(user: sqlite3.Row) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "role": user["role"],
        "must_change_password": bool(user["must_change_password"]),
    }


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=security.SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: Database) -> dict:
    user = db.one(
        """SELECT u.*, r.name AS role FROM users u JOIN roles r ON r.id = u.role_id
           WHERE u.username = ?""",
        (body.username.strip(),),
    )
    stored = user["password_hash"] if user else security.DUMMY_HASH
    if not security.verify_password(body.password, stored) or not user:
        raise HTTPException(401, "Wrong username or password.")
    _set_cookie(request, response, security.create_session(db, user["id"]))
    return me(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Database) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        security.end_session(db, token)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")


@router.get("/me")
def read_me(user: SignedIn) -> dict:
    return me(user)


@router.post("/change-password")
def change_password(
    body: ChangePassword, request: Request, response: Response, user: SignedIn, db: Database
) -> dict:
    if not security.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "Your current password is wrong.")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a password that differs from the current one.")
    new_hash = security.hash_password(body.new_password)
    with db.transaction():
        db.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
            (new_hash, user["id"]),
        )
        security.end_all_sessions(db, user["id"])
        token = security.create_session(db, user["id"])
    _set_cookie(request, response, token)
    return {**me(user), "must_change_password": False}
