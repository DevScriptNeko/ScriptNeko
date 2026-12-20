"""Small read-only Kana client with bounded persistent cache and shared throttling.

Tests inject a transport and a request gate. This module never performs network
requests at import time and never obtains data from arbitrary caller URLs.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import threading
import time
import uuid
import warnings
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

import requests
from PIL import Image, UnidentifiedImageError

from .normalization import approved_image_url, normalize_bundle, parse_identifier


API_BASE = "https://api.vndb.org/kana"
VN_FIELDS = "title,alttitle,titles{lang,title,latin,official,main},olang,description,image{id,url,dims,thumbnail,sexual,violence,votecount}"
CHARACTER_FIELDS = "name,original,aliases,description,gender,sex,image{id,url,dims,sexual,violence,votecount},vns{id,role,spoiler,release.id}"
RELEASE_FIELDS = "title,languages{lang,title,main,mtl},platforms,engine,released,vns{id,rtype}"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_RECORDS = 5000
MAX_AGGREGATE_BYTES = 12 * 1024 * 1024


class KanaError(RuntimeError):
    """Sanitized error suitable for the plugin's localized error adapter."""

    def __init__(self, code: str, *, retryable: bool = False, status: int | None = None):
        super().__init__(f"VNDB: {code}")
        self.code, self.retryable, self.status = code, retryable, status


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


@dataclass(frozen=True)
class CachedImage:
    data: bytes
    content_type: str
    sha256: str
    width: int
    height: int
    source_url: str


Transport = Callable[[str, str, dict[str, Any] | None, float, int], HttpResponse]


def http_transport(method: str, url: str, payload: dict[str, Any] | None,
                   timeout: float, max_bytes: int) -> HttpResponse:
    """No redirects: even a previously approved image must not redirect to LAN."""
    response = None
    try:
        response = requests.request(method, url, json=payload, timeout=(5, timeout),
                                    allow_redirects=False, stream=True,
                                    headers={"User-Agent": "ScriptNeko-VNDB/1.0",
                                             "Accept": "application/json" if payload is not None else "image/*"})
        if response.status_code != 200:
            # Error bodies may be HTML or contain source descriptions. Never
            # expose or cache them; only status/headers are needed for retries.
            return HttpResponse(response.status_code, dict(response.headers), b"")
        length = response.headers.get("Content-Length", "")
        if length.isdigit() and int(length) > max_bytes:
            raise KanaError("response_too_large")
        chunks, total = [], 0
        for chunk in response.iter_content(65536):
            total += len(chunk)
            if total > max_bytes:
                raise KanaError("response_too_large")
            chunks.append(chunk)
        return HttpResponse(response.status_code, dict(response.headers), b"".join(chunks))
    except requests.RequestException:
        raise KanaError("network", retryable=True) from None
    finally:
        if response is not None:
            response.close()


