"""Explicit offline demo: three fictional chat contacts and 100 notifications.

The default is a read-only preview. --apply requires the server to be stopped.
Account/password, project access, chat commands and notification targets use the
application's existing services/repositories. No credential is saved or printed.
"""

import argparse
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
from scriptneko.adapters.persistence.chat import ChatWork
from scriptneko.adapters.persistence.notifications import NotificationsRepository
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.persistence.tasks import TasksWork
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.settings import DataPaths
from scriptneko.services.accounts import AccountsService
from scriptneko.services.chat import Chat
from scriptneko.services.edits import Actor
from scriptneko.services.projects import ProjectsService
from werkzeug.security import generate_password_hash

DEMO_CONTACTS = (
    ("demo_aya", "Cześć! To fikcyjne konto Aya do testu małego okna czatu. Możesz otworzyć też rozmowy z Ren i Miką."),
    ("demo_ren", "Hej! To fikcyjne konto Ren. Ta rozmowa służy do sprawdzenia kilku niezależnych okien czatu."),
    ("demo_mika", "Witaj! To fikcyjne konto Mika. Wiadomość testowa: spróbuj zminimalizować jedno okno i odpisać w drugim."),
)
NOTIFICATION_COUNT = 100


@contextmanager
def read_connection(database):
    """Never create or migrate an installation during a preview."""
    if not database.is_file():
        raise ValueError("An existing ScriptNeko database is required")
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


def atomic_manifest(path, value):
    if path.is_symlink() or path.is_junction():
        raise ValueError("Demo manifest cannot be a link")
    temporary = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def notification_marker(batch, ordinal):
    return f"[DEMO {batch} {ordinal:03d}/{NOTIFICATION_COUNT}]"


def plan(paths, project_id, recipient, task_id=None):
    with read_connection(paths.database) as connection:
        actor = connection.execute(
            "SELECT id,username,role,is_active FROM translator_users WHERE username=?",
            (recipient,),
        ).fetchone()
        if not actor or not actor["is_active"] or actor["role"] != "admin":
            raise ValueError("The recipient must be an existing active administrator")
        project = connection.execute(
            "SELECT id,metadata FROM projects WHERE id=? AND metadata IS NOT NULL", (project_id,)
        ).fetchone()
        if not project:
            raise ValueError("An existing active project is required")
        if not json.loads(project["metadata"]).get("allow_chat", True):
            raise ValueError("Enable chat for this project before seeding demo contacts")
        batch = sha256(f"scriptneko-demo-v1:{project_id}:{actor['id']}".encode()).hexdigest()[:16]
        manifest_path = paths.root / f"demo-collaboration-{batch}.json"
        if manifest_path.is_symlink() or manifest_path.is_junction():
            raise ValueError("Demo manifest cannot be a link")
        state = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else None
        if state is not None:
            if not isinstance(state, dict):
                raise ValueError("Invalid demo manifest")
            if (state.get("version"), state.get("batch"), state.get("project_id"), state.get("recipient_id")) != (1, batch, project_id, actor["id"]):
                raise ValueError("Demo manifest does not belong to this recipient/project")
            if set(state.get("accounts", {})) != {name for name, _ in DEMO_CONTACTS}:
                raise ValueError("Demo manifest has an unexpected account plan")
            if any(value is not None and (type(value) is not int or value < 1) for value in state["accounts"].values()):
                raise ValueError("Demo manifest contains invalid account identities")
            if task_id is not None and task_id != state.get("task_id"):
                raise ValueError("A resumed demo must keep its original task target")
            task_id = state.get("task_id")
        task = connection.execute(
            "SELECT id FROM translator_tasks WHERE project_id=?" + (" AND id=?" if task_id is not None else "") + " ORDER BY id LIMIT 1",
            (project_id, task_id) if task_id is not None else (project_id,),
        ).fetchone()
        if not task:
            raise ValueError("An existing task is required as the notification target; no task will be created")
        planned_accounts = []
        for username, _ in DEMO_CONTACTS:
            existing = connection.execute(
                "SELECT id,username,role,is_active,created_by FROM translator_users WHERE username=?", (username,)
            ).fetchone()
            if existing:
                if not state:
                    raise ValueError(f"Reserved demo username already exists: {username}; no existing account will be reused")
                intended_id = state["accounts"][username]
                if (intended_id is not None and intended_id != existing["id"]) or existing["created_by"] != actor["id"] or existing["role"] != "translator" or not existing["is_active"]:
                    raise ValueError(f"Demo account ownership/active state differs: {username}")
                extra_access = connection.execute(
                    "SELECT 1 FROM translator_project_access WHERE user_id=? AND project_id!=? LIMIT 1", (existing["id"], project_id)
                ).fetchone()
                if extra_access:
                    raise ValueError(f"Demo account has unrelated project access: {username}")
            elif state and state["accounts"][username] is not None:
                raise ValueError(f"A recorded demo account has been removed: {username}")
            planned_accounts.append(dict(username=username, id=existing["id"] if existing else None, action="reuse_demo" if existing else "create"))
        summary = NotificationsRepository(connection).summary(dict(actor))
        prefix = f"[DEMO {batch} "
        seeded = connection.execute(
            "SELECT COUNT(*) AS total,COALESCE(SUM(is_read=0),0) AS unread FROM translator_editor_notifications WHERE user_id=? AND project_id=? AND instr(message,?)>0",
            (actor["id"], project_id, prefix),
        ).fetchone()
        return dict(
            version=1, batch=batch, project_id=project_id, recipient_id=actor["id"], recipient=actor["username"],
            task_id=task["id"], accounts=planned_accounts, manifest=str(manifest_path),
            notifications=dict(planned=NOTIFICATION_COUNT, existing_demo=seeded["total"], existing_demo_unread=seeded["unread"], current_unread=summary["unread"]),
            chat_messages_planned=len(DEMO_CONTACTS),
        )


