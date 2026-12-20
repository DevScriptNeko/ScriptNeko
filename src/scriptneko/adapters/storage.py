"""Map public document IDs to existing game paths without renaming files."""
from scriptneko.paths import within
from scriptneko.services.projects import ProjectError
from .persistence.projects import DocumentsRepository


class DocumentStorage:
    def __init__(self, root, unit_of_work):
        self.root, self.unit_of_work = root, unit_of_work

    def resolve(self, project_id, document_id, *, output=False):
        # Caller must authorize project_id. This adapter also enforces ownership.
        with self.unit_of_work() as work:
            location = DocumentsRepository(work.connection).location(document_id)
        if not location or location['project_id'] != project_id:
            raise ProjectError('not_found', 'Document not found in project')
        names = [location['folder']]
        if output:
            names.append('output')
        names.append(location['file_key'])
        return within(self.root, *names)
