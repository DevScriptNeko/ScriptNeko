"""Opt-in startup timings; reports contain no credentials or dialogue content."""
import json
import math
from pathlib import Path
import time


class StartupTimings:
    def __init__(self, *, started=None, report=None):
        now = time.monotonic()
        try:
            started = float(started)
        except (TypeError, ValueError):
            started = now
        self.started = started if math.isfinite(started) and 0 <= now - started < 60 else now
        self.report = Path(report) if report else None
        self.events = {}

    def mark(self, name):
        if name in self.events:
            return
        self.events[name] = round((time.monotonic() - self.started) * 1000, 2)
        if self.report:
            # Diagnostic output must never prevent the authenticated UI opening.
            try:
                self.report.write_text(json.dumps({'schema_version': 1, 'elapsed_ms': self.events},
                                                 indent=2), encoding='utf-8')
            except OSError:
                pass
