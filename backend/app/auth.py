import base64
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ApiToken, User
from app.schemas import TokenData
from app.services.keyring import parse_keyring

API_TOKEN_PREFIX = "sfd_"
ALLOWED_API_SCOPES = (
    "backups:read",
    "backups:write",
    "profiles:read",
    "profiles:write",
    "restores:write",
    "audit:read",
    "metrics:read",
)

logger = logging.getLogger(__name__)

_ENCRYPTED_PREFIX = "enc:"
_ENCRYPTED_V2_PREFIX = "enc2:"
_warned_derived_key = False
_warned_legacy_base64 = False

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def _get_fernet() -> Fernet:
    """Return the active primary Fernet instance."""
    global _warned_derived_key

    primary_id, primary_key, _, rotation_enabled = parse_keyring()
    if not rotation_enabled and primary_id == "dev" and not _warned_derived_key:
        logger.warning(
            "ENCRYPTION_KEY is not set; deriving credential encryption key from SECRET_KEY. "
            "Set a dedicated ENCRYPTION_KEY in production."
        )
        _warned_derived_key = True

    return Fernet(primary_key.encode("utf-8"))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_user_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username).first()


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()


def hash_api_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_api_token() -> tuple[str, str, str]:
    """Generate a high-entropy API token. Returns (plaintext, display_prefix, sha256_hash)."""
    secret = secrets.token_urlsafe(32)
    full = f"{API_TOKEN_PREFIX}{secret}"
    prefix = full[:12]
    return full, prefix, hash_api_token(full)


async def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if token.startswith(API_TOKEN_PREFIX):
        digest = hash_api_token(token)
        api_token = (
            db.query(ApiToken)
            .filter(ApiToken.token_hash == digest, ApiToken.revoked_at.is_(None))
            .first()
        )
        if api_token is None:
            raise credentials_exception
        if api_token.expires_at is not None:
            exp = api_token.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < datetime.now(timezone.utc):
                raise credentials_exception
        user = db.query(User).filter(User.id == api_token.user_id).first()
        if user is None:
            raise credentials_exception
        api_token.last_used_at = datetime.now(timezone.utc)
        db.commit()
        scopes = {s.strip() for s in (api_token.scopes or "").split(",") if s.strip()}
        request.state.api_token_scopes = scopes
        request.state.api_token_id = api_token.id
        return user

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: Optional[str] = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_data = TokenData(username=username)
    except jwt.InvalidTokenError:
        raise credentials_exception

    user = get_user_by_username(db, username=token_data.username)
    if user is None:
        raise credentials_exception
    request.state.api_token_scopes = None
    request.state.api_token_id = None
    return user


def enforce_scope(request: Request, required_scope: str) -> None:
    """Allow full access for JWT sessions; enforce scopes when authenticated via API token."""
    scopes = getattr(request.state, "api_token_scopes", None)
    if scopes is None:
        return
    if "*" in scopes or required_scope in scopes:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"API token is missing required scope: '{required_scope}'",
    )


def encrypt_password(password: str) -> str:
    """Encrypt a credential with the active primary Fernet key (enc2:<kid>: when keyring is active)."""
    primary_id, primary_key, _, rotation_enabled = parse_keyring()
    token = Fernet(primary_key.encode("utf-8")).encrypt(password.encode("utf-8")).decode("utf-8")
    if rotation_enabled:
        return f"{_ENCRYPTED_V2_PREFIX}{primary_id}:{token}"
    return f"{_ENCRYPTED_PREFIX}{token}"


def needs_reencrypt(encrypted: Optional[str]) -> bool:
    """Return True if a stored credential is not yet encrypted with the active primary key."""
    if not encrypted:
        return False
    primary_id, _, _, rotation_enabled = parse_keyring()
    if rotation_enabled:
        return not encrypted.startswith(f"{_ENCRYPTED_V2_PREFIX}{primary_id}:")
    return not encrypted.startswith(_ENCRYPTED_PREFIX)


def decrypt_password(encrypted: str) -> str:
    """Decrypt enc2:<kid>:token, legacy enc:token (trying all keyring keys), or legacy Base64 rows."""
    global _warned_legacy_base64

    _, _, all_keys, _ = parse_keyring()

    if encrypted.startswith(_ENCRYPTED_V2_PREFIX):
        rest = encrypted[len(_ENCRYPTED_V2_PREFIX):]
        if ":" not in rest:
            raise ValueError("Malformed enc2 credential payload.")
        key_id, raw_token = rest.split(":", 1)
        if key_id in all_keys:
            try:
                return Fernet(all_keys[key_id].encode("utf-8")).decrypt(raw_token.encode("utf-8")).decode("utf-8")
            except InvalidToken as exc:
                raise ValueError(f"Failed to decrypt credential with key '{key_id}'.") from exc
        raise ValueError(f"Unknown encryption key id '{key_id}'. Add it to ENCRYPTION_KEYS.")

    if encrypted.startswith(_ENCRYPTED_PREFIX):
        token = encrypted[len(_ENCRYPTED_PREFIX):].encode("utf-8")
        for key_val in all_keys.values():
            try:
                return Fernet(key_val.encode("utf-8")).decrypt(token).decode("utf-8")
            except InvalidToken:
                continue
        raise ValueError("Failed to decrypt stored credential. Check ENCRYPTION_KEY / ENCRYPTION_KEYS.")

    if not _warned_legacy_base64:
        logger.warning(
            "Encountered legacy base64-encoded credential. Re-save the backup profile to upgrade to Fernet encryption."
        )
        _warned_legacy_base64 = True

    return base64.b64decode(encrypted.encode("utf-8")).decode("utf-8")
