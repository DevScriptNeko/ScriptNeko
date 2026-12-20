"""Current guest authority shared by HTML, HTTP commands and live delivery.

Link secrets belong only to the exchange boundary. Browser grants carry a
generation, which is checked against current project metadata and its deadline.
"""

from hashlib import sha256
import hmac
import json
import math
import re
import time


GENERATION = re.compile(r"[a-f0-9]{32}\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
LINK_FIELDS = {"generation", "token_hash", "expires_at"}


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _generation(metadata):
    """Absent generation supports stored projects, never historical cookies."""
    value = metadata.get("_guest_policy_generation", "")
    if value == "" and "_guest_policy_generation" not in metadata:
        return value
    return value if isinstance(value, str) and GENERATION.fullmatch(value) else None


def link_record(metadata):
    """Return validity and a copy of the complete stored capability record."""
    if not isinstance(metadata, dict):
        return False, None
    if "_guest_link" not in metadata:
        return True, None
    record = metadata["_guest_link"]
    if not isinstance(record, dict) or set(record) != LINK_FIELDS:
        return False, None
    generation, token_hash, expires_at = (
        record["generation"], record["token_hash"], record["expires_at"]
    )
    if not isinstance(generation, str) or not GENERATION.fullmatch(generation):
        return False, None
    if token_hash is None:
        return (True, dict(record)) if expires_at is None else (False, None)
    if not isinstance(token_hash, str) or not DIGEST.fullmatch(token_hash):
        return False, None
    if not _finite_number(expires_at):
        return False, None
    return True, dict(record)


def _clock(now):
    value = time.time() if now is None else now
    return value if _finite_number(value) else None


def link_active(metadata, now=None):
    """A valid deadline is exclusive: the link is closed at expires_at."""
    valid, record = link_record(metadata)
    current = _clock(now)
    return bool(valid and _generation(metadata) is not None
                and record and record["token_hash"] is not None
                and current is not None and current < record["expires_at"])


def link_stamp(metadata):
    valid, record = link_record(metadata)
    if (not valid or _generation(metadata) is None
            or not record or record["token_hash"] is None):
        return ""
    return "link:" + record["generation"]


def password_stamp(project_id, metadata):
    if not isinstance(metadata, dict) or not isinstance(project_id, str) or not project_id:
        return ""
    encoded = metadata.get("guest_password_hash", "")
    generation = _generation(metadata)
    if not isinstance(encoded, str) or not encoded or generation is None:
        return ""
    try:
        return sha256(json.dumps(
            ["guest-password-v2", project_id, encoded, generation],
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
    except UnicodeError:
        return ""


def guest_authority(project_id, metadata, stamp, now=None):
    """Return the current authority mode; malformed policy always denies access."""
    if (not isinstance(metadata, dict) or not isinstance(project_id, str)
            or not project_id or not isinstance(stamp, str) or not stamp.isascii()
            or _generation(metadata) is None):
        return None
    valid, record = link_record(metadata)
    if not valid:
        return None
    if link_active(metadata, now) and hmac.compare_digest(stamp, link_stamp(metadata)):
        return "link"
    if metadata.get("allow_guest_edit") is not True:
        return None
    encoded = metadata.get("guest_password_hash", "")
    if not isinstance(encoded, str):
        return None
    if encoded:
        expected = password_stamp(project_id, metadata)
        return "password" if expected and hmac.compare_digest(stamp, expected) else None
    # An expired/stale capability must never turn into unrestricted open access.
    if record and record["token_hash"] is not None:
        return None
    return "open"
