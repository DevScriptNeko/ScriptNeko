"""Read-only application resources, independent of launch directory and user data.

The application source and its bundled resources move as one tree. A compact
distribution puts that tree in ``system/app``; a checkout keeps it at its root.
Do not search the current directory, environment variables or user data for
application code/resources. Writable installation paths belong to DataPaths.
"""
from pathlib import Path


def application_root():
    """Return the tree containing app.py, src, schemas, themes and static assets.

    Resolve from this installed module, so an unrelated working directory or
    an installation directory with spaces/non-ASCII characters cannot change
    which code-owned resources are selected. No directories are created.
    """
    return Path(__file__).resolve().parents[2]
