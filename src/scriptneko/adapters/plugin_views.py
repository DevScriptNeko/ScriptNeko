"""Public plugin projections; storage columns never form SDK identity."""

ENTRY_FIELDS = ('id', 'project_id', 'document_id', 'file_key', 'unit_id',
                'source_text', 'target_text', 'speaker', 'entry_status',
                'revision', 'is_locked', 'lock_note')


def entry_view(entry):
    return {key: entry[key] for key in ENTRY_FIELDS if key in entry.keys()}
