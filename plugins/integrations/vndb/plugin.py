"""VNDB-specific orchestration using only public, scoped host SDK services."""
import base64
from functools import wraps
from pathlib import Path

from scriptneko.sdk import PluginError
from .kana_client import KanaClient, KanaError
from .normalization import InvalidKanaData, mapping_proposals, suggested_translation_prompt
from .import_plan import Reviews, source_snapshot


def object_fields(value, fields, *, required=()):
    if not isinstance(value, dict) or set(value) - set(fields) or not set(required) <= set(value):
        raise PluginError("Unsupported VNDB action fields", code="input")


def flags(data, names):
    for name in names:
        if name in data and type(data[name]) is not bool:
            raise PluginError("VNDB options must be boolean", code="input")


def safe_action(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except KanaError as error:
            raise PluginError("VNDB request failed", retryable=error.retryable,
                              code="vndb_" + error.code) from None
        except (ValueError, InvalidKanaData):
            raise PluginError("VNDB data or selection is invalid", code="vndb_invalid") from None
        except OSError:
            raise PluginError("VNDB cache is unavailable", code="vndb_cache") from None
    return call


def setup(context):
    if context.data_dir is None:
        raise PluginError("VNDB requires persistent plugin data", code="context")
    client = KanaClient(Path(context.data_dir) / "cache")
    reviews = Reviews(Path(context.data_dir) / "reviews")
    host = context.host

    @safe_action
    def state(actor, data, settings):
        object_fields(data, ())
        return host.enrichment.read()

    @safe_action
    def lookup(actor, data, settings):
        object_fields(data, ("identifier", "release_id", "include_spoilers", "include_aliases",
                             "include_descriptions", "refresh"), required=("identifier",))
        flags(data, ("include_spoilers", "include_aliases", "include_descriptions", "refresh"))
        result = client.lookup(data["identifier"], release_id=data.get("release_id"),
                               include_spoilers=data.get("include_spoilers", True),
                               include_aliases=data.get("include_aliases", True),
                               include_descriptions=data.get("include_descriptions", True),
                               refresh=data.get("refresh", False))
        result["suggested_prompt"] = suggested_translation_prompt(result["game"])
        result["lookup_id"] = reviews.save(host.invocation, result)
        return result

    @safe_action
    def prepare(actor, data, settings):
        object_fields(data, ("lookup_id",), required=("lookup_id",))
        current = host.enrichment.read()
        result = reviews.read(host.invocation, data["lookup_id"])
        result["lookup_id"] = data["lookup_id"]
        result["mapping"] = mapping_proposals(result["characters"],
                                             [row["speaker"] for row in current["speakers"]])
        return result

    @safe_action
    def image(actor, data, settings):
        object_fields(data, ("lookup_id", "source_id"), required=("lookup_id", "source_id"))
        result = reviews.read(host.invocation, data["lookup_id"])
        if data["source_id"] == "cover":
            metadata = result["game"]["cover"]
        else:
            record = next((row for row in result["characters"] if row["source_id"] == data["source_id"]), None)
            metadata = record["image"] if record else None
        if metadata is None:
            raise PluginError("VNDB image not found", code="not_found")
        cached = client.fetch_image(metadata)
        thumbnail = host.enrichment.image_thumbnail(cached.data, 'cover' if data['source_id'] == 'cover' else 'portrait')
        return dict(success=True, mime=thumbnail['mime'], sha256=thumbnail['sha256'],
                    data=base64.b64encode(thumbnail['data']).decode("ascii"))

    @safe_action
    def preview(actor, data, settings):
        object_fields(data, ("lookup_id", "include_cover", "include_portraits", "include_story_context",
                             "glossary_names", "characters", "replace"), required=("lookup_id", "characters"))
        flags(data, ("include_cover", "include_portraits", "include_story_context", "glossary_names"))
        current = host.enrichment.read()
        result = reviews.read(host.invocation, data["lookup_id"])
        rows = data["characters"]
        if not isinstance(rows, list) or len(rows) > 500:
            raise PluginError("Choose valid VNDB characters", code="input")
        source_rows = {row["source_id"]: row for row in result["characters"]}
        selected, portraits, seen, asset_bytes = [], [], set(), 0

        def fetch_asset(metadata):
            nonlocal asset_bytes
            cached = client.fetch_image(metadata)
            asset_bytes += len(cached.data)
            if asset_bytes > 32 * 1024 * 1024:
                raise PluginError("Selected VNDB images exceed 32 MiB", code="too_large")
            return cached
        real_speakers = {row["speaker"] for row in current["speakers"]}
        for row in rows:
            object_fields(row, ("source_id", "selected", "speakers", "target_id", "name", "gender",
                                "desc", "aliases", "portrait", "selected_fields"), required=("source_id", "selected", "speakers"))
            flags(row, ("selected", "portrait"))
            identity = row["source_id"]
            if not isinstance(identity, str) or identity in seen or identity not in source_rows:
                raise PluginError("Unknown or duplicate VNDB character", code="input")
            seen.add(identity)
            if not row["selected"]:
                continue
            source = source_rows[identity]
            speakers = row["speakers"]
            if not isinstance(speakers, list) or any(not isinstance(name, str) or name not in real_speakers for name in speakers):
                raise PluginError("Select source speakers from this project", code="input")
            selected.append(dict(source_id=identity, target_id=row.get("target_id"),
                                 name=row.get("name", source["name"]), gender=row.get("gender", source["gender_hint"]),
                                 desc=row.get("desc", source["description"]), aliases=row.get("aliases", source["aliases"]),
                                 speakers=speakers))
            selected[-1]["selected_fields"] = row.get("selected_fields", ["name", "speakers"] +
                [field for field in ("gender", "desc", "aliases") if field in row])
            fields = selected[-1]["selected_fields"]
            if (not isinstance(fields, list) or any(not isinstance(field, str) for field in fields)
                    or len(set(fields)) != len(fields) or set(fields) - {"name", "gender", "desc", "aliases", "speakers"}):
                raise PluginError("Choose valid character fields", code="input")
        # Validate the complete selection before spending any image requests.
        for row in rows:
            source = source_rows[row["source_id"]]
            if row["selected"] and data.get("include_portraits", False) and row.get("portrait", True) and source["image"]:
                cached = fetch_asset(source["image"])
                portraits.append(dict(source_id=row["source_id"], data=cached.data, source_url=cached.source_url))
        proposal = dict(source=source_snapshot(result), characters=selected)
        if "replace" in data:
            proposal["replace"] = data["replace"]
        if data.get("include_cover", False) and result["game"]["cover"]:
            cached = fetch_asset(result["game"]["cover"])
            proposal["cover"] = dict(data=cached.data, source_url=cached.source_url)
        if portraits:
            proposal["portraits"] = portraits
        if data.get("include_story_context", False):
            proposal["story_context"] = result["game"]["description"]
        if data.get("glossary_names", False):
            proposal["glossary"] = [dict(term=source_rows[row["source_id"]]["original_name"] or row["name"],
                                         translation=row["name"], notes=source_rows[row["source_id"]]["source_url"])
                                    for row in selected]
        return host.enrichment.preview(proposal)

    @safe_action
    def apply(actor, data, settings):
        object_fields(data, ("preview_id", "operation_id"), required=("preview_id", "operation_id"))
        return host.enrichment.apply(data["preview_id"], data["operation_id"])

    def scoped(callback):
        @wraps(callback)
        def invoke(*args, **kwargs):
            if host is None:
                raise PluginError("VNDB actions require host services", code="context")
            return callback(*args, **kwargs)
        return invoke

    for name, callback in (("state", state), ("lookup", lookup), ("image", image), ("prepare", prepare),
                           ("preview", preview), ("apply", apply)):
        context.register_action(name, scoped(callback))
