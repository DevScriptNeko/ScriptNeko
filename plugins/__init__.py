# SPDX-License-Identifier: GPL-3.0-only
"""Support imports by ID even in a checkout without the host on sys.path."""
from pathlib import Path

# Only bundled categories participate in Python imports. Keep in sync with
# plugin_layout.category_directories, checked in test_plugin_layout.
_root = Path(__file__).resolve().parent
for _category in ('ai', 'engines', 'integrations', 'resources', 'tools'):
    _path = _root / _category
    if (_path.is_dir() and not _path.is_symlink() and not _path.is_junction()
            and not (_path / 'plugin.json').exists()):
        __path__.append(str(_path))
