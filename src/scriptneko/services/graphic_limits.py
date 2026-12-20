"""Native localization assets have their own bounded storage budget.

Discussion attachments retain their smaller independent project quota. A game
asset library can contain tens of thousands of animation frames and immutable
localized versions; importing it must not exhaust the discussion quota.
"""
from .edits import EditError

MAX_PROJECT_FILES = 100000
MAX_PROJECT_BYTES = 16 * 1024**3
MAX_LARGE_PROJECT_BYTES = 24 * 1024**3


def project_byte_limit(config):
    return MAX_LARGE_PROJECT_BYTES if config.get('LARGE_GRAPHIC_PROJECTS') is True else MAX_PROJECT_BYTES


def usage(conn, project_id):
    return conn.execute('''SELECT count(*), COALESCE(sum(size),0)
        FROM project_graphic_versions WHERE project_id=? AND blob_id IS NOT NULL''', (project_id,)).fetchone()


def validate_inventory(sizes):
    from scriptneko.domain.project_graphics import MAX_FILE_BYTES
    count, total = 0, 0
    for size in sizes:
        if type(size) is not int or not 0 < size <= MAX_FILE_BYTES:
            raise EditError('too_large', 'Graphic exceeds the file byte limit')
        count, total = count + 1, total + size
        if count > MAX_PROJECT_FILES or total > MAX_PROJECT_BYTES:
            raise EditError('too_large', 'Project graphic storage capacity exceeded')
