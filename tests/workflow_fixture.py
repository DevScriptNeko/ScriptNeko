"""Synthetic historical workflow rows, including orphans. Never a production writer.

Fixtures deliberately bypass command authorization/CAS to seed/reset states that
would not be accepted through the current API. Real command tests use FileWorkflow.
"""
from fixture_data import current_runtime
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.file_workflow import FileWorkflowRepository
from scriptneko.adapters.persistence.projects import DocumentsRepository


def document(connection, folder, key):
    project = connection.execute('SELECT id FROM projects WHERE folder=?', (folder,)).fetchone()
    if project is None:
        raise ValueError('Missing fixture project')
    return DocumentsRepository(connection).ensure(project['id'], key)


def seed_pipeline(folder, key, status, actor=1):
    with connect(current_runtime().paths.database) as connection:
        FileWorkflowRepository(connection).set_status(document(connection, folder, key),status,actor)


def seed_assignment(folder, key, user_id, actor=1):
    with connect(current_runtime().paths.database) as connection:
        FileWorkflowRepository(connection).assign(document(connection, folder, key),user_id,actor)