class RequestBudget:
    """Process-wide conservative budget: below the documented request ceiling."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[float], None] = time.sleep,
                 interval: float = 2.0, requests_per_window: int = 180,
                 window: float = 300.0):
        if interval < 0 or requests_per_window < 1 or window <= 0:
            raise ValueError("Invalid VNDB request budget.")
        self.clock, self.sleeper = clock, sleeper
        self.interval, self.maximum, self.window = interval, requests_per_window, window
        self._requests: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            while True:
                now = self.clock()
                while self._requests and self._requests[0] <= now - self.window:
                    self._requests.popleft()
                delay = max(0.0, self._requests[-1] + self.interval - now) if self._requests else 0.0
                if len(self._requests) >= self.maximum:
                    delay = max(delay, self._requests[0] + self.window - now)
                if delay <= 0:
                    self._requests.append(now)
                    return
                self.sleeper(delay)


_REQUEST_BUDGET = RequestBudget()
_IMAGE_BUDGET = RequestBudget(interval=0.25, requests_per_window=40, window=10)
_FLIGHTS: dict[str, tuple[threading.Lock, int]] = {}
_FLIGHTS_LOCK = threading.Lock()
_CACHE_WRITE_LOCK = threading.Lock()


@contextmanager
def _singleflight(key: str):
    with _FLIGHTS_LOCK:
        lock, users = _FLIGHTS.get(key, (threading.Lock(), 0))
        _FLIGHTS[key] = lock, users + 1
    try:
        with lock:
            yield
    finally:
        with _FLIGHTS_LOCK:
            current, users = _FLIGHTS[key]
            if users == 1:
                del _FLIGHTS[key]
            else:
                _FLIGHTS[key] = current, users - 1


class KanaClient:
    """The cache is disposable plugin-owned state, never a second project DB."""

    def __init__(self, cache_dir: str | Path, *, transport: Transport | None = None,
                 clock: Callable[[], float] = time.time,
                 sleeper: Callable[[float], None] = time.sleep,
                 request_gate: RequestBudget | None = None,
                 ttl: float = 86400, image_ttl: float = 7 * 86400,
                 max_cache_bytes: int = 128 * 1024 * 1024,
                 max_cache_entries: int = 2048, retries: int = 2,
                 timeout: float = 20):
        if ttl <= 0 or image_ttl <= 0 or retries not in range(4) or timeout <= 0:
            raise ValueError("Invalid VNDB cache/client configuration.")
        if max_cache_bytes < MAX_IMAGE_BYTES * 2 or max_cache_entries < 4:
            raise ValueError("VNDB cache bounds are too small.")
        self.cache_dir = Path(cache_dir).resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.transport = transport or http_transport
        self.clock, self.sleeper = clock, sleeper
        self.gate = request_gate or _REQUEST_BUDGET
        self.image_gate = request_gate or _IMAGE_BUDGET
        self.ttl, self.image_ttl = ttl, image_ttl
        self.max_cache_bytes, self.max_cache_entries = max_cache_bytes, max_cache_entries
        self.retries, self.timeout = retries, timeout

    def _path(self, category: str, value: Any) -> Path:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return self.cache_dir / f"{category}-{hashlib.sha256(encoded).hexdigest()}.json"

    def _read(self, path: Path, ttl: float) -> dict[str, Any] | None:
        try:
            if path.stat().st_size > MAX_IMAGE_BYTES * 2:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("format") != 1
                    or type(data.get("created_at")) not in (int, float)
                    or not isinstance(data.get("generation"), str)
                    or not 0 <= self.clock() - data["created_at"] < ttl):
                return None
            return data
        except (OSError, ValueError):
            return None

    def _write(self, path: Path, payload: Any) -> dict[str, Any]:
        data = {"format": 1, "created_at": self.clock(), "generation": uuid.uuid4().hex, "payload": payload}
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_IMAGE_BYTES * 2:
            raise KanaError("response_too_large")
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        with _CACHE_WRITE_LOCK:
            try:
                with temporary.open("wb") as handle:
                    handle.write(encoded)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, path)
                self._prune(keep=path)
            finally:
                temporary.unlink(missing_ok=True)
        return data

    def _prune(self, *, keep: Path) -> None:
        files = []
        for path in self.cache_dir.glob("*.json"):
            try:
                stat = path.stat()
                files.append((stat.st_mtime_ns, path, stat.st_size))
            except OSError:
                continue
        total, count = sum(item[2] for item in files), len(files)
        for _, path, size in sorted(files):
            if count <= self.max_cache_entries and total <= self.max_cache_bytes:
                break
            if path == keep:
                continue
            try:
                path.unlink(missing_ok=True)
                count, total = count - 1, total - size
            except OSError:
                continue

    def _request(self, method: str, url: str, payload: dict[str, Any] | None,
                 maximum: int, *, api: bool = True) -> HttpResponse:
        for attempt in range(self.retries + 1):
            (self.gate if api else self.image_gate).wait()
            try:
                response = self.transport(method, url, payload, self.timeout, maximum)
            except KanaError as error:
                if not error.retryable or attempt >= self.retries:
                    raise
                self.sleeper(min(2 ** attempt, 8))
                continue
            if (not isinstance(response, HttpResponse) or not isinstance(response.body, bytes)
                    or type(response.status) is not int or not 100 <= response.status <= 599
                    or not isinstance(response.headers, Mapping)
                    or any(not isinstance(k, str) or not isinstance(v, str) for k, v in response.headers.items())):
                raise KanaError("invalid_transport")
            if len(response.body) > maximum:
                raise KanaError("response_too_large")
            if response.status == 200:
                return response
            retryable = response.status == 429 or 500 <= response.status <= 599
            if retryable and attempt < self.retries:
                headers = {key.lower(): value for key, value in response.headers.items()}
                try:
                    delay = float(headers.get("retry-after", ""))
                except (ValueError, TypeError):
                    delay = 2 ** attempt
                if not math.isfinite(delay):
                    delay = 2 ** attempt
                self.sleeper(min(max(delay, 1), 15))
                continue
            raise KanaError("rate_limit" if response.status == 429 else "http",
                            retryable=retryable, status=response.status)
        raise KanaError("network", retryable=True)

    @staticmethod
    def _validate_page(data: Any) -> dict[str, Any]:
        if (not isinstance(data, dict) or type(data.get("more")) is not bool
                or not isinstance(data.get("results"), list) or len(data["results"]) > 100
                or any(not isinstance(record, dict) for record in data["results"])):
            raise KanaError("invalid_response")
        return data

    def _query(self, endpoint: str, payload: dict[str, Any], *, refresh: bool) -> tuple[dict[str, Any], bool, float]:
        path = self._path(endpoint, payload)
        initial = self._read(path, self.ttl)
        with _singleflight(str(path)):
            cached = self._read(path, self.ttl)
            # Concurrent refreshes coalesce, but a later explicit refresh is
            # allowed to query again even while the TTL is still valid.
            if cached is not None and (not refresh or initial is None
                                       or cached["generation"] != initial["generation"]):
                try:
                    return self._validate_page(cached["payload"]), True, cached["created_at"]
                except (KeyError, KanaError):
                    pass
            response = self._request("POST", f"{API_BASE}/{endpoint}", payload, MAX_RESPONSE_BYTES)
            content_type = next((value for key, value in response.headers.items() if key.lower() == "content-type"), "")
            if content_type.split(";", 1)[0].strip().lower() != "application/json":
                raise KanaError("invalid_response")
            try:
                page = self._validate_page(json.loads(response.body))
            except (ValueError, UnicodeDecodeError):
                raise KanaError("invalid_response") from None
            written = self._write(path, page)
            return page, False, written["created_at"]

    def _records(self, endpoint: str, filters: list[Any], fields: str, *, refresh: bool) -> tuple[list[dict[str, Any]], bool, float]:
        records, seen = [], set()
        aggregate_bytes = 0
        last_id, all_cached, fetched_at = None, True, self.clock()
        for _ in range(MAX_RECORDS // 100):
            page_filter = filters if last_id is None else ["and", filters, ["id", ">", last_id]]
            page, cached, created = self._query(endpoint, {"filters": page_filter, "fields": fields,
                                                         "sort": "id", "results": 100}, refresh=refresh)
            all_cached = all_cached and cached
            fetched_at = min(fetched_at, created)
            aggregate_bytes += len(json.dumps(page, ensure_ascii=False).encode("utf-8"))
            if aggregate_bytes > MAX_AGGREGATE_BYTES:
                raise KanaError("response_too_large")
            for record in page["results"]:
                identifier = record.get("id")
                prefix = "c" if endpoint == "character" else "r"
                if not isinstance(identifier, str) or not re.fullmatch(rf"{prefix}[1-9][0-9]{{0,9}}", identifier):
                    raise KanaError("invalid_response")
                if identifier not in seen:
                    records.append(record)
                    seen.add(identifier)
            if not page["more"]:
                return records, all_cached, fetched_at
            if not page["results"]:
                raise KanaError("invalid_pagination")
            next_id = page["results"][-1]["id"]
            if last_id is not None and int(next_id[1:]) <= int(last_id[1:]):
                raise KanaError("invalid_pagination")
            last_id = next_id
        raise KanaError("too_many_results")

    def fetch_game(self, identifier: str, *, refresh: bool = False) -> dict[str, Any]:
        if type(refresh) is not bool:
            raise ValueError("VNDB refresh must be boolean.")
        vn_id = parse_identifier(identifier)
        vn_page, vn_cached, vn_created = self._query("vn", {"filters": ["id", "=", vn_id],
                                                          "fields": VN_FIELDS, "results": 1}, refresh=refresh)
        if not vn_page["results"]:
            raise KanaError("not_found")
        if len(vn_page["results"]) != 1 or vn_page["results"][0].get("id") != vn_id:
            raise KanaError("invalid_response")
        characters, char_cached, char_created = self._records("character", ["vn", "=", ["id", "=", vn_id]],
                                                             CHARACTER_FIELDS, refresh=refresh)
        releases, release_cached, release_created = self._records("release", ["vn", "=", ["id", "=", vn_id]],
                                                                RELEASE_FIELDS, refresh=refresh)
        return {"vn": vn_page["results"][0], "characters": characters, "releases": releases,
                "source_id": vn_id, "cached": vn_cached and char_cached and release_cached,
                "fetched_at": min(vn_created, char_created, release_created)}

    def lookup(self, identifier: str, *, release_id: str | None = None,
               include_spoilers: bool = True, include_aliases: bool = True,
               include_descriptions: bool = True, speaker_names=(),
               refresh: bool = False) -> dict[str, Any]:
        bundle = self.fetch_game(identifier, refresh=refresh)
        return normalize_bundle(bundle, release_id=release_id, include_spoilers=include_spoilers,
                                include_aliases=include_aliases, include_descriptions=include_descriptions,
                                speaker_names=speaker_names)

    @staticmethod
    def _decode_image(data: bytes, *, content_type: str, source_url: str) -> CachedImage:
        if content_type not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
            raise KanaError("invalid_image")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    expected = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}.get(image.format)
                    if (expected != content_type or image.width > 8192 or image.height > 8192
                            or image.width * image.height > MAX_IMAGE_PIXELS):
                        raise KanaError("invalid_image")
                    image.verify()
                    width, height = image.size
                # verify() checks structure; load() confirms bounded decoding.
                with Image.open(io.BytesIO(data)) as image:
                    image.load()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombWarning, Image.DecompressionBombError):
            raise KanaError("invalid_image") from None
        return CachedImage(data, content_type, hashlib.sha256(data).hexdigest(), width, height, source_url)

    def fetch_image(self, image_metadata: dict[str, Any], *, refresh: bool = False) -> CachedImage:
        """Download an explicitly selected Kana image, with a separate CDN cache."""
        if not isinstance(image_metadata, dict) or type(refresh) is not bool:
            raise ValueError("Expected VNDB image metadata.")
        url = approved_image_url(image_metadata.get("url"))
        path = self._path("image", url)
        initial = self._read(path, self.image_ttl)
        with _singleflight(str(path)):
            cached = self._read(path, self.image_ttl)
            if cached is not None and (not refresh or initial is None or cached["generation"] != initial["generation"]):
                try:
                    import base64
                    stored = cached["payload"]
                    data = base64.b64decode(stored["data"], validate=True)
                    if not data or len(data) > MAX_IMAGE_BYTES or hashlib.sha256(data).hexdigest() != stored["sha256"]:
                        raise ValueError("Invalid cached image.")
                    return self._decode_image(data, content_type=stored["content_type"], source_url=url)
                except (KeyError, ValueError, TypeError, KanaError):
                    pass
            response = self._request("GET", url, None, MAX_IMAGE_BYTES, api=False)
            content_type = next((value for key, value in response.headers.items() if key.lower() == "content-type"), "")
            content_type = content_type.split(";", 1)[0].strip().lower()
            image = self._decode_image(response.body, content_type=content_type, source_url=url)
            import base64
            self._write(path, {"data": base64.b64encode(image.data).decode("ascii"),
                               "content_type": image.content_type, "sha256": image.sha256})
            return image
