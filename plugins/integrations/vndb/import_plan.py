"""Bounded, actor-scoped source snapshots usable before a project exists."""
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import RLock
import time
from uuid import uuid4

from scriptneko.sdk import PluginError

MAX_REVIEW_BYTES = 4 * 1024 * 1024
MAX_REVIEWS = 32
REVIEW_TTL = 3600


class Reviews:
    def __init__(self, root, *, clock=time.time):
        self.root, self.clock, self.lock = Path(root), clock, RLock()

    def save(self, invocation, result):
        record = dict(actor_id=invocation.actor_id,
                      expires_at=self.clock() + REVIEW_TTL, result=result)
        raw = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
        if len(raw) > MAX_REVIEW_BYTES:
            raise PluginError("VNDB review is too large", code="too_large")
        identity = uuid4().hex
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True)
            paths = sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime)
            for path in paths[:max(0, len(paths) - MAX_REVIEWS + 1)]:
                path.unlink(missing_ok=True)
            temporary = self.root / (identity + ".tmp")
            try:
                temporary.write_bytes(raw)
                temporary.replace(self.root / (identity + ".json"))
            finally:
                temporary.unlink(missing_ok=True)
        return identity

    def read(self, invocation, identity):
        if not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{32}", identity):
            raise PluginError("Look up the game before reviewing an import", code="review_expired")
        with self.lock:
            path = self.root / (identity + ".json")
            try:
                if path.stat().st_size > MAX_REVIEW_BYTES:
                    raise ValueError()
                record = json.loads(path.read_bytes())
            except (OSError, ValueError, TypeError):
                raise PluginError("VNDB review expired; look up the game again", code="review_expired") from None
        if (not isinstance(record, dict)
                or set(record) != {"actor_id", "expires_at", "result"}
                or record.get("actor_id") != invocation.actor_id
                or type(record.get("expires_at")) not in (int, float)
                or not math.isfinite(record["expires_at"]) or record["expires_at"] <= self.clock()
                or not isinstance(record.get("result"), dict)):
            raise PluginError("VNDB review expired; look up the game again", code="review_expired")
        return deepcopy(record["result"])


def source_snapshot(result):
    source = dict(result["source"], label=result["game"]["title"])
    source["snapshot_sha256"] = sha256(json.dumps(
        {key: value for key, value in result.items()
         if key not in {"cache", "lookup_id", "mapping", "suggested_prompt"}},
        sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return source
