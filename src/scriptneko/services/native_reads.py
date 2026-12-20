"""Native navigation over a hook snapshot, with canonical entry identities."""
from .edits import EditError


class NativeReads:
    def __init__(self, work, snapshot):
        self.work, self.snapshot = work, snapshot

    def state(self, project, requested=None):
        identities, live = self.snapshot(project.id)
        if not identities:
            return dict(success=True, entry=None, index=-1, live_index=-1, total=0)
        try:
            index = int(requested)
        except (TypeError, ValueError):
            index = live if live >= 0 else 0
        index = max(0, min(len(identities) - 1, index))
        with self.work() as work:
            pair = work.edits.entry(identities[index])
        if not pair or pair['project_id'] != project.id:
            raise EditError('not_found', 'Entry no longer exists in project')
        entry = {key:pair[key] for key in ('id', 'project_id', 'document_id', 'revision', 'is_locked', 'unit_order')}
        entry.update({key:pair.get(key) or '' for key in ('file_key', 'speaker', 'source_text', 'target_text')})
        entry['target_locale'] = project.metadata.get('target_locale', 'pl')
        return dict(success=True, entry=entry, index=index, live_index=live, total=len(identities))
