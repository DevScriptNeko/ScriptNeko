"""Public project notes with current guest/member access and conditional admin writes."""

from hashlib import sha256
import json
import re

from scriptneko.languages import LanguagePair
from .edits import Actor, EditError

MAX_TEXT = 1_000_000


def valid_text(value):
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def snapshot(project):
    text = project.metadata.get("info_text") or ""
    if not valid_text(text):
        raise EditError("invalid", "Stored project info must be Unicode text")
    pair = LanguagePair.from_metadata(project.metadata)
    revision = sha256(
        json.dumps([project.id, text], ensure_ascii=True).encode()
    ).hexdigest()
    return {
        "success": True,
        "project_id": project.id,
        "info_text": text,
        "revision": revision,
        "source_locale": pair.source,
        "target_locale": pair.target,
        "prompt_mode": project.metadata.get("prompt_mode", "default"),
    }


class ProjectInfo:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def authorize(work, actor, identity, *, write=False, module='notes'):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None
            and (
                type(actor.user_id) is not int or not 0 < actor.user_id <= (1 << 63) - 1
            )
        ):
            raise EditError("invalid", "Valid actor required")
        if (
            not all(
                valid_text(value)
                for value in (identity, actor.guest_key, actor.guest_stamp)
            )
            or not identity
        ):
            raise EditError("invalid", "Project and guest identity must be text")
        policy = work.access.authorize(actor, identity, "editor", module=module)
        if write and not policy["admin"]:
            raise EditError("forbidden", "Administrator required")
        return work.projects.get(identity)

    def read(self, actor, identity):
        with self.work() as work:
            return snapshot(self.authorize(work, actor, identity))

    def update(self, actor, identity, values):
        if (
            not isinstance(values, dict)
            or set(values) != {"info_text", "revision"}
            or not valid_text(values.get("info_text"))
            or len(values["info_text"]) > MAX_TEXT
            or not isinstance(values.get("revision"), str)
            or not re.fullmatch("[a-f0-9]{64}", values["revision"])
        ):
            raise EditError(
                "invalid",
                "info_text up to 1000000 Unicode characters and revision required",
            )
        text = values["info_text"].strip()
        with self.work(write=True) as work:
            project = self.authorize(work, actor, identity, write=True)
            before = snapshot(project)
            # Setting the same desired value is idempotent, including an uncertain retry.
            if text == before["info_text"]:
                return before
            if values["revision"] != before["revision"]:
                raise EditError(
                    "conflict", "Project info changed; reload it before saving again"
                )
            result = work.projects.patch(identity, {"info_text": text})
            work.commit()
            return snapshot(result)
