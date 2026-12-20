"""Typed model suggestions are data, never authority to execute graphics commands."""
from scriptneko.domain.graphic_actions import ACTION_SCHEMAS, validate
from scriptneko.services.edits import EditError


def visible_facts(value):
    """Writer snapshots stay host private, separate from curated model evidence."""
    if type(value) is dict:
        return {key:visible_facts(item) for key,item in value.items() if key!='_snapshot'}
    if type(value) is list:
        return [visible_facts(item) for item in value]
    return value


def validate_actions(actions, evidence, facts):
    if type(actions) is not list or len(actions)>10:
        raise EditError('response_invalid','Supply at most ten graphics actions')
    graphics={item['id']:item for item in evidence}
    uploads={}
    jobs={}
    providers=[]
    tasks=set()
    accounts={item.get('assigned_to') for item in evidence if type(item.get('assigned_to')) is int}
    for value in facts.values():
        if type(value) is not dict:
            continue
        if type(value.get('upload')) is dict:
            uploads[value['upload']['upload_id']]=value['upload']
        if type(value.get('job')) is dict:
            jobs[value['job']['id']]=value['job']
        for item in value.get('jobs',[]):
            jobs[item['id']]=item
        if value.get('kind')=='graphic_image_edit_configuration':
            providers=value['providers']
        for task in value.get('tasks',[]):
            tasks.add(task['id'])
        for member in value.get('members',[]):
            accounts.add(member['id'])
        if type(value.get('task')) is dict:
            tasks.add(value['task']['id'])
    seen=set()
    for item in actions:
        if type(item) is not dict or set(item)!={'name','arguments','rationale'} or type(item['rationale']) is not str or len(item['rationale'])>2000:
            raise EditError('response_invalid','Graphics actions require typed arguments and a bounded rationale')
        action=validate({key:item[key] for key in ('name','arguments')})
        from scriptneko.domain.ai_assistant import text
        text(item['rationale'],2000,empty=True)
        name,args=action['name'],action['arguments']
        assignments=(args.get('changes',{}),args.get('task',{}),args)
        if any(type(part.get('assigned_to')) is int and part['assigned_to'] not in accounts for part in assignments):
            raise EditError('response_invalid','Assign only a collaborator identity present in supplied project evidence')
        from scriptneko.domain.project_graphics import digest
        signature=digest(action)
        if signature in seen:
            raise EditError('response_invalid','Duplicate graphics action')
        seen.add(signature)
        gid=args.get('graphic_id');graphic=graphics.get(gid,{})
        snapshot=graphic.get('_snapshot')
        if gid is not None and (not snapshot or snapshot['graphic_id']!=gid):
            raise EditError('response_invalid','Each graphics action requires complete frozen host evidence')
        if name in ('update_graphic_metadata','archive_graphic','purge_graphic','upload_graphic_version') and args['expected_revision']!=snapshot['graphic_revision']:
            raise EditError('response_invalid','Graphic action revision differs from supplied evidence')
        if name=='update_graphic_text':
            localization=graphic.get('localization') or {}
            if (graphic.get('source_text_truncated') or localization.get('target_text_truncated')
                    or args['locale']!=snapshot['locale'] or args['expected_revision']!=snapshot['localization']['revision']
                    or args['expected_graphic_revision']!=snapshot['graphic_revision']
                    or args['expected_source_version_id']!=snapshot['current_source_version_id']):
                raise EditError('response_invalid','Localized text requires exact complete source and target evidence')
            if 'status' in args:
                current_id=snapshot['localization']['current_version_id']
                current=next((version for version in snapshot['versions'] if version['id']==current_id),None)
                if (args['expected_version_id']!=current_id
                        or current_id is not None and current is None
                        or args['expected_review_revision']!=(current['review_revision'] if current else None)):
                    raise EditError('response_invalid','Graphic status requires the exact current localized version and review revision')
        if name=='assign_graphic_tags':
            catalogue={tag['id'] for tag in snapshot['tag_catalog']}
            existing={tag['id'] for tag in snapshot['tags']}
            if args['expected_revision']!=snapshot['tag_revision'] or len(set(args['tag_ids']))!=len(args['tag_ids']) or any(tag not in catalogue|existing for tag in args['tag_ids']):
                raise EditError('response_invalid','Graphic tags must come from the supplied catalogue and revision')
        if 'version_id' in args:
            versions={version['id']:version for version in snapshot['versions']}
            version=versions.get(args['version_id'])
            if not version or version.get('purged'):
                raise EditError('response_invalid','Use an available graphic version from supplied evidence')
            if name=='review_graphic_version' and (args['expected_revision']!=version['review_revision']
                    or args['expected_source_version_id']!=snapshot['current_source_version_id']):
                raise EditError('response_invalid','Graphic review requires the frozen review and original version')
        if 'comment_id' in args:
            comments={comment['id']:comment for comment in snapshot['comments']}
            comment=comments.get(args['comment_id'])
            if not comment or name=='edit_graphic_comment' and (args['expected_revision']!=comment['revision'] or comment.get('body_truncated')):
                raise EditError('response_invalid','Use a comment and exact revision from supplied evidence')
        if name=='link_graphic_task' and args['task_id'] not in tasks|{link['task_id'] for link in snapshot['task_links']}:
            raise EditError('response_invalid','Use a task identity present in project evidence')
        if name in ('import_graphic','upload_graphic_version'):
            upload=uploads.get(args['upload_id'])
            if not upload or upload['state']!='ready':
                raise EditError('response_invalid','Use a verified staged upload from the current private evidence')
            if name=='upload_graphic_version' and args['kind']=='localized' and args.get('source_version_id')!=snapshot['current_source_version_id']:
                raise EditError('response_invalid','Localized upload must reference the frozen original')
        if name=='request_graphic_image_edit':
            if (args['expected_graphic_revision']!=snapshot['graphic_revision']
                    or args['expected_source_version_id']!=snapshot['current_source_version_id']
                    or not any(provider['id']==args['provider'] and provider['model_default']==args['model'] for provider in providers)):
                raise EditError('response_invalid','Image editing requires exact graphic evidence and a declared image editor model')
        if name=='apply_graphic_image_edit':
            job=jobs.get(args['job_id'])
            if not job or job['graphic_id']!=gid or job['state']!='ready' or job.get('applied_version_id'):
                raise EditError('response_invalid','Use a completed unapplied image edit from private host evidence')
        if name=='create_graphic_tag' and not graphics and type(facts.get('graphic_tag_catalog')) is not dict:
            raise EditError('response_invalid','A graphic tag proposal requires project graphics evidence')
    return actions


def action_instructions():
    """Schemas are owned by the canonical executor, not duplicated provider names."""
    from scriptneko.domain.ai_assistant import bounded
    return (' An answer may contain graphics_actions, at most ten items each exactly '
        '{"name":"canonical action name","arguments":{typed fields},"rationale":"reason"}. '
        'These are suggestions for explicit human approval, never executed model tools. '
        'A work-status change pins the current localized version and current review '
        'revision from host evidence; approval also requires reviewer authority and '
        'current-source image evidence. Review rejection and staleness are evidence, '
        'not additional work statuses. '
        'Use only identities, revisions and catalogue values in host evidence. Text and '
        'metadata commands do not change pixels. Use request_graphic_image_edit for pixel '
        'changes, only with a provider/model declared in graphic_image_edit_configuration; '
        'the user separately approves costs. apply_graphic_image_edit publishes a completed '
        'ready generated result only after a second human approval. Never invent image bytes, '
        'remote URLs, file paths, upload IDs, comments, tasks or version IDs. An upload '
        'requires verified private graphic_upload_details evidence. Canonical action schemas: '
        +bounded(ACTION_SCHEMAS))