def _apply(paths, preview):
    """Caller owns the installation lease for all mutations and manifest recovery."""
    manifest_path = Path(preview["manifest"])
    state = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else dict(
        version=1, batch=preview["batch"], project_id=preview["project_id"], recipient_id=preview["recipient_id"],
        task_id=preview["task_id"], accounts={name: None for name, _ in DEMO_CONTACTS}, messages={}, notification_ids=[],
    )
    # Publish the intended names before creating accounts, so interrupted account
    # commits can be recovered only within this explicit, exclusive demo batch.
    atomic_manifest(manifest_path, state)
    accounts = AccountsService(partial(AccountsUnitOfWork, paths.database), generate_password_hash)
    projects = ProjectsService(partial(ProjectsUnitOfWork, paths.database))
    # The installation is offline. No sessions can receive these events; normal
    # contacts/thread/unread reads recover the committed messages after startup.
    chat = Chat(partial(ChatWork, paths.database), lambda *args, **kwargs: None, lambda _: False, lambda _: None)
    for planned, (username, message) in zip(preview["accounts"], DEMO_CONTACTS, strict=True):
        user_id = planned["id"]
        if user_id is None:
            user_id = accounts.create(preview["recipient_id"], username, secrets.token_urlsafe(48), "translator")["id"]
        state["accounts"][username] = user_id
        atomic_manifest(manifest_path, state)
        projects.assign(preview["recipient_id"], preview["project_id"], user_id, roles=[])
        operation = "demo-chat-" + sha256(f"{preview['batch']}:{username}".encode()).hexdigest()
        result = chat.mutate(Actor(user_id), preview["project_id"], "send", dict(
            body=f"[WIADOMOŚĆ TESTOWA] {message}", operation_id=operation,
        ), preview["recipient_id"], "user")
        state["messages"][username] = result["message"]["id"]
        atomic_manifest(manifest_path, state)

    inserted = 0
    with TasksWork(paths.database, write=True) as work:
        repo = work.tasks
        repo.authorize(Actor(preview["recipient_id"]), preview["project_id"])
        task = repo.get(preview["project_id"], preview["task_id"])
        if task is None:
            raise ValueError("Demo notification task is no longer available")
        user_ids = list(state["accounts"].values())
        existing = list(work.connection.execute(
            "SELECT id,message,from_user_id FROM translator_editor_notifications WHERE user_id=? AND project_id=? AND instr(message,?)>0",
            (preview["recipient_id"], preview["project_id"], f"[DEMO {preview['batch']} "),
        ))
        found = {}
        for row in existing:
            ordinals = [ordinal for ordinal in range(1, NOTIFICATION_COUNT + 1) if notification_marker(preview["batch"], ordinal) in row["message"]]
            if len(ordinals) != 1 or ordinals[0] in found or row["from_user_id"] != user_ids[(ordinals[0] - 1) % len(user_ids)]:
                raise ValueError("Existing demo notifications contain an unexpected duplicate or sender")
            found[ordinals[0]] = row["id"]
        for ordinal in range(1, NOTIFICATION_COUNT + 1):
            if ordinal not in found:
                marker = notification_marker(preview["batch"], ordinal)
                repo.notify_mention(preview["recipient_id"], task, user_ids[(ordinal - 1) % len(user_ids)],
                    f"{marker} Test interfejsu powiadomień. To fikcyjne powiadomienie; nie wymaga żadnego działania.")
                inserted += 1
        work.commit()
    with read_connection(paths.database) as connection:
        state["notification_ids"] = [row["id"] for row in connection.execute(
            "SELECT id FROM translator_editor_notifications WHERE user_id=? AND project_id=? AND instr(message,?)>0 ORDER BY id",
            (preview["recipient_id"], preview["project_id"], f"[DEMO {preview['batch']} "),
        )]
        for username, message_id in state["messages"].items():
            actual = connection.execute(
                "SELECT from_user_id,to_user_id FROM translator_chat_messages WHERE id=?", (message_id,)
            ).fetchone()
            if not actual or tuple(actual) != (state["accounts"][username], preview["recipient_id"]):
                raise ValueError("A recorded demo chat message is no longer available")
    if len(state["notification_ids"]) != NOTIFICATION_COUNT:
        raise ValueError("Demo batch must contain exactly 100 notifications")
    atomic_manifest(manifest_path, state)
    report = plan(paths, preview["project_id"], preview["recipient"], preview["task_id"])
    return report | dict(applied=True, notifications_inserted=inserted, chat_message_ids=state["messages"])


def seed_demo(data_dir, project_id, recipient, *, apply=False, task_id=None):
    paths = DataPaths.select(data_dir, environ={})
    if not apply:
        return plan(paths, project_id, recipient, task_id) | dict(applied=False)
    if not paths.database.is_file():
        raise ValueError("An existing ScriptNeko database is required")
    with DataDirectoryLock(paths.root):
        return _apply(paths, plan(paths, project_id, recipient, task_id))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--recipient", required=True, help="An existing administrator username")
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--apply", action="store_true", help="Write the reviewed demo; stop the server first")
    parser.add_argument("--report", type=Path, help="Optional report outside the source tree; contains no credentials")
    args = parser.parse_args(argv)
    if args.report and args.report.resolve().is_relative_to(ROOT):
        parser.error("Demo reports must be outside the source tree")
    try:
        if args.report and (args.report.exists() or args.report.is_symlink()):
            raise ValueError("Report already exists")
        result = seed_demo(args.data_dir, args.project_id, args.recipient, apply=args.apply, task_id=args.task_id)
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf-8") as stream:
                stream.write(rendered)
        print(rendered, end="")
    except (ValueError, RuntimeError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
