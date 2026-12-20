"""Project source speakers mapped to canonical character identities."""
from hashlib import sha256
from .character_portraits import portrait_descriptor
from .project_configuration import configuration
from .project_info import ProjectInfo
from .edits import EditError
from .projects import ProjectError


def speaker_id(name):
    return sha256(name.encode('utf-8')).hexdigest()


class Speakers:
    def __init__(self, work):
        self.work = work

    def list(self, actor, project_id):
        with self.work() as work:
            project = ProjectInfo.authorize(work, actor, project_id, module='characters')
            try:
                rows = configuration(project)['characters']
            except ProjectError as error:
                raise EditError(error.code, str(error)) from error
            mappings = {speaker: row for row in rows for speaker in row['speakers']}
            images = {row['character_id']: row for row in work.portraits.list(project_id)}
            result = []
            for name in work.speakers.names(project_id):
                char = mappings.get(name)
                portrait = portrait_descriptor(project_id, char['id'], images.get(char['id'])) if char else None
                result.append(dict(id=speaker_id(name), speaker=name, character_id=char['id'] if char else None,
                                   has_avatar=portrait is not None, portrait=portrait))
            return dict(success=True, speakers=result)
