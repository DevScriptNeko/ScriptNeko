"""Curated project facts for chat; no model-selected query or write surface."""
from scriptneko.domain.ai_assistant import bounded, identity
from scriptneko.domain.ai_assistant_tools import TOOLS, validate_request
from scriptneko.services.edits import EditError
from scriptneko.services.projects import ProjectsService, ProjectError
from scriptneko.domain.module_access import module_allowed
from scriptneko.services.ai_scope import TOOL_MODULES




class AiAssistantFacts:
    names = tuple(name for name in TOOLS if name not in {'list_graphics','graphic_details'})

    def __init__(self, work_factory, authorize):
        self.work, self.authorize = work_factory, authorize

    def read(self, uid, pid, item, *, interval=None):
        identity(pid)
        validate_request(item)
        self.authorize(uid, pid)
        with self.work() as work:
            try:
                ProjectsService._project(work.projects, uid, pid)
            except ProjectError as error:
                raise EditError(error.code, str(error)) from None
            if not all(module_allowed(work.connection,uid,pid,module)
                       for module in TOOL_MODULES.get(item['name'], ())):
                raise EditError('forbidden', 'This assistant fact module is unavailable')
            value = work.facts.read(pid, item, interval=interval)
            if item['name']=='dialogue_details' and not module_allowed(work.connection,uid,pid,'tasks'):
                value['tasks']=[]
                value['counts'].pop('tasks',None)
            if item['name'] in {'list_tasks','task_details'} and not module_allowed(work.connection,uid,pid,'dialogues'):
                for row in value.get('tasks', [value.get('task',{})]):
                    row.pop('document_id',None)
                    row.pop('entry_id',None)
        bounded(value)
        # A grant revoked while a slow read was in flight never discloses data.
        self.authorize(uid, pid)
        with self.work() as work:
            if not all(module_allowed(work.connection,uid,pid,module)
                       for module in TOOL_MODULES.get(item['name'], ())):
                raise EditError('forbidden', 'This assistant fact module is unavailable')
            # A secondary module may have been revoked during a slow primary
            # read. Recheck its records before disclosing the result as well.
            if item['name']=='dialogue_details' and not module_allowed(work.connection,uid,pid,'tasks'):
                value['tasks']=[]
                value['counts'].pop('tasks',None)
            if item['name'] in {'list_tasks','task_details'} and not module_allowed(work.connection,uid,pid,'dialogues'):
                for row in value.get('tasks', [value.get('task',{})]):
                    row.pop('document_id',None)
                    row.pop('entry_id',None)
        return value
