"""Preparation bridge to the existing queue; no model calls or early imports."""
from copy import deepcopy
import json
from scriptneko.paths import within
from scriptneko.services.projects import Project, ProjectError
from scriptneko.services.jobs import JobError


class JobPreparation:
    def __init__(self, runtime):
        self.runtime = runtime

    def prepare(self, project, key, previous, uid):
        runtime = self.runtime
        try:
            path = within(runtime.paths.projects, project['folder'], key)
        except ValueError as error:
            raise ProjectError('invalid', 'Invalid source path') from error
        catalogued = runtime.file_catalog.sources.scan(
            Project(project['id'], project['folder'], json.loads(project['metadata'])))
        if key not in catalogued:
            raise ProjectError('not_found', 'Source not found in the project catalogue')
        context = runtime.project_configuration.read(uid, project['id'], admin=True, respect_modules=True)
        metadata = runtime.project_catalog.get(project['id'])
        recipe = runtime.templates.get_template_for_file(metadata, path)
        if not recipe:
            raise ProjectError('invalid', 'No assigned recipe supports this file')
        # A live settings read can publish the provider's versioned migration.
        # Complete it before freezing configuration; subsequent changes still
        # invalidate publication instead of being adopted by the prepared job.
        provider = metadata.get('engine', runtime.plugins.default_provider())
        if provider not in runtime.plugins.records or not runtime.plugins.enabled(provider):
            raise JobError('input', 'Select an enabled translation provider')
        runtime.plugins.settings(provider)
        config = deepcopy(runtime.config.get_all())
        prepared = runtime.jobs.prepare_file(project['id'], key, config, recipe.name, previous)
        prepared['configuration'] = config
        prepared['context_revision'] = context['revision']
        return prepared

    def publish(self, work, prepared, uid, project_id):
        if self.runtime.config.get_all() != prepared['configuration']:
            raise ProjectError('conflict', 'Global configuration changed during preparation')
        if self.runtime.project_configuration.read(uid, project_id, admin=True, respect_modules=True)['revision'] != prepared['context_revision']:
            raise ProjectError('conflict', 'Translation context changed during preparation')
        return self.runtime.jobs.publish_file(work, prepared, uid, project_id)
