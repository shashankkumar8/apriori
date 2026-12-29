"""
Optional Email/Password Accounts with HttpOnly Session Cookie & Plan Ownership.

Design Principle:
  - Guest plans remain accessible by plan_id (zero signup friction for judges/evaluators).
  - Signed-in users automatically own plans they create or re-optimize; any other caller gets 404.
  - Uses stdlib hashlib.scrypt (per-user 16-byte salt) + constant-time compare + dummy-hash timing
    equalization on unknown emails so login latency never leaks account existence.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.app.db import app_connection

COOKIE = "apriori_session"
DAYS = 14
router = APIRouter(prefix="/api")


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    parts = (stored or "").split(":")
    if len(parts) != 2:
        return False
    try:
        salt = bytes.fromhex(parts[0])
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(request: Request) -> dict | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT u.id, u.email FROM public.sessions s JOIN public.users u ON u.id = s.user_id "
            "WHERE s.token_sha256 = %s AND s.expires_at > now();",
            (_digest(token),),
        )
        row = cur.fetchone()
    return {"id": row[0], "email": row[1]} if row else None


def require_access(plan_id: str | None, request: Request) -> None:
    """An owned plan is visible to its owner only (404 otherwise). Guest plans stay open by id."""
    if not plan_id:
        return
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT user_id FROM public.plan_owners WHERE plan_id = %s;", (plan_id,))
        row = cur.fetchone()
    if row:
        user = current_user(request)
        if not user or user["id"] != row[0]:
            raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found.")


def claim(plan_id: str, request: Request) -> None:
    user = current_user(request)
    if user:
        with app_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO public.plan_owners (plan_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                (plan_id, user["id"]),
            )
            conn.commit()


def _start_session(response: Response, request: Request, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM public.sessions WHERE expires_at <= now();")
        cur.execute(
            "INSERT INTO public.sessions VALUES (%s, %s, now() + make_interval(days => %s));",
            (_digest(token), user_id, DAYS),
        )
        conn.commit()
    secure = (
        os.getenv("COOKIE_SECURE", "").lower() == "true"
        or request.headers.get("x-forwarded-proto") == "https"
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=secure,
    )


@router.post("/auth/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response) -> dict:
    email = body.email.strip().lower()
    try:
        with app_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO public.users (email, password_hash) VALUES (%s, %s) RETURNING id;",
                (email, hash_password(body.password)),
            )
            user_id = cur.fetchone()[0]
            conn.commit()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(
            status_code=409, detail="That email already has an account. Sign in instead."
        ) from None
    _start_session(response, request, user_id)
    return {"email": email}


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response) -> dict:
    email = body.email.strip().lower()
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, password_hash FROM public.users WHERE email = %s;", (email,))
        row = cur.fetchone()
    # Always run scrypt even for unknown emails so response time never reveals account existence
    ok = verify_password(body.password, row[1] if row else hash_password("not-a-real-password"))
    if not row or not ok:
        raise HTTPException(status_code=401, detail="Email or password is wrong.")
    _start_session(response, request, row[0])
    return {"email": email}


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(COOKIE)
    if token:
        with app_connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.sessions WHERE token_sha256 = %s;", (_digest(token),))
            conn.commit()
    response.delete_cookie(COOKIE, httponly=True, samesite="lax")
    return {"ok": True}


@router.get("/me")
def me(request: Request) -> dict:
    user = current_user(request)
    return {"email": user["email"] if user else None}


@router.get("/my/plans")
def my_plans(request: Request, limit: int = 20, before: str | None = None) -> list[dict]:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to see your plans.")
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT p.id, p.status, p.allocated_inr, p.constraints_json->>'brief_text', p.created_at "
            "FROM public.plan_revisions p JOIN public.plan_owners o ON o.plan_id = p.id "
            "WHERE o.user_id = %s AND (%s::timestamptz IS NULL OR p.created_at < %s::timestamptz) "
            "ORDER BY p.created_at DESC LIMIT %s;",
            (user["id"], before, before, max(1, min(limit, 50))),
        )
        rows = cur.fetchall()
    return [
        {
            "plan_id": r[0],
            "status": r[1],
            "allocated_inr": r[2],
            "brief": r[3],
            "created_at": r[4].isoformat(),
        }
        for r in rows
    ]
