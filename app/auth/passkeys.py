"""Passkeys (WebAuthn): signing in with them, and a user's own.

The challenge is signed rather than stored, as the sign-in page asks for one whenever it opens: it costs nothing until
it is used, and then it is spent, so that it works once.
"""

import json
import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.auth import signin, throttle, tokens
from app.core.config import get_settings
from app.identity import APP_NAME
from app.models import ApplicationUser, Passkey
from app.services import audit
from app.services.problems import Conflict, NotFound, NotSignedIn, Problem

logger = logging.getLogger(__name__)

LIFETIME = timedelta(minutes=5)
NAME_LENGTH = 60
_SIGN_IN = "sign-in"
_REFUSED = "The passkey was not accepted"

# What a malformed credential can raise from inside the library, besides its own exceptions.
_MALFORMED = (WebAuthnException, ValueError, KeyError, TypeError)


def _challenge(subject: str) -> tuple[str, bytes]:
    nonce = tokens.new_nonce()
    return tokens.sign("passkey", subject, LIFETIME, nonce), base64url_to_bytes(nonce)


def _spend_challenge(db: Session, challenge_id: str, subject: str) -> bytes | None:
    """The challenge's bytes, if it was made for this and not used before."""
    try:
        claims = tokens.read("passkey", challenge_id)
    except tokens.InvalidToken:
        return None
    fresh = tokens.spend(db, claims, "passkey challenge")
    db.commit()
    return base64url_to_bytes(claims.nonce) if fresh and claims.subject == subject else None


def _milliseconds() -> int:
    return int(LIFETIME.total_seconds() * 1000)


# ----- Signing in


def sign_in_options() -> dict[str, Any]:
    """What the browser needs to ask for a passkey: any of this site's, as no username has been given."""
    challenge_id, challenge = _challenge(_SIGN_IN)
    options = generate_authentication_options(
        rp_id=get_settings().passkey_rp_id, challenge=challenge, timeout=_milliseconds(),
        user_verification=UserVerificationRequirement.REQUIRED)
    return {"challenge_id": challenge_id, "options": json.loads(options_to_json(options))}


def check(db: Session, challenge_id: str, credential: dict[str, Any], address: str) -> ApplicationUser:
    """The user whose passkey this is, or one refusal for every reason."""
    key = ("ip", address)
    throttle.check(db, key)
    user = _verify(db, challenge_id, credential)
    if user is None:
        throttle.record_failure(db, key)
        logger.warning("passkey refused from %s", address)
        raise NotSignedIn(_REFUSED)
    throttle.clear(db, key)
    signin.signed_in(db, user, "passkey")
    return user


def _verify(db: Session, challenge_id: str, credential: dict[str, Any]) -> ApplicationUser | None:
    challenge = _spend_challenge(db, challenge_id, _SIGN_IN)
    if challenge is None:
        return None
    settings = get_settings()
    try:
        credential_id = base64url_to_bytes(credential["rawId"])
        # Locked, so that two sign-ins at once cannot both pass with the same counter.
        passkey = db.scalar(select(Passkey).where(Passkey.credential_id == credential_id).with_for_update())
        if passkey is None:
            return None
        verified = verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=settings.passkey_rp_id,
            expected_origin=settings.app_origins, credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count, require_user_verification=True)
        user = db.get_one(ApplicationUser, passkey.user_id)
        handle = credential["response"].get("userHandle")
        if not user.is_active or (handle and base64url_to_bytes(handle) != user.guid.bytes):
            return None
    except _MALFORMED:
        return None
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = tokens.now()
    return user


# ----- A user's own


def list_own(db: Session, user: ApplicationUser) -> list[Passkey]:
    return list(db.scalars(select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.created_at)))


def creation_options(db: Session, user: ApplicationUser, password: str, address: str) -> dict[str, Any]:
    """What the browser needs to make a passkey.

    It takes the password, so that a session left open cannot be turned into a lasting way in.
    """
    signin.confirm_password(db, user, password, address)
    db.commit()
    challenge_id, challenge = _challenge(str(user.guid))
    options = generate_registration_options(
        rp_id=get_settings().passkey_rp_id, rp_name=APP_NAME, user_id=user.guid.bytes, user_name=user.username,
        challenge=challenge, timeout=_milliseconds(),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=passkey.credential_id) for passkey in list_own(db, user)])
    return {"challenge_id": challenge_id, "options": json.loads(options_to_json(options))}


def add(db: Session, user: ApplicationUser, challenge_id: str, name: str, credential: dict[str, Any]) -> Passkey:
    challenge = _spend_challenge(db, challenge_id, str(user.guid))
    if challenge is None:
        raise Problem("That took too long. Please try again")
    settings = get_settings()
    try:
        verified = verify_registration_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=settings.passkey_rp_id,
            expected_origin=settings.app_origins, require_user_verification=True)
    except _MALFORMED as error:
        raise Problem(_REFUSED) from error
    passkey = Passkey(user_id=user.id, credential_id=verified.credential_id, public_key=verified.credential_public_key,
                      sign_count=verified.sign_count, name=name)
    db.add(passkey)
    audit.record(db, user, "add passkey", "application_user", user.id, name)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise Conflict("This passkey has been added already") from error
    db.refresh(passkey)
    return passkey


def remove(db: Session, user: ApplicationUser, passkey_id: uuid.UUID) -> None:
    passkey = db.scalar(select(Passkey).where(Passkey.id == passkey_id, Passkey.user_id == user.id))
    if passkey is None:
        raise NotFound("There is no such passkey")
    audit.record(db, user, "remove passkey", "application_user", user.id, passkey.name)
    db.delete(passkey)
    db.commit()
