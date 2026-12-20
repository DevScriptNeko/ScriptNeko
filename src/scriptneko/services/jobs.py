"""Job state and public errors, independent of transport/provider/storage."""

from dataclasses import dataclass


class JobError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


STATES = {
    "queued",
    "running",
    "paused",
    "uncertain",
    "failed",
    "export_pending",
    "completed",
    "cancelled",
}
TRANSITIONS = {
    "queued": {"running", "paused", "cancelled"},
    "running": {
        "queued",
        "paused",
        "uncertain",
        "failed",
        "export_pending",
        "completed",
        "cancelled",
    },
    "paused": {"queued", "cancelled"},
    "uncertain": {"queued", "cancelled"},
    "failed": {"queued", "cancelled"},
    "export_pending": {"running", "queued", "cancelled", "completed"},
    "completed": set(),
    "cancelled": set(),
}


def transition(before, after):
    if after != before and after not in TRANSITIONS.get(before, set()):
        raise JobError("state", f"Cannot change job from {before} to {after}")
    return after


def change_job(repo, row, action, now, *, confirm_retry=False):
    """Shared state change for HTTP, host and SDK; caller owns authority/transaction."""
    identity = row['id']
    if action == 'resume':
        if row['state'] in {'uncertain', 'failed'} and confirm_retry is not True:
            raise JobError('confirmation', 'Retry may incur another charge. Explicit confirmation required.')
        if row['state'] == 'running':
            raise JobError('state', 'Wait for the current provider call to finish')
        repo.state(identity, 'queued', now)
        repo.request_cancel(identity, 0)
        # Received output and its original edit revisions must survive resume.
        repo.retry_dispatching(identity)
    elif action in {'pause', 'cancel'}:
        if row['state'] == 'running':
            repo.request_cancel(identity, 2 if action == 'pause' else 1)
        else:
            repo.state(identity, 'paused' if action == 'pause' else 'cancelled', now)
    else:
        raise JobError('input', 'Unknown job action')


@dataclass(frozen=True)
class Failure:
    code: str
    message: str
    retryable: bool = False
    uncertain: bool = False


def classify(error):
    # Never persist arbitrary exception text: it can contain document/credentials.
    code = getattr(error, "code", "")
    if isinstance(error, TimeoutError) or code in {"timeout", "network"}:
        return Failure(
            code or "timeout",
            "Provider result is unknown. Retrying may incur another charge.",
            uncertain=True,
        )
    if code == "rate_limit":
        return Failure(
            code, "Provider rate limit. A bounded retry is scheduled.", retryable=True
        )
    if code == "unavailable":
        return Failure(code, "Provider temporarily unavailable.", retryable=True)
    if code in {
        "invalid",
        "input",
        "conflict",
        "locked",
        "forbidden",
        "source_changed",
        "provider_changed",
    }:
        return Failure(
            code,
            {
                "conflict": "A newer edit exists. Saved AI output is retained for review.",
                "source_changed": "Source file differs from the job snapshot. Create a new job after import review.",
                "provider_changed": "Provider implementation changed. Create a new job.",
                "locked": "Unlock the dialogue before applying the saved result.",
                "forbidden": "The job owner no longer has permission.",
            }.get(code, "Input or configuration is invalid."),
        )
    if getattr(error, "uncertain", False):
        return Failure(
            "uncertain",
            "Provider result is unknown. Retrying may incur another charge.",
            uncertain=True,
        )
    return Failure(
        "provider",
        "Provider request failed. Inspect configuration; manual retry may incur another charge.",
    )


def retry_delay(attempt):
    return min(300, 2 ** min(attempt, 8))


def summarize(row, total, done):
    return {
        key: row[key]
        for key in (
            "id",
            "project_id",
            "document_id",
            "folder",
            "file_key",
            "state",
            "provider",
            "created_at",
            "updated_at",
            "error_code",
            "error_message",
        )
    } | {
        "progress": int(100 * done / total) if total else 100,
        "completed_units": done,
        "total_units": total,
        "requires_retry_confirmation": row["state"] in {"uncertain", "failed"},
        "cancel_requested": bool(row["cancel_requested"]),
        "revision": row["control_revision"],
    }
