"""S256 browser approval and one-use rotating grants. Only digests are stored."""

import base64
import hashlib
import secrets
import time

from fastapi import HTTPException, Request
from sqlalchemy import delete, select, update

from ..contracts import Authorization, CodeExchange, Refresh
from . import security as auth
from .storage import grants, pairs, refreshes, sessions, transaction

ACCESS = 900
LIFETIME = 28800
CODE = 90


def challenge(verifier):
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode()
        .rstrip("=")
    )


def validate(payload, request=None):
    eid = payload.extension_id
    if eid not in auth.extensions():
        raise HTTPException(403, "This extension is not approved.")
    if request and request.headers.get("origin") != "chrome-extension://" + eid:
        raise HTTPException(403, "Invalid browser origin.")
    if (
        not isinstance(payload, Refresh)
        and payload.redirect_uri != f"https://{eid}.chromiumapp.org/connected"
    ):
        raise HTTPException(403, "Invalid browser callback.")


def revoke_all(conn, owner):
    conn.execute(delete(grants).where(grants.c.user_id == owner))
    conn.execute(delete(pairs).where(pairs.c.user_id == owner))
    conn.execute(
        delete(sessions).where(sessions.c.user_id == owner, sessions.c.kind == "extension")
    )


def revoke_grant(conn, grant):
    conn.execute(delete(grants).where(grants.c.digest == grant.digest))
    conn.execute(delete(sessions).where(sessions.c.digest == grant.access_digest))


def issue(conn, grant):
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    stamp = time.time()
    deadline = grant.expires_at if grant.access_digest else stamp + LIFETIME
    expires = min(deadline, stamp + ACCESS)
    digest = auth.digest(access)
    if grant.access_digest:
        conn.execute(delete(sessions).where(sessions.c.digest == grant.access_digest))
    conn.execute(
        sessions.insert().values(
            digest=digest,
            user_id=grant.user_id,
            extension_id=grant.extension_id,
            kind="extension",
            expires_at=expires,
        )
    )
    conn.execute(
        update(grants)
        .where(grants.c.digest == grant.digest)
        .values(access_digest=digest, expires_at=deadline)
    )
    conn.execute(
        refreshes.insert().values(digest=auth.digest(refresh), grant_id=grant.digest, spent=False)
    )
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": int(expires - stamp),
        "refresh_expires_in": int(deadline - stamp),
        "audience": grant.extension_id,
        "scope": "checks",
    }


def install(app, envelope):
    @app.post("/api/v1/browser/authorize")
    def authorize(payload: Authorization, request: Request):
        validate(payload)
        user = request.state.user
        code = secrets.token_urlsafe(32)
        with transaction() as conn:
            conn.execute(
                grants.insert().values(
                    digest=auth.digest(code),
                    user_id=user["id"],
                    extension_id=payload.extension_id,
                    challenge=payload.code_challenge,
                    state_digest=auth.digest(payload.state),
                    expires_at=time.time() + CODE,
                )
            )
        return envelope(
            request, {"code": code, "state": payload.state, "redirect_uri": payload.redirect_uri}
        )

    @app.post("/api/v1/browser/exchange")
    def exchange(payload: CodeExchange, request: Request):
        validate(payload, request)
        with transaction() as conn:
            # Conditional first write serializes redemption on both supported databases.
            grant = conn.execute(
                update(grants)
                .where(
                    grants.c.digest == auth.digest(payload.code),
                    grants.c.state_digest == auth.digest(payload.state),
                    grants.c.challenge == challenge(payload.code_verifier),
                    grants.c.extension_id == payload.extension_id,
                    grants.c.access_digest.is_(None),
                    grants.c.expires_at > time.time(),
                )
                .values(challenge="")
                .returning(grants)
            ).first()
            if not grant:
                raise HTTPException(401, "Connection request expired or invalid.")
            return envelope(request, issue(conn, grant))

    def rotate(payload, request, disconnect):
        validate(payload, request)
        key = auth.digest(payload.refresh_token)
        with transaction() as conn:
            grant = conn.execute(
                update(grants)
                .where(
                    grants.c.digest
                    == select(refreshes.c.grant_id)
                    .where(refreshes.c.digest == key)
                    .scalar_subquery(),
                    grants.c.extension_id == payload.extension_id,
                    grants.c.expires_at > time.time(),
                )
                .values(challenge="")
                .returning(grants)
            ).first()
            if grant:
                claimed = conn.execute(
                    update(refreshes)
                    .where(refreshes.c.digest == key, refreshes.c.spent.is_(False))
                    .values(spent=True)
                ).rowcount
                if claimed and not disconnect:
                    return envelope(request, issue(conn, grant))
                # Commit revocation on reuse before returning an error.
                revoke_grant(conn, grant)
        if disconnect:
            return envelope(request, {"revoked": True})
        raise HTTPException(401, "Reconnect your account.")

    @app.post("/api/v1/browser/renew")
    def renew(payload: Refresh, request: Request):
        return rotate(payload, request, False)

    @app.post("/api/v1/browser/disconnect")
    def disconnect(payload: Refresh, request: Request):
        return rotate(payload, request, True)

    @app.get("/api/v1/browser/connections")
    def connections(request: Request):
        with transaction() as conn:
            active = conn.execute(
                select(grants.c.digest)
                .where(
                    grants.c.user_id == request.state.user["id"],
                    grants.c.access_digest.is_not(None),
                    grants.c.expires_at > time.time(),
                )
                .limit(1)
            ).first()
        return envelope(request, {"authorized": active is not None})

    @app.delete("/api/v1/browser/connections")
    def disconnect_all(request: Request):
        with transaction() as conn:
            revoke_all(conn, request.state.user["id"])
        return envelope(request, {"revoked": True})
