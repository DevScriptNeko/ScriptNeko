"""Admission for deferred native publishing into the ordinary graphics store."""
from hashlib import sha256
from pathlib import Path
import os
import re
import sys
import shutil
import stat

from scriptneko.domain.project_graphics import MAX_FILE_BYTES, MAX_GLOBAL_BYTES
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.paths import within

PUBLISH_BATCH_BYTES = 64 * 1024**2
MIN_FREE_BYTES = 128 * 1024**2
ROW_RESERVE_BYTES = 4096


def _available_memory():
    """Available physical memory at phase entry, without a new dependency."""
    try:
        if os.name == 'nt':
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                            ('physical', ctypes.c_uint64), ('available', ctypes.c_uint64),
                            ('other', ctypes.c_uint64 * 5)]
            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.available
        elif sys.platform == 'linux':
            values = Path('/proc/meminfo').read_text('ascii').splitlines()
            available = next(int(v.split()[1]) * 1024 for v in values if v.startswith('MemAvailable:'))
            # Respect a smaller v2 container allowance, including parent limits.
            cgroup = Path('/sys/fs/cgroup')
            groups = Path('/proc/self/cgroup').read_text().splitlines()
            if any('memory' in row.split(':', 2)[1].split(',') for row in groups):
                return None  # Uncertain legacy memory controller.
            relative = next((row[3:] for row in groups if row.startswith('0::')), '/')
            if '..' in Path(relative).parts:
                return None
            folder = cgroup / relative.lstrip('/')
            while folder.is_relative_to(cgroup):
                limit = folder / 'memory.max'
                if limit.is_file():
                    maximum = limit.read_text().strip()
                    if maximum != 'max':
                        room = int(maximum) - int((folder / 'memory.current').read_text())
                        available = min(available, max(room, 0))
                folder = folder.parent
            return available
    except (OSError, ValueError, StopIteration, IndexError, AttributeError, ImportError):
        pass
    return None


def image_cache_budget():
    """Limit a live import's LRU separately from the input and publication queues."""
    free = _available_memory()
    if free is None or free < 4 * 1024**3:
        return 0
    if free < 5 * 1024**3:
        return 32 * 1024**2
    return (256 if free >= 16 * 1024**3 else 128) * 1024**2


def image_workers():
    """Extraction and PNG publication do not run at the same time.

    Only scale up with spare cores and substantial free memory. Codec scratch,
    decoded pixels and PNGs are extra allocations beyond the raw input queue.
    """
    cores = getattr(os, 'process_cpu_count', os.cpu_count)() or 2
    free = _available_memory()
    if free is None:
        return min(4, cores), min(2, cores)
    if free < 2 * 1024**3:
        return 1, 1
    if free < 4 * 1024**3:
        return min(2, cores), min(2, cores)
    if cores >= 8 and 5 * 1024**3 <= free < 6 * 1024**3:
        return 4, 4
    if free < 6 * 1024**3:
        return (3, 3) if cores >= 6 else (min(2, cores), min(2, cores))
    if free < 16 * 1024**3 or cores < 6:
        return min(4, cores), (4 if cores >= 6 else min(2, cores))
    workers = min(8, cores - 2)
    return workers, workers


def request(job, item, frame):
    image_path = frame['image_path']
    frame_id = frame['frame_id']
    suffix = frame_id if re.fullmatch(r'[A-Za-z0-9_-]{1,40}', frame_id) else sha256(frame_id.encode()).hexdigest()[:16]
    filename = Path(item['member_name']).stem[:180] + '-' + suffix + '.png'
    operation = sha256((job['import_id'] + '\0' + image_path).encode()).hexdigest()[:32]
    values = {'operation_id': operation, 'name': filename, 'game_path': image_path,
              'description': item['source_name'] + ' → ' + item['member_name'] + ' · ' + frame_id,
              'category': 'native', 'locale': job['intent']['source_locale']}
    return image_path, filename, values


def require_disk(database, new_blob_bytes, new_versions, *, batch=False):
    # Bound the extra WAL allowance to a normal publication batch. Readers
    # may prevent checkpoints, so repeat under the writer before every batch.
    pending = new_blob_bytes + new_versions * ROW_RESERVE_BYTES
    wal = pending if batch else min(pending, PUBLISH_BATCH_BYTES)
    if shutil.disk_usage(Path(database).parent).free < pending + wal + MIN_FREE_BYTES:
        raise GameAssetError('disk_space', 'Not enough free space on the graphics database volume')


def preflight(work, service, actor, project_id, job, root, frames, guard, *, database):
    # Fresh jobs cannot have a committed frame before the durable publication
    # boundary. On resume use the same authorized, fingerprinted import receipt.
    resumed = job.get('publication_started', False)
    existing = dict(work.connection.execute(
        'SELECT sha256,size FROM project_graphic_blobs WHERE project_id=?', (project_id,)))
    pending, count, logical = {}, 0, 0
    sizes = {}
    for item, frame in frames:
        guard()
        image_path = frame['image_path']
        if resumed:
            _, filename, values = request(job, item, frame)
            receipt = service.import_asset_receipt_in_work(
                work, actor, project_id, values, filename=filename, source_digest=frame['png_sha256'])
            if receipt is not None:
                continue
        source = within(root, image_path)
        try:
            info = source.stat()
        except FileNotFoundError:
            info = None
        if info is None or not stat.S_ISREG(info.st_mode):
            raise GameAssetError('lineage', 'An unpublished native PNG is missing')
        size = info.st_size
        if not 0 < size <= MAX_FILE_BYTES:
            raise GameAssetError('too_large', 'Graphic exceeds the file byte limit')
        digest = frame['png_sha256']
        stored_size = existing.get(digest)
        previous = pending.get(digest, stored_size)
        if previous is not None and size != previous:
            raise GameAssetError('lineage', 'Native PNG sizes differ for an identical digest')
        if stored_size is None:
            pending[digest] = size
        count += 1
        logical += size
        sizes[image_path] = size
    if not count:
        return sizes
    physical = sum(pending.values())
    work.graphics.require_capacity(project_id, count, logical)
    work.graphics.capacity.require_global(physical, MAX_GLOBAL_BYTES)
    require_disk(database, physical, count)
    return sizes
