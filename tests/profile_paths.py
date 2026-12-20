# SPDX-License-Identifier: GPL-3.0-only
"""Find shipped plugins by SDK identity, independent of their folder names."""
from functools import cache
import os
from pathlib import Path

from scriptneko.plugin_layout import category_directories, plugin_directories


_BUNDLED = Path(__file__).resolve().parents[1] / 'plugins'


def use_staged_plugins(*, project_stage=False):
    """Prefer explicitly staged engines before importing them in isolated tests."""
    setting = 'SCRIPTNEKO_TEST_STAGE' if project_stage else 'SCRIPTNEKO_TEST_PLUGIN_DIR'
    value = os.environ.get(setting)
    if not value:
        return
    directory = Path(value).resolve()
    if project_stage:
        directory /= 'plugins'
    if directory == _BUNDLED or not directory.is_dir():
        return

    import plugins
    # Keep staging out of sys.path. A candidate may have flat or grouped plugins.
    roots = [str(directory), *(str(path) for path in category_directories(directory))]
    plugins.__path__ = list(dict.fromkeys([*roots, *plugins.__path__]))


@cache
def bundled_plugins() -> dict[str, Path]:
    """Only the repository inventory is stable across tests."""
    return plugin_directories(_BUNDLED)


def plugin_path(root: Path, plugin_id: str) -> Path:
    """Keep local test installs and staging overrides separate from bundled plugins."""
    if root == _BUNDLED:
        return bundled_plugins().get(plugin_id, root / plugin_id)
    if (root / plugin_id).is_dir():
        return root / plugin_id
    return plugin_directories(root)[plugin_id]
