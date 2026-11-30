from functools import lru_cache
from fastapi import Depends, Header, HTTPException, status
import jwt
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import UserAccount
from app.schemas import ActorContext


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url)


def decode_keycloak_bearer_token(token: str) -> dict:
    settings = get_settings()
    jwks_url = (
        f"{settings.keycloak_internal_url}/realms/{settings.keycloak_realm}/protocol/openid-connect/certs"
    )
    try:
        signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            options={"verify_aud": False},
        )
        return claims
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Keycloak OIDC Bearer token: {exc}",
        ) from exc


def get_optional_actor(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_demo_user: str | None = Header(default=None),
) -> ActorContext | None:
    """
    Authenticates callers via Keycloak OIDC JWT Bearer token (primary D4I path).
    When `enable_demo_persona_headers` is enabled in local PoC mode, also resolves
    `X-Demo-User: <username>` against the seeded `user_accounts` table (which mirrors
    the Keycloak realm accounts 1:1) for rapid walkthrough persona switching.
    """
    settings = get_settings()

    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        claims = decode_keycloak_bearer_token(raw_token)
        username = claims.get("preferred_username") or claims.get("sub", "")
        db_user = db.scalar(select(UserAccount).where(UserAccount.username == username))
        realm_roles = claims.get("realm_access", {}).get("roles", [])
        if db_user:
            merged_roles = sorted(set(db_user.roles or []) | set(r for r in realm_roles if not r.startswith("default-")))
            return ActorContext(
                user_id=db_user.id,
                username=db_user.username,
                display_name=db_user.display_name,
                email=db_user.email,
                organization=db_user.organization,
                research_group=db_user.research_group,
                community_id=db_user.community_id,
                roles=merged_roles,
                auth_source="keycloak_oidc_jwt",
            )
        return ActorContext(
            user_id=claims.get("sub", username),
            username=username,
            display_name=claims.get("name") or username,
            email=claims.get("email", ""),
            organization=claims.get("organization", ""),
            research_group=claims.get("research_group"),
            community_id=claims.get("community_id"),
            roles=[r for r in realm_roles if not r.startswith("default-")],
            auth_source="keycloak_oidc_jwt",
        )

    if x_demo_user and settings.enable_demo_persona_headers:
        db_user = db.scalar(select(UserAccount).where(UserAccount.username == x_demo_user.strip()))
        if not db_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Unknown persona '{x_demo_user}'.",
            )
        return ActorContext(
            user_id=db_user.id,
            username=db_user.username,
            display_name=db_user.display_name,
            email=db_user.email,
            organization=db_user.organization,
            research_group=db_user.research_group,
            community_id=db_user.community_id,
            roles=list(db_user.roles or []),
            auth_source="keycloak_mirrored_persona",
        )

    return None


def require_actor(actor: ActorContext | None = Depends(get_optional_actor)) -> ActorContext:
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required (Keycloak OIDC Bearer token).",
        )
    return actor
