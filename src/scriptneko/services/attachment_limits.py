"""One transactional capacity policy for stored and staged project attachments.

Call under the installation SQLite writer boundary before reservation/insertion.
Task blobs, dialogue files and unfinished publication/cleanup consume the same
project budget; old unknown sizes are charged at the per-file ceiling.
"""
from .edits import EditError

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ENTRY_FILES = 20
MAX_ENTRY_BYTES = 32 * 1024 * 1024
MAX_PROJECT_FILES = 5000
MAX_PROJECT_BYTES = 512 * 1024 * 1024


def usage(conn, project_id, *, entry_id=None, exclude_operation=None):
    entry_filter = '' if entry_id is None else ' AND a.entry_id=?'
    values = (MAX_FILE_BYTES, project_id) + (() if entry_id is None else (entry_id,))
    count, size = conn.execute('''SELECT count(*),COALESCE(sum(COALESCE(a.size,?)),0)
        FROM translator_editor_attachments a JOIN documents d ON d.id=a.document_id
        WHERE d.project_id=?''' + entry_filter, values).fetchone()
    pending_filter = '' if entry_id is None else ' AND entry_id=?'
    values = (MAX_FILE_BYTES, project_id) + (() if entry_id is None else (entry_id,))
    if exclude_operation is not None:
        pending_filter += ' AND NOT(actor_key=? AND operation_id=?)'
        values += exclude_operation
    pending = conn.execute('''SELECT count(*),COALESCE(sum(COALESCE(size,?)),0)
        FROM attachment_operations WHERE project_id=? AND state='pending' AND kind='upload' '''
        + pending_filter, values).fetchone()
    cleanup = conn.execute('''SELECT count(*),COALESCE(sum(COALESCE(size,?)),0)
        FROM attachment_cleanup WHERE project_id=?''' + ('' if entry_id is None else ' AND entry_id=?'),
        (MAX_FILE_BYTES, project_id) + (() if entry_id is None else (entry_id,))).fetchone()
    count += pending[0] + cleanup[0]
    size += pending[1] + cleanup[1]
    if entry_id is None:
        task = conn.execute('''SELECT count(*),COALESCE(sum(a.size),0) FROM task_attachments a
            JOIN translator_tasks t ON t.id=a.task_id WHERE t.project_id=?''', (project_id,)).fetchone()
        count, size = count + task[0], size + task[1]
    return count, size


def require_capacity(conn, project_id, files, size, *, entry_id=None, exclude_operation=None):
    count, stored = usage(conn, project_id, exclude_operation=exclude_operation)
    if count + files > MAX_PROJECT_FILES or stored + size > MAX_PROJECT_BYTES:
        raise EditError('too_large', 'Project attachment capacity exceeded')
    if entry_id is not None:
        count, stored = usage(conn, project_id, entry_id=entry_id, exclude_operation=exclude_operation)
        if count + files > MAX_ENTRY_FILES or stored + size > MAX_ENTRY_BYTES:
            raise EditError('too_large', 'Dialogue attachment capacity exceeded')


def validate_inventory(files, *, graphics=()):
    """Untrusted package inventory must fit the same capacity as live uploads."""
    count, total, entries = 0, 0, {}
    from .graphic_limits import validate_inventory as validate_graphics
    validate_graphics(graphics)
    inventory = [(entry_id, size, MAX_FILE_BYTES) for entry_id, size in files]
    for entry_id, size, maximum in inventory:
        if type(size) is not int or not 0 < size <= maximum:
            raise EditError('too_large', 'Attachment exceeds the file byte limit')
        count, total = count + 1, total + size
        if count > MAX_PROJECT_FILES or total > MAX_PROJECT_BYTES:
            raise EditError('too_large', 'Project attachment capacity exceeded')
        if entry_id is not None:
            entry_count, entry_size = entries.get(entry_id, (0, 0))
            entry_count, entry_size = entry_count + 1, entry_size + size
            if entry_count > MAX_ENTRY_FILES or entry_size > MAX_ENTRY_BYTES:
                raise EditError('too_large', 'Dialogue attachment capacity exceeded')
            entries[entry_id] = entry_count, entry_size
