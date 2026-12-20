"""Authorized dashboard projection. No HTTP, runtime, SQL or filesystem imports."""

from math import floor
import re
from typing import Protocol, Callable
from scriptneko.domain.project_intake import valid_source_import_receipt
from .projects import ProjectError


class DashboardRepository(Protocol):
    def actor(self, user_id: int) -> dict | None: ...
    def projects(self, user_id: int | None) -> list: ...
    def modules(self, user_id: int, projects: list) -> dict: ...
    def recipe_names(self, user_id: int | None) -> dict: ...
    def baselines(self, user_id: int | None) -> dict: ...
    def progress(self, user_id: int | None) -> dict: ...
    def jobs(self, project_ids: tuple[str, ...]) -> list[dict]: ...
    def starting(self) -> bool: ...


class DashboardWork(Protocol):
    dashboard: DashboardRepository

    def __enter__(self) -> "DashboardWork": ...
    def __exit__(self, *args): ...


JOB_FIELDS = (
    "id",
    "state",
    "provider",
    "progress",
    "completed_units",
    "total_units",
    "requires_retry_confirmation",
    "cancel_requested",
)
FILE_STATES = {"pending", "processing", "completed", "empty", "error", "paused"}
JOB_STATES = {
    "queued": "processing",
    "running": "processing",
    "failed": "error",
    "uncertain": "error",
    "export_pending": "error",
    "cancelled": "paused",
}


def draft_import(metadata, actor_id):
    """Correlate one wizard attempt without exposing private import evidence.

    Operation identities are presentation hints, never access credentials.
    Each import endpoint still authorizes its own reads and commands.
    """
    if metadata.get('status') != 'draft':
        return None
    native = metadata.get('_game_assets_import')
    if isinstance(native, str) and re.fullmatch('[a-f0-9]{32}', native):
        return {'kind': 'native', 'operation_id': native}
    receipt = metadata.get('_archive_import')
    if valid_source_import_receipt(receipt) and receipt['actor_id'] == actor_id:
        return {'kind': 'sources', 'operation_id': receipt['upload_id']}
    return None


def progress_meter(done, total):
    return {"done": done, "total": total,
            "percent": floor(done * 100 / total + .5) if total else 0}


def translation_progress(done, total, jobs, status):
    """Saved dialogue content progress, with separate queue activity styling."""
    active = any(job['state'] in {'queued', 'running'} for job in jobs)
    paused = any(job['state'] == 'paused' for job in jobs)
    complete = total > 0 and done == total
    return progress_meter(done, total) | {
        "status": "paused" if status == 'paused' else "processing" if active
        else "paused" if paused else "completed" if complete else "pending"}


def public_file(value, job=None):
    status = (
        JOB_STATES.get(job["state"], job["state"])
        if job
        else value.get("status", "pending")
    )
    if status not in FILE_STATES:
        status = "pending"
    progress = job.get("progress", 0) if job else value.get("progress", 0)
    if not isinstance(progress, (int, float)) or isinstance(progress, bool):
        progress = 0
    result = {
        "status": status,
        "progress": max(0, min(100, progress)),
        "error": ("Historical translation state needs review. Check the queue migration report."
                  if not job and value.get('error_code') == 'adoption_conflict'
                  else "Translation failed. Open logs for details.")
        if status == "error"
        else None,
    }
    for key in ("words_total", "lines_total"):
        if type(value.get(key)) is int and value[key] >= 0:
            result[key] = value[key]
    if isinstance(value.get("duration"), str):
        result["duration"] = value["duration"]
    if job:
        result["job"] = {key: job[key] for key in JOB_FIELDS if key in job}
    return result


class DashboardService:
    def __init__(
        self,
        work: Callable[..., DashboardWork],
        scan: Callable,
        default_provider: Callable,
    ):
        self.work = work
        self.scan = scan
        self.default_provider = default_provider

    def snapshot(self, actor_id):
        with self.work() as work:
            actor = work.dashboard.actor(actor_id) if type(actor_id) is int else None
            if not actor or not actor["is_active"]:
                raise ProjectError("unauthenticated", "Active account required")
            admin = actor["role"] == "admin"
            projects = work.dashboard.projects(None if admin else actor_id)
            modules = work.dashboard.modules(actor_id, projects)
            progress = work.dashboard.progress(None if admin else actor_id)
            visible = {project.id: project for project in projects}
            jobs = work.dashboard.jobs(tuple(pid for pid in visible
                                            if modules[pid]['dialogues'] and modules[pid]['translation']))
            latest = {(job['project_id'], job["file_key"]): job for job in jobs}
            project_jobs = {}
            for job in jobs:
                project_jobs.setdefault(job['project_id'], []).append(job)
            # Only authorized project metadata reaches the disk adapter.
            files = self.scan([project.metadata | {'id': project.id} for project in projects
                               if modules[project.id]['dialogues']],
                              work.dashboard.recipe_names(None if admin else actor_id),
                              work.dashboard.baselines(None if admin else actor_id))
            output = {}
            default_engine = (self.default_provider() if any(not p.metadata.get('engine') for p in projects) else None)
            for project_id, project in visible.items():
                metadata = project.metadata
                output[project_id] = {
                    "id": project.id,
                    "folder": project.folder,
                    "name": metadata.get("name", project.folder),
                    "cover": project.cover,
                    "status": metadata.get("status", "active"),
                    "draft_import": draft_import(metadata, actor_id),
                    "engine": metadata.get("engine") or default_engine,
                    "files": {},
                    "stats": {"total": 0, "done": 0, "error": 0, "processing": 0},
                    "progress": {
                        "review": progress_meter(**progress.get(project_id, {}).get("review", {"done": 0, "total": 0})),
                        "tasks": progress_meter(**progress.get(project_id, {}).get("tasks", {"done": 0, "total": 0})),
                    },
                    "download_allowed": modules[project_id]['dialogues'] and (admin
                    or metadata.get("download_allow_user", True)),
                }
            unassigned = {}
            for key, value in files.items():
                project_id, filename = key
                if project_id not in visible:
                    continue
                item = public_file(value, latest.get((project_id, filename)))
                output[project_id]["files"][filename] = item
                if item["status"] != "empty":
                    stats = output[project_id]["stats"]
                    stats["total"] += 1
                    bucket = {
                        "completed": "done",
                        "error": "error",
                        "processing": "processing",
                    }.get(item["status"])
                    if bucket:
                        stats[bucket] += 1
            for project in output.values():
                counts = progress.get(project['id'], {}).get('translation', {'done': 0, 'total': 0})
                project["progress"]["translation"] = translation_progress(
                    **counts, jobs=project_jobs.get(project['id'], ()), status=project["status"])
                enabled = modules[project['id']]
                if not enabled['dialogues']:
                    project['progress']['translation'] = translation_progress(0, 0, (), project['status'])
                    project['progress']['review'] = progress_meter(0, 0)
                if not enabled['tasks']:
                    project['progress']['tasks'] = progress_meter(0, 0)
            return {
                "is_processing": (admin and work.dashboard.starting()) or any(
                    job["state"] in {"queued", "running"} for job in jobs
                ),
                "dry_run": False,
                "projects": output,
                "unassigned": unassigned,
                "user": {"username": actor["username"], "role": actor["role"]},
                "is_admin": admin,
            }
