"""Version-two project transfer allowlist. Never discover extension tables as data."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    table: str
    fields: dict
    scope: str
    key: tuple = ('id',)
    actors: tuple = ()
    json_fields: tuple = ()
    blob_fields: tuple = ()
    introduced_version: int = 44


def section(table, fields, scope, *, key=('id',), actors=(), json_fields=(), blob_fields=(), introduced_version=44):
    return Section(table, dict(item.split(':') for item in fields.split()), scope,
                   key, actors, json_fields, blob_fields, introduced_version)


P = 'project_id=?'
D = 'document_id IN (SELECT id FROM documents WHERE project_id=?)'
E = 'entry_id IN (SELECT e.id FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?)'
T = 'task_id IN (SELECT id FROM translator_tasks WHERE project_id=?)'
G = 'group_id IN (SELECT id FROM translator_chat_groups WHERE project_id=?)'
A = 'run_id IN (SELECT id FROM ai_team_runs WHERE project_id=?)'
# s=Unicode string, i=integer, n=number, j=structured JSON, b=asset reference,
# a=portable participant reference. A suffix ? preserves SQL NULL exactly.
SECTIONS = (
    section('documents', 'id:s project_id:s file_key:s', P),
    section('translator_editor_entries', 'id:i document_id:s unit_id:s source_text:s? target_text:s? speaker:s? unit_order:i? last_edited_by:a? last_modified:s? is_locked:i? last_edited_ip:s? lock_note:s? entry_status:s? revision:i', D, actors=('last_edited_by',)),
    section('translator_editor_history', 'id:i entry_id:i user_id:a? old_text:s? new_text:s? edited_at:s? ip_address:s? revision:i? operation_id:s? changes:j? old_source_text:s? new_source_text:s?', E, actors=('user_id',), json_fields=('changes',)),
    section('translator_edit_history', 'id:i document_id:s unit_id:s user_id:a? old_text:s? new_text:s edited_at:s? ip_address:s?', D, actors=('user_id',)),
    section('translator_comments', 'id:i kind:s entry_id:i? document_id:s? unit_id:s? user_id:a? comment_text:s created_at:s?', D + ' OR ' + E, actors=('user_id',)),
    section('translator_editor_file_status', 'document_id:s status:s? updated_by:a? updated_at:s? pipeline_status:s?', D, key=('document_id',), actors=('updated_by',)),
    section('document_workflow_revisions', 'document_id:s revision:i', D, key=('document_id',)),
    section('translator_file_assignments', 'document_id:s user_id:a? assigned_by:a? assigned_at:s?', D, key=('document_id',), actors=('user_id', 'assigned_by')),
    section('translator_editor_file_groups', 'id:i project_id:s group_name:s sort_order:i? created_at:s? revision:i', P),
    section('translator_editor_file_group_members', 'group_id:i position:i document_id:s', 'group_id IN (SELECT id FROM translator_editor_file_groups WHERE project_id=?)', key=('group_id', 'position')),
    section('translator_glossary', 'id:i project_folder:s term:s translation:s? notes:s? created_by:a? created_at:s? updated_at:s? source_locale:s target_locale:s', 'project_folder=(SELECT folder FROM projects WHERE id=?)', actors=('created_by',)),
    section('translator_translation_memory', 'id:i project_id:s source_text:s target_text:s usage_count:i? last_used_at:s? created_by:a? source_locale:s target_locale:s', P, actors=('created_by',)),
    section('document_baselines', 'document_id:s source_hash:s output_hash:s? recipe_hash:s snapshot:j', D, key=('document_id',), json_fields=('snapshot',)),
    section('translation_baselines', 'project_id:s file_key:s payload:j', P, key=('project_id', 'file_key'), json_fields=('payload',)),
    section('translator_tasks', 'id:i project_id:s title:s body:s? status:s category:s? assigned_to:a? assign_everyone:i document_id:s? entry_id:i? created_by:a? created_at:s? updated_at:s? revision:i context_snapshot:j priority:s due_date:s? labels:j progress:i checklist:j kind:s', P, actors=('assigned_to', 'created_by'), json_fields=('context_snapshot', 'labels', 'checklist')),
    section('translator_task_comments', 'id:i task_id:i user_id:a? body:s created_at:s?', T, actors=('user_id',)),
    section('task_activity', 'id:i task_id:i user_id:a? username:s? action:s revision:i changes:j created_at:s', T, actors=('user_id',), json_fields=('changes',)),
    section('task_attachments', 'id:i task_id:i comment_id:i? user_id:a? filename:s size:i sha256:s content:b media_type:s? created_at:s', T, actors=('user_id',), blob_fields=('content',)),
    section('task_post_reactions', 'id:i task_id:i comment_id:i? user_id:a? username:s reaction:s created_at:s', T, actors=('user_id',)),
    section('task_polls', 'task_id:i closed:i', T, key=('task_id',)),
    section('task_poll_options', 'id:i task_id:i position:i text:s', T),
    section('task_poll_votes', 'task_id:i user_id:a option_id:i updated_at:s', T, key=('task_id', 'user_id'), actors=('user_id',)),
    section('translator_editor_attachments', 'id:i entry_id:i document_id:s filename:s user_id:a? created_at:s?', D, actors=('user_id',)),
    section('project_covers', 'project_id:s version:i content:b? mime:s? digest:s?', P, key=('project_id',), blob_fields=('content',)),
    section('character_portraits', 'project_id:s character_id:s version:i content:b? mime:s? digest:s?', P, key=('project_id', 'character_id'), blob_fields=('content',)),
    section('project_enrichment_provenance', 'project_id:s namespace:s source_id:s source:j baseline:j imported_at:n', P, key=('project_id', 'namespace', 'source_id'), json_fields=('source', 'baseline')),
    section('project_context_versions', 'project_id:s version:i', P, key=('project_id',)),
    # Retained pre-editor dialogue state is persistent content, never a queue.
    section('translator_dialogue_files', 'id:i project_folder:s filename:s role:s? status:s? dialogue_count:i? last_sync:s?', 'project_folder=(SELECT folder FROM projects WHERE id=?)'),
    section('translator_dialogues', 'id:i project_folder:s dialogue_key:s speaker_id:s? ns_tag:s? bustup_tag:s? voice_tag:s? wait_tag:s? report_tag:s? lipsync_tag:s? source_content:s? target_content:s? source_file:s? target_file:s? order_in_file:i? last_edited_by:a? last_modified:s? is_locked:i?', 'project_folder=(SELECT folder FROM projects WHERE id=?)', actors=('last_edited_by',)),
    section('translator_dialogue_history', 'id:i dialogue_id:i user_id:a? old_content:s? new_content:s edited_at:s? ip_address:s?', 'dialogue_id IN (SELECT id FROM translator_dialogues WHERE project_folder=(SELECT folder FROM projects WHERE id=?))', actors=('user_id',)),
    section('translator_chat_groups', 'id:i project_id:s name:s created_by:a? created_at:s? revision:i', P, actors=('created_by',)),
    section('translator_chat_group_messages', 'id:i group_id:i from_user_id:a? body:s created_at:s?', G, actors=('from_user_id',)),
    section('ai_team_runs', 'id:s project_id:s kind:s document_id:s? actor_id:a? state:s revision:i snapshot:j settings:j source:j next_role:i calls_used:i tokens_used:i tokens_reserved:i usage_known:i error_code:s? created_at:n updated_at:n', P, actors=('actor_id',), json_fields=('snapshot', 'settings', 'source'), introduced_version=50),
    section('ai_team_proposals', 'id:s run_id:s project_id:s document_id:s entry_id:i base_revision:i source_text:s target_before:s proposed_text:s rationale:s role:s diagnostics:j execution:j? state:s revision:i accepted_by:a? created_at:n updated_at:n', P, actors=('accepted_by',), json_fields=('diagnostics','execution'), introduced_version=50),
    section('ai_team_attempts', 'id:s run_id:s role:s round:i number:i state:s request:j? response:s? results:j? usage_tokens:i? token_reservation:i error_code:s? started_at:n finished_at:n?', A, json_fields=('request', 'results'), introduced_version=50),
    section('ai_team_task_origins', 'task_id:i run_id:s proposal_id:s role:s provider:s model:s', A, key=('task_id',), introduced_version=50),
    section('dialogue_tags', 'id:s project_id:s name:s name_key:s color:s revision:i created_by:a? updated_by:a? created_at:n updated_at:n', P, actors=('created_by', 'updated_by'), introduced_version=51),
    section('dialogue_tag_states', 'entry_id:i revision:i', E, key=('entry_id',), introduced_version=51),
    section('dialogue_entry_tags', 'id:s entry_id:i tag_id:s assigned_by:a? source:s created_at:n', E, actors=('assigned_by',), introduced_version=51),
    section('dialogue_tag_history', 'id:s project_id:s document_id:s entry_id:i actor_id:a? source:s revision:i before_tags:j after_tags:j created_at:n', P, actors=('actor_id',), json_fields=('before_tags', 'after_tags'), introduced_version=51),
    section('project_graphic_blobs', 'id:s project_id:s sha256:s mime:s size:i width:i height:i content:b', P, blob_fields=('content',), introduced_version=55),
    section('project_graphics', 'id:s project_id:s name:s game_path:s description:s category:s source_text:s assigned_to:a? created_by:a? archived:i purged:i revision:i tag_revision:i current_source_version_id:s? created_at:n updated_at:n', P, actors=('assigned_to','created_by'), introduced_version=55),
    section('project_graphic_versions', 'id:s project_id:s graphic_id:s blob_id:s? kind:s locale:s number:i filename:s mime:s size:i sha256:s width:i height:i source_version_id:s? created_by:a? created_at:n review_state:s review_revision:i review_reason:s reviewed_by:a? reviewed_at:n?', P, actors=('created_by','reviewed_by'), introduced_version=55),
    section('project_graphic_localizations', 'id:s project_id:s graphic_id:s locale:s target_text:s notes:s status:s revision:i current_version_id:s? approved_version_id:s? updated_by:a? updated_at:n', P, actors=('updated_by',), introduced_version=55),
    section('project_graphic_reviews', 'id:s project_id:s graphic_id:s version_id:s source_version_id:s state:s reason:s user_id:a? revision:i created_at:n', P, actors=('user_id',), introduced_version=55),
    section('project_graphic_comments', 'id:s project_id:s graphic_id:s version_id:s? body:s user_id:a? revision:i created_at:n updated_at:n', P, actors=('user_id',), introduced_version=55),
    section('project_graphic_tags', 'id:s project_id:s name:s name_key:s color:s revision:i created_by:a? created_at:n', P, actors=('created_by',), introduced_version=55),
    section('project_graphic_tag_assignments', 'id:s project_id:s graphic_id:s tag_id:s assigned_by:a? created_at:n', P, actors=('assigned_by',), introduced_version=55),
    section('task_graphic_links', 'id:s project_id:s graphic_id:s task_id:i version_id:s? comment_id:s? created_by:a? created_at:n', P, actors=('created_by',), introduced_version=55),
    section('project_graphic_activity', 'id:s project_id:s graphic_id:s version_id:s? user_id:a? action:s changes:j created_at:n', P, actors=('user_id',), json_fields=('changes',), introduced_version=55),
    section('project_graphic_version_deletions', 'id:s project_id:s graphic_id:s version_id:s created_at:n', P, introduced_version=63),
    section('ai_team_run_graphics','run_id:s graphic_id:s',A,key=('run_id','graphic_id'),introduced_version=56),
    section('ai_team_graphic_proposals','id:s run_id:s project_id:s graphic_id:s base_revision:i evidence:j actions:j rationale:s role:s diagnostics:j execution:j? state:s revision:i accepted_by:a? created_at:n updated_at:n',P,actors=('accepted_by',),json_fields=('evidence','actions','diagnostics','execution'),introduced_version=56),
    section('ai_team_graphic_task_origins','task_id:i run_id:s proposal_id:s role:s provider:s model:s',A,key=('task_id',),introduced_version=56),
    section('ai_team_graphic_workflow_items','run_id:s project_id:s graphic_id:s position:i source_version_id:s source_sha256:s graphic_revision:i tag_revision:i localization_revision:i stage:s state:s attempt_id:s? analysis_cache_key:s? quality_cache_key:s? image_job_id:s? result:j error_code:s? revision:i created_at:n updated_at:n',P,key=('run_id','graphic_id'),json_fields=('result',),introduced_version=59),
)
BY_NAME = {value.table: value for value in SECTIONS}
CHAT = {'translator_chat_groups', 'translator_chat_group_messages'}
METADATA_FIELDS = frozenset({
    'folder', 'name', 'status', 'engine', 'source_locale', 'target_locale', 'templates',
    'prompt_mode', '_configuration', '_glossaries', 'info_text', 'allow_chat',
    'allow_user_uploads', 'stats_public', 'download_allow_user', 'download_allow_guest',
    '_ai_team', '_graphics_ai', 'allow_graphics',
})
# References are interpreted by field meaning, never by replacing arbitrary text.
FOREIGN_KEYS = {
    'document_id': 'documents', 'entry_id': 'translator_editor_entries',
    'task_id': 'translator_tasks', 'comment_id': 'translator_task_comments', 'option_id': 'task_poll_options',
    'dialogue_id': 'translator_dialogues', 'character_id': 'characters',
    'run_id': 'ai_team_runs', 'proposal_id': 'ai_team_proposals',
    'tag_id': 'dialogue_tags',
}


def relations_for(table):
    """Interpret each reference in its aggregate; IDs never select a table."""
    if table=='ai_team_graphic_workflow_items':
        return {'run_id':'ai_team_runs','graphic_id':'project_graphics','source_version_id':'project_graphic_versions','attempt_id':'ai_team_attempts'}
    if table=='ai_team_run_graphics' or table=='ai_team_graphic_proposals':
        return {'run_id':'ai_team_runs','graphic_id':'project_graphics'}
    if table=='ai_team_graphic_task_origins':
        return {'run_id':'ai_team_runs','proposal_id':'ai_team_graphic_proposals','task_id':'translator_tasks'}
    if table.startswith('project_graphic') or table == 'task_graphic_links':
        return {'graphic_id':'project_graphics','blob_id':'project_graphic_blobs',
                'current_source_version_id':'project_graphic_versions',
                'source_version_id':'project_graphic_versions', 'version_id':'project_graphic_versions',
                'current_version_id':'project_graphic_versions', 'approved_version_id':'project_graphic_versions',
                'tag_id':'project_graphic_tags', 'comment_id':'project_graphic_comments',
                'task_id':'translator_tasks'}
    return FOREIGN_KEYS
