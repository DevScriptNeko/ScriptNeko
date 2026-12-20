"""Split collected pytest modules across independent CI runners, keeping fixtures together."""

import os


def pytest_collection_modifyitems(config, items):
    part = int(os.environ["PYTEST_SHARD"])
    count = int(os.environ["PYTEST_SHARDS"])
    modules = sorted({item.path for item in items}, key=lambda path: path.as_posix())
    if not 1 <= part <= count <= len(modules):
        raise ValueError(f"Invalid test shard {part}/{count} for {len(modules)} modules")
    selected = set(modules[part - 1::count])
    keep, other = [], []
    for item in items:
        (keep if item.path in selected else other).append(item)
    config.hook.pytest_deselected(items=other)
    items[:] = keep
