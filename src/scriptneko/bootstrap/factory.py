"""Composition root: explicitly construct one independent application."""
from importlib import import_module
import os
from pathlib import Path
import sys
import threading
from scriptneko.platform_requirements import require_supported_runtime
from .settings import DataPaths, InstallationSettings
from scriptneko.resources import application_root
from .startup_timings import phase, transition


def _preload_windows_numpy():
    """Load optional PNG acceleration before server and decoder threads start."""
    if (sys.platform != 'win32' or threading.current_thread() is not threading.main_thread()
            or 'numpy' in sys.modules):
        return
    # The first large RGBA frame otherwise loads the OpenBLAS DLL inside a
    # decode worker. On Windows this can stall concurrent thread creation.
    # PNG filtering needs no BLAS pool. Preserve explicit user settings and
    # keep the startup default out of child processes launched by the app.
    key = 'OPENBLAS_NUM_THREADS'
    temporary = key not in os.environ
    if temporary:
        os.environ[key] = '1'
    try:
        import_module('numpy')
    except (ImportError, MemoryError, OSError, RuntimeError, ValueError):
        # A minimal source installation can still encode PNGs with Pillow.
        pass
    finally:
        if temporary:
            os.environ.pop(key, None)


def create_app(data_dir=None, *, environ=None, host=None, port=None, testing=False,
               plugin_root=None, appearance_root=None, initialize_database=True, format_registry=None,
               startup_check=None, defer_workers=False, startup_timings=None):
    require_supported_runtime()
    from .locking import DataDirectoryLock
    paths = DataPaths.select(data_dir, environ=environ)
    public_roots=[application_root()/name for name in ('static','appearance','templates','plugins')]
    public_roots.extend(Path(value) for value in (plugin_root,appearance_root) if value is not None)
    if any(paths.root.is_relative_to(root.resolve()) for root in public_roots):
        raise ValueError('Data directory must be outside publicly served application resources')
    with phase(startup_timings, 'factory.lease'):
        lease = DataDirectoryLock(paths.root).acquire()
    if startup_timings is not None:
        startup_timings.bind(paths.root)
    try:
        with phase(startup_timings, 'factory.total'):
            app = _create_app(paths.root, environ=environ, host=host, port=port, testing=testing,
                              plugin_root=plugin_root, appearance_root=appearance_root,
                              initialize_database=initialize_database, format_registry=format_registry,
                              startup_check=startup_check, defer_workers=defer_workers,
                              startup_timings=startup_timings)
        if startup_timings is not None:
            startup_timings.stop_transition()
        app.extensions['scriptneko'].data_lease = lease
        return app
    except BaseException:
        if startup_timings is not None:
            startup_timings.failed()
        lease.close()
        raise


def _create_app(data_dir, *, environ, host, port, testing, plugin_root,
                appearance_root, initialize_database, format_registry, startup_check=None,
                defer_workers=False, startup_timings=None):
    transition(startup_timings, 'factory.imports')
    _preload_windows_numpy()
    import config as legacy_config
    from flask import Flask, g, jsonify, request
    from flask_socketio import SocketIO
    from .lifecycle import Runtime
    from plugin_manager import PluginManager
    from scriptneko.adapters.project_recipes import ProjectRecipes
    import appearance
    from plugin_web import create_blueprint as create_plugin_blueprint
    from editor_bp import editor_bp
    from translator_bp import translator_bp
    import http_security
    import access_policy
    from scriptneko.adapters.http.pages import install as install_pages

    transition(startup_timings, 'factory.config')
    paths = DataPaths.select(data_dir, environ=environ)
    paths.root.mkdir(parents=True, exist_ok=True)
    config = legacy_config.Config(paths.config)
    settings = InstallationSettings.resolve(config, environ=environ, host=host, port=port)
    if startup_check is not None:
        startup_check(settings)
    runtime = Runtime(paths, config, settings, defer_workers=defer_workers)
    runtime.startup_timings = startup_timings
    from scriptneko.adapters.installation_identity import installation_id
    runtime.server_id = installation_id(paths.root)
    app = Flask('scriptneko', static_folder=None, template_folder=None)
    app.extensions['scriptneko'] = runtime
    runtime.app = app
    from scriptneko.adapters.persistence.sqlite import mutation_boundary
    package_boundary = mutation_boundary(paths.database)
    @app.before_request
    def enter_request():
        with runtime.request_condition:
            if runtime.closing.is_set():
                return jsonify(success=False, error='Server is stopping'), 503
            runtime.active_requests += 1
            g.scriptneko_counted_request = True

    @app.teardown_request
    def leave_request(error=None):
        if g.pop('scriptneko_counted_request', False):
            with runtime.request_condition:
                runtime.active_requests -= 1
                runtime.request_condition.notify_all()
    app.config.update(SECRET_KEY=config.get('SECRET_KEY'), TESTING=testing,
                      MAX_CONTENT_LENGTH=64 * 1024 * 1024, SESSION_COOKIE_SECURE=settings.secure_cookie,
                      TRUSTED_HOSTS=config.get('TRUSTED_HOSTS'))
    from datetime import timedelta
    from scriptneko.services.sessions import LIFETIME
    app.permanent_session_lifetime = timedelta(seconds=LIFETIME)
    transition(startup_timings, 'factory.plugin_discovery')
    runtime.plugins = PluginManager(root=plugin_root, config_getter=lambda: config, data_root=paths.root / 'plugin_data')
    transition(startup_timings, 'factory.catalogs')
    from scriptneko.localization import Localizations
    from scriptneko.adapters.http.localization import install as install_localization
    runtime.localization = Localizations(plugins=runtime.plugins)
    install_localization(app, runtime.localization)
    runtime.plugins.server_port = lambda: settings.port
    from scriptneko.adapters.plugin_host import PluginHost
    runtime.plugins.host_factory = lambda pid, grants, state: PluginHost(runtime, pid, grants, state)
    transition(startup_timings, 'factory.theme')
    runtime.appearance = appearance.AppearanceRegistry(appearance_root)
    runtime.socketio = SocketIO(async_mode='threading', async_handlers=False)
    # Commands run in the bounded WSGI worker pool. Binary assets use HTTP;
    # this host has one JSON realtime transport, rather than per-event threads.
    runtime.socketio.init_app(app, max_http_buffer_size=64 * 1024,
                              transports=['polling'], allow_upgrades=False)
    transition(startup_timings, 'factory.database')
    try:
        with app.app_context():
            for directory in (paths.projects, paths.templates):
                directory.mkdir(parents=True, exist_ok=True)
            from .recipe_migration import migrate_recipes
            migrate_recipes(paths.templates)
            from functools import partial
            from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork, ProjectCatalog
            from scriptneko.adapters.persistence.migrations import verify_legacy_config
            from scriptneko.services.projects import ProjectsService
            from scriptneko.adapters.http.projects import projects_bp, project_error
            from scriptneko.services.projects import ProjectError
            if initialize_database:
                runtime.initialize_database()
                verify_legacy_config(paths.database, paths.projects_config)
            transition(startup_timings, 'factory.composition')
            runtime.project_work = partial(ProjectsUnitOfWork, paths.database)
            from scriptneko.services.presence import Presence
            from scriptneko.services.presence_policy import PresencePolicy
            from scriptneko.adapters.persistence.presence import PresenceWork
            from scriptneko.adapters.presence_socket import install as install_presence_socket
            runtime.presence = Presence(PresencePolicy(partial(PresenceWork, paths.database)),
                lambda event, data, sid: runtime.socketio.emit(event, data, to=sid),
                runtime.error_logger.error,
                lambda sid: runtime.socketio.server.manager.is_connected(sid, '/'))
            install_presence_socket(runtime.socketio, runtime.presence, runtime.error_logger.error, runtime.closing.is_set)
            from scriptneko.adapters.engineio_security import install as install_engineio_security
            install_engineio_security(app, runtime.socketio, runtime.presence)
            runtime.project_catalog = ProjectCatalog(runtime.project_work)
            from scriptneko.adapters.storage import DocumentStorage
            runtime.document_storage = DocumentStorage(paths.projects, runtime.project_work)
            from scriptneko.adapters.project_retirements import ProjectRetirements
            runtime.project_retirements = ProjectRetirements(paths.projects, runtime.project_work, runtime.error_logger.error)
            with phase(startup_timings, 'factory.retirement_recovery'):
                runtime.project_retirements.recover()
            from scriptneko.adapters.project_creations import ProjectCreations
            runtime.project_creations = ProjectCreations(paths.projects, runtime.project_work, runtime.error_logger.error)
            with phase(startup_timings, 'factory.creation_recovery'):
                runtime.project_creations.recover()
            runtime.projects = ProjectsService(runtime.project_work, runtime.project_creations, runtime.project_retirements,
                invalidate_project=lambda project_id: runtime.dashboard_files.invalidate(project_id))
            from scriptneko.services.accounts import AccountsService, AccountError
            from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
            from scriptneko.adapters.http.accounts import accounts_bp, account_error
            from werkzeug.security import generate_password_hash, check_password_hash
            runtime.accounts = AccountsService(partial(AccountsUnitOfWork, paths.database), generate_password_hash)
            from scriptneko.services.module_access import ModuleAccess
            from scriptneko.adapters.persistence.module_access import ModuleAccessWork
            from scriptneko.adapters.http.module_access import module_access_bp
            runtime.module_access = ModuleAccess(partial(ModuleAccessWork, paths.database),
                                                changed=runtime.presence.modules_changed)
            app.register_blueprint(module_access_bp)
            from scriptneko.services.self_account import SelfAccount
            from scriptneko.adapters.persistence.self_account import CredentialsUnitOfWork
            from scriptneko.adapters.http.self_account import self_account_bp
            runtime.self_account = SelfAccount(partial(CredentialsUnitOfWork, paths.database),
                check_password_hash, generate_password_hash, http_security.session_stamp)
            from scriptneko.services.sessions import Sessions
            from scriptneko.adapters.session_dummy import DUMMY_PASSWORD_HASH
            from scriptneko.adapters.persistence.sessions import SessionsWork
            from scriptneko.adapters.http.sessions import sessions_bp
            runtime.sessions = Sessions(partial(SessionsWork, paths.database), check_password_hash,
                http_security.session_stamp, runtime.plugins.verify_challenges,
                DUMMY_PASSWORD_HASH)
            app.register_blueprint(sessions_bp)
            app.register_blueprint(self_account_bp)
            from scriptneko.services.global_settings import GlobalSettings
            from scriptneko.adapters.global_settings_store import GlobalSettingsStore
            from scriptneko.adapters.http.global_settings import global_settings_bp
            from importlib.util import find_spec
            runtime.global_settings = GlobalSettings(GlobalSettingsStore(runtime.config), runtime.self_account,
                settings.port, mcp_available=find_spec('mcp') is not None and find_spec('a2wsgi') is not None)
            app.register_blueprint(global_settings_bp)
            app.register_blueprint(accounts_bp)
            app.register_error_handler(AccountError, account_error)
            from scriptneko.formats.builtins import default_registry
            registry = format_registry if format_registry is not None else default_registry()
            with phase(startup_timings, 'factory.plugin_formats'):
                runtime.plugins.register_formats(registry)
            from scriptneko.game_assets.registry import GameAssetRegistry
            runtime.game_assets = GameAssetRegistry()
            with phase(startup_timings, 'factory.plugin_assets'):
                runtime.plugins.register_game_assets(runtime.game_assets)
            from scriptneko.adapters.recipe_store import RecipeStore
            runtime.recipe_store = RecipeStore(paths.templates, registry)
            runtime.templates = ProjectRecipes(catalog=runtime.project_catalog, store=runtime.recipe_store)
            from scriptneko.services.project_configuration import ProjectConfiguration
            from .context_migration import migrate_context, import_project as import_project_context
            if initialize_database:
                with phase(startup_timings, 'factory.recipe_context'):
                    migrate_context(runtime.project_work, paths.projects)
            from .avatar_migration import migrate_avatars, capture_project as capture_avatars
            if initialize_database:
                with phase(startup_timings, 'factory.avatar_migration'):
                    migrate_avatars(runtime.project_work, paths.projects)
                from .character_portraits import migrate_character_portraits
                from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
                with phase(startup_timings, 'factory.portrait_migration'):
                    migrate_character_portraits(partial(EnrichmentWork, paths.database), paths.projects)
            from scriptneko.adapters.project_samples import ProjectSamples
            from scriptneko.services.glossary import Glossary
            from scriptneko.adapters.http.glossary import glossary_bp
            runtime.glossary = Glossary(runtime.project_work)
            app.register_blueprint(glossary_bp)
            runtime.project_configuration = ProjectConfiguration(runtime.project_work,
                runtime.templates.get_template,
                runtime.plugins.providers, lambda: runtime.config.get('default_project_prompt') or '',
                ProjectSamples(paths.projects, runtime.templates), runtime.glossary,
                native_empty_templates=lambda actor_id, project_id:
                    runtime.game_asset_projects.graphics_only_ready(actor_id, project_id))
            from scriptneko.services.dialogue_translation import DialogueTranslation
            from scriptneko.adapters.translation_provider import TranslationProvider
            from scriptneko.adapters.http.dialogue_translation import dialogue_translation_bp
            runtime.dialogue_translation = DialogueTranslation(runtime.project_configuration,
                TranslationProvider(runtime.plugins, runtime.config))
            app.register_blueprint(dialogue_translation_bp)
            from scriptneko.services.translation_previews import TranslationPreviews
            from scriptneko.adapters.http.translation_previews import translation_previews_bp
            runtime.translation_previews = TranslationPreviews(runtime.project_configuration,
                TranslationProvider(runtime.plugins, runtime.config), runtime.self_account)
            app.register_blueprint(translation_previews_bp)
            from scriptneko.services.notifications import Notifications
            from scriptneko.adapters.persistence.notifications import NotificationsWork
            from scriptneko.adapters.notification_tokens import NotificationTokens
            from scriptneko.adapters.http.notifications import notifications_bp
            runtime.notifications = Notifications(partial(NotificationsWork, paths.database),
                NotificationTokens(lambda: runtime.config.get('SECRET_KEY')), changed=runtime.presence.notifications_changed)
            app.register_blueprint(notifications_bp)
            from scriptneko.services.speakers import Speakers
            from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
            from scriptneko.adapters.image_validation import validate_upload
            from scriptneko.adapters.image_derivatives import ImageDerivatives
            from scriptneko.services.project_enrichment import ProjectEnrichment
            from scriptneko.services.character_portraits import CharacterPortraits
            from scriptneko.adapters.http.character_portraits import character_portraits_bp
            from scriptneko.adapters.http.speakers import speakers_bp
            enrichment_work = partial(EnrichmentWork, paths.database)
            runtime.image_derivatives = ImageDerivatives(paths.root)
            runtime.project_enrichment = ProjectEnrichment(enrichment_work, validate_upload, runtime.image_derivatives.thumbnail)
            runtime.character_portraits = CharacterPortraits(enrichment_work, validate_upload, runtime.image_derivatives.thumbnail)
            runtime.speakers = Speakers(enrichment_work)
            app.register_blueprint(character_portraits_bp)
            app.register_blueprint(speakers_bp)
            from scriptneko.adapters.speaker_sources import SpeakerSources
            from scriptneko.services.speaker_discovery import SpeakerDiscovery
            from scriptneko.adapters.http.speaker_discovery import speaker_discovery_bp
            runtime.speaker_discovery = SpeakerDiscovery(runtime.project_configuration,
                SpeakerSources(paths.projects, runtime.templates, lambda code: runtime.error_logger.error(code)))
            app.register_blueprint(speaker_discovery_bp)
            from scriptneko.services.attachments import Attachments
            from scriptneko.adapters.persistence.attachments import AttachmentsWork
            from scriptneko.adapters.attachment_images import AttachmentImages
            from scriptneko.adapters.http.attachments import attachments_bp
            runtime.attachments = Attachments(partial(AttachmentsWork, paths.database), AttachmentImages(paths.projects, runtime.image_derivatives.thumbnail),
                lambda project_id, payload: runtime.presence.broadcast(project_id, 'attachment_changed', payload),
                lambda code: runtime.error_logger.error(code))
            app.register_blueprint(attachments_bp)
            from scriptneko.services.project_imports import ProjectImports
            from scriptneko.adapters.project_archives import ProjectArchives
            from scriptneko.adapters.project_import_graphics import ProjectImportGraphics
            from scriptneko.adapters.persistence.project_imports import ProjectImportWork
            runtime.project_archives = ProjectArchives(paths.projects)
            def import_project_assets(work, project, content):
                import_project_context(work, paths.projects, project, archive=content)
                capture_avatars(work, project, content, names=[])
                from .character_portraits import capture_project_character_portraits
                capture_project_character_portraits(work, work.projects.get(project.id), content)
            runtime.project_imports = ProjectImports(partial(ProjectImportWork, paths.database), runtime.project_archives,
                runtime.templates.get_template, runtime.plugins.default_provider,
                import_project_assets, native_empty_templates=lambda actor_id, project_id:
                    runtime.game_asset_projects.graphics_only_ready(actor_id, project_id),
                graphics=ProjectImportGraphics(lambda: runtime.project_graphics))
            from scriptneko.adapters.dashboard_files import DashboardFiles
            from scriptneko.adapters.persistence.dashboard import DashboardUnitOfWork
            from scriptneko.services.dashboard import DashboardService
            from scriptneko.adapters.http.dashboard import dashboard_bp
            from scriptneko.adapters.queue_baselines import QueueBaselines
            runtime.queue_baselines = QueueBaselines(runtime)
            runtime.dashboard_files = DashboardFiles(paths.projects, runtime.templates)
            runtime.dashboard = DashboardService(partial(DashboardUnitOfWork, paths.database), runtime.dashboard_files.scan, runtime.plugins.default_provider)
            app.register_blueprint(dashboard_bp)
            from scriptneko.services.edits import EditService, EditError
            from scriptneko.adapters.persistence.edits import EditUnitOfWork
            from scriptneko.adapters.editing import Editing
            from scriptneko.sdk import PluginError
            def validate_edit(event):
                try:
                    runtime.plugins.emit('editor.before_save', event)
                except PluginError as exc:
                    raise EditError('invalid', str(exc)) from exc
            def observe_edit(event):
                from scriptneko.services.edits import entry_snapshot
                runtime.hook_lookup.invalidate(event['project_id'])
                with runtime.edit_work() as work:
                    current_entry = work.edits.entry(event['entry_id'])
                if current_entry:
                    runtime.presence.broadcast(current_entry['project_id'], 'entry_updated', entry_snapshot(current_entry) | {'event_id': event['event_id']})
            runtime.edit_work = partial(EditUnitOfWork, paths.database)
            from scriptneko.services.dialogue_discussion import DialogueDiscussion
            from scriptneko.adapters.persistence.dialogue_discussion import DiscussionWork
            from scriptneko.adapters.http.dialogue_discussion import discussion_bp
            runtime.discussion = DialogueDiscussion(partial(DiscussionWork, paths.database),
                notifications_changed=runtime.presence.notifications_changed)
            app.register_blueprint(discussion_bp)
            from scriptneko.services.review_discussion import ReviewDiscussion
            from scriptneko.adapters.persistence.review_discussion import ReviewWork
            from scriptneko.adapters.http.review_discussion import review_discussion_bp
            runtime.review_discussion = ReviewDiscussion(partial(ReviewWork, paths.database))
            app.register_blueprint(review_discussion_bp)
            from scriptneko.services.tasks import Tasks
            from scriptneko.adapters.persistence.tasks import TasksWork
            from scriptneko.adapters.http.tasks import tasks_bp
            from scriptneko.adapters.task_media import TaskMedia
            from scriptneko.adapters.task_attachment_archives import TaskAttachmentArchive
            runtime.tasks = Tasks(partial(TasksWork, paths.database), runtime.presence.broadcast,
                                  media=TaskMedia(runtime.image_derivatives.thumbnail), archives=TaskAttachmentArchive(),
                                  notifications_changed=runtime.presence.notifications_changed)
            app.register_blueprint(tasks_bp)
            from scriptneko.services.project_graphics import ProjectGraphics
            from scriptneko.adapters.persistence.project_graphics import GraphicsWork
            from scriptneko.adapters.graphic_images import GraphicImages
            from scriptneko.adapters.http.project_graphics import project_graphics_bp
            from scriptneko.services.graphic_limits import project_byte_limit
            graphics_work = partial(GraphicsWork, paths.database,
                                    project_byte_limit=lambda: project_byte_limit(runtime.config))
            runtime.project_graphics = ProjectGraphics(graphics_work,
                GraphicImages(runtime.image_derivatives), tasks=runtime.tasks,
                changed=lambda pid, gid: runtime.presence.emit('project_graphics_changed',
                    {'graphic_id': gid}, project_id=pid),
                notifications_changed=runtime.presence.notifications_changed)
            app.register_blueprint(project_graphics_bp)
            from scriptneko.services.graphic_uploads import GraphicsUploads
            from scriptneko.services.graphic_actions import GraphicsActions
            from scriptneko.services.graphic_image_edits import GraphicImageEdits
            from scriptneko.services.graphics_ai import GraphicsAI
            from scriptneko.adapters.provider_snapshots import ProviderSnapshots
            from scriptneko.adapters.provider_images import prepare_provider_image
            from scriptneko.adapters.graphic_image_edit_provider import GraphicImageEditProvider
            from scriptneko.adapters.graphic_image_edit_runner import GraphicImageEditRunner
            from scriptneko.adapters.http.graphic_uploads import graphic_uploads_bp
            from scriptneko.adapters.http.graphic_image_edits import graphic_image_edits_bp
            runtime.provider_snapshots=ProviderSnapshots(runtime.plugins,runtime.config)
            runtime.graphic_uploads=GraphicsUploads(runtime.project_graphics)
            runtime.graphic_image_edit_provider=GraphicImageEditProvider(runtime.provider_snapshots)
            runtime.graphic_image_edits=GraphicImageEdits(graphics_work,
                runtime.project_graphics,runtime.graphic_image_edit_provider,
                lambda:runtime.config.get('AI_CHAT_LIMITS'),
                changed=lambda pid,gid:runtime.presence.emit('project_graphics_changed',
                    {'graphic_id':gid},project_id=pid))
            runtime.graphics_actions=GraphicsActions(runtime.project_graphics,runtime.graphic_uploads,runtime.graphic_image_edits)
            runtime.ai_graphics=GraphicsAI(runtime.project_graphics,prepare_provider_image,
                actions=runtime.graphics_actions,image_edits=runtime.graphic_image_edits)
            with phase(startup_timings, 'factory.image_recovery'):
                runtime.graphic_image_edits.recover(interrupted=True)
            runtime.graphic_image_edit_runner=GraphicImageEditRunner(runtime,runtime.graphic_image_edits,runtime.graphic_image_edit_provider)
            app.register_blueprint(graphic_uploads_bp)
            app.register_blueprint(graphic_image_edits_bp)
            from scriptneko.services.project_info import ProjectInfo
            from scriptneko.adapters.persistence.project_info import ProjectInfoWork
            from scriptneko.adapters.http.project_info import project_info_bp
            runtime.project_info = ProjectInfo(partial(ProjectInfoWork, paths.database))
            app.register_blueprint(project_info_bp)
            from scriptneko.services.project_covers import ProjectCovers
            from scriptneko.adapters.persistence.project_covers import CoverWork
            from scriptneko.adapters.image_validation import validate_upload
            from scriptneko.adapters.http.project_covers import project_covers_bp
            runtime.project_covers = ProjectCovers(partial(CoverWork, paths.database), validate_upload, runtime.image_derivatives.thumbnail)
            app.register_blueprint(project_covers_bp)
            from scriptneko.services.guest_access import GuestAccess
            from scriptneko.adapters.http.guest_access import guest_access_bp
            runtime.guest_access = GuestAccess(runtime.project_work, generate_password_hash, check_password_hash)
            app.register_blueprint(guest_access_bp)
            from scriptneko.services.guest_link import GuestLink
            from scriptneko.adapters.http.guest_link import guest_link_bp
            runtime.guest_link = GuestLink(runtime.project_work)
            app.register_blueprint(guest_link_bp)
            from scriptneko.services.guest_entry import GuestEntry
            from scriptneko.adapters.http.guest_entry import guest_entry_bp
            runtime.guest_entry = GuestEntry(runtime.project_work, check_password_hash,
                lambda tokens, ip: runtime.plugins.verify_challenges(tokens, ip),
                lambda code: runtime.error_logger.error(code))
            app.register_blueprint(guest_entry_bp)
            from scriptneko.services.project_features import ProjectFeatures
            from scriptneko.adapters.http.project_features import project_features_bp
            runtime.project_features = ProjectFeatures(runtime.project_work)
            app.register_blueprint(project_features_bp)
            from scriptneko.services.statistics import ProjectStatistics
            from scriptneko.adapters.persistence.statistics import StatisticsWork
            from scriptneko.adapters.http.statistics import statistics_bp
            runtime.statistics = ProjectStatistics(partial(StatisticsWork, paths.database))
            app.register_blueprint(statistics_bp)
            from scriptneko.services.file_groups import FileGroups
            from scriptneko.adapters.persistence.file_groups import FileGroupsWork
            from scriptneko.adapters.http.file_groups import file_groups_bp
            runtime.file_groups = FileGroups(partial(FileGroupsWork, paths.database))
            app.register_blueprint(file_groups_bp)
            from scriptneko.services.file_catalog import FileCatalog
            from scriptneko.adapters.persistence.file_catalog import FileCatalogWork
            from scriptneko.adapters.project_sources import ProjectSources
            from scriptneko.adapters.http.file_catalog import file_catalog_bp
            runtime.file_catalog = FileCatalog(partial(FileCatalogWork, paths.database), ProjectSources(paths.projects, runtime.templates),
                hidden_files=lambda project: runtime.game_asset_projects.editor_hidden_files(project))
            app.register_blueprint(file_catalog_bp)
            from scriptneko.adapters.edit_export import EditExporter
            runtime.edit_exporter = EditExporter(paths.projects, runtime.templates, runtime.edit_work, boundary=package_boundary)
            from scriptneko.services.project_exports import ProjectExports
            from scriptneko.adapters.persistence.project_exports import ExportWork
            from scriptneko.adapters.export_archive import ExportArchive
            from scriptneko.adapters.http.project_exports import project_exports_bp
            runtime.project_exports = ProjectExports(partial(ExportWork, paths.database), ExportArchive(paths.projects, runtime.edit_exporter))
            app.register_blueprint(project_exports_bp)
            from scriptneko.services.file_workflow import FileWorkflow
            from scriptneko.adapters.persistence.file_workflow import FileWorkflowWork
            from scriptneko.adapters.http.file_workflow import file_workflow_bp
            runtime.file_workflow = FileWorkflow(partial(FileWorkflowWork, paths.database), runtime.file_catalog.sources)
            app.register_blueprint(file_workflow_bp)
            from scriptneko.services.translation_memory import TranslationMemory
            from scriptneko.adapters.persistence.translation_memory import MemoryWork
            from scriptneko.adapters.http.translation_memory import translation_memory_bp
            runtime.translation_memory = TranslationMemory(partial(MemoryWork, paths.database))
            app.register_blueprint(translation_memory_bp)
            from scriptneko.services.dialogue_queries import DialogueQueries
            from scriptneko.adapters.persistence.dialogue_queries import DialogueQueriesWork
            from scriptneko.adapters.native_speaker_contexts import NativeSpeakerContexts
            from scriptneko.adapters.http.dialogue_queries import dialogue_queries_bp
            runtime.dialogue_queries = DialogueQueries(partial(DialogueQueriesWork, paths.database),
                source_contexts=NativeSpeakerContexts(runtime))
            app.register_blueprint(dialogue_queries_bp)
            from scriptneko.adapters.http.entry_edits import entry_edits_bp
            app.register_blueprint(entry_edits_bp)
            from scriptneko.adapters.http.native_edits import native_edits_bp
            runtime.direct_loopback = http_security.direct_loopback
            runtime.secure_capability_transport = http_security.secure_capability_transport
            from scriptneko.services.spelling_settings import SpellingSettings
            from scriptneko.adapters.spelling_settings_store import SpellingSettingsStore
            from scriptneko.adapters.http.spelling_settings import spelling_settings_bp
            from scriptneko.desktop.spellcheck import installed_dictionaries, open_dictionary_download
            runtime.spelling_settings = SpellingSettings(
                SpellingSettingsStore(config), runtime.self_account, installed_dictionaries,
                open_dictionary_download, windows=os.name == 'nt', changed=runtime.native_events.changed_account)
            app.register_blueprint(spelling_settings_bp)
            from scriptneko.adapters.device_credentials import DeviceCredentials, MAX_AGE
            from scriptneko.adapters.native_launcher import NativeLauncher
            from scriptneko.services.device_connections import DeviceConnections
            from scriptneko.adapters.http.device_connections import device_connections_bp
            from scriptneko.sdk.local_device import luna_source
            from scriptneko.adapters.persistence.device_credentials import DeviceCredentialsWork
            runtime.device_credentials = DeviceCredentials(config, partial(DeviceCredentialsWork, paths.database), http_security.session_stamp)
            def device_base_url():
                host = '[::1]' if runtime.settings.host == '::1' else '127.0.0.1'
                return f'http://{host}:{runtime.settings.port}'
            runtime.native_launcher = NativeLauncher(application_root() / 'native_overlay.py',
                paths.root, device_base_url, runtime.closing, runtime.lock, runtime.processes,
                server_id=runtime.server_id,
                authorize=lambda token, project_id: runtime.device_credentials.validate(token, project_id, 'native') is not None)
            runtime.device_connections = DeviceConnections(runtime.project_work, runtime.device_credentials,
                runtime.native_launcher, luna_source, device_base_url, MAX_AGE, localization=runtime.localization)
            from scriptneko.adapters.luna_installation import LunaInstallation
            from scriptneko.services.edits import Actor
            runtime.luna_installation = LunaInstallation(paths.root / 'luna-installations',
                runtime.device_credentials, luna_source, device_base_url,
                authorize=lambda actor_id, project_id: runtime.device_connections.project(Actor(actor_id), project_id),
                stopping=runtime.closing.is_set)
            runtime.device_connections.luna = runtime.luna_installation
            app.register_blueprint(device_connections_bp)
            from scriptneko.services.overlay_windows import OverlayWindows
            from scriptneko.adapters.overlay_windows import LocalOverlayWindows
            from scriptneko.adapters.http.overlay_windows import overlay_windows_bp
            native_windows = None
            if os.name == 'nt':
                from scriptneko.adapters.win32_overlay import Win32Overlay
                native_windows = Win32Overlay()
            runtime.local_overlay_windows = LocalOverlayWindows(native_windows, runtime.error_logger.error)
            runtime.overlay_windows = OverlayWindows(runtime.project_work, runtime.local_overlay_windows)
            app.register_blueprint(overlay_windows_bp)
            app.register_blueprint(native_edits_bp)
            from scriptneko.services.native_reads import NativeReads
            from scriptneko.adapters.http.native_reads import native_reads_bp
            from scriptneko.services.hook_lookup import HookLookup
            from scriptneko.adapters.persistence.hook_pairs import HookPairs
            from scriptneko.adapters.http.hook_lookup import hook_lookup_bp
            hook_pairs = HookPairs(paths.database)
            runtime.hook_lookup = HookLookup(hook_pairs, runtime.native_events.changed, load_ids=hook_pairs.ids)
            runtime.native_reads = NativeReads(runtime.edit_work, runtime.hook_lookup.snapshot)
            app.register_blueprint(hook_lookup_bp)
            app.register_blueprint(native_reads_bp)
            from scriptneko.adapters.http.review_edits import review_edits_bp
            app.register_blueprint(review_edits_bp)
            runtime.edits = EditService(runtime.edit_work, validate_edit)
            from scriptneko.services.batch_edits import BatchEdits
            from scriptneko.adapters.bounded_replace import bounded_replace
            from scriptneko.adapters.http.batch_edits import batch_edits_bp
            runtime.batch_edits = BatchEdits(runtime.edit_work, runtime.edits, bounded_replace)
            app.register_blueprint(batch_edits_bp)
            runtime.editing = Editing(runtime.edit_work, runtime.edits, observe_edit)
            runtime.editing.receivers = lambda: {
                'editor': runtime.editing.observe,
                'export': lambda event: runtime.edit_exporter(event),
                **runtime.plugins.event_receivers('editor.after_save'),
            }
            runtime.editing.batch_receivers = lambda: {
                'export': runtime.edit_exporter.receive_many,
            }
            runtime.edits.deliver = lambda: runtime.editing.deliver(force=False)
            from scriptneko.adapters.document_transfers import DocumentTransfers
            runtime.transfers = DocumentTransfers(paths.projects, runtime.templates, runtime.edit_work, runtime.editing)
            from scriptneko.services.document_imports import DocumentImports
            from scriptneko.adapters.http.document_imports import document_imports_bp
            def import_changed(project_id):
                with runtime.project_work() as work:
                    project = work.projects.get(project_id)
                if project:
                    runtime.hook_lookup.invalidate(project.id)
            runtime.document_imports = DocumentImports(runtime.transfers, import_changed,
                lambda code: runtime.error_logger.error(code))
            app.register_blueprint(document_imports_bp)
            from scriptneko.services.review_documents import ReviewDocuments
            from scriptneko.adapters.persistence.review_documents import ReviewDocumentsWork
            from scriptneko.adapters.http.review_documents import review_documents_bp
            runtime.review_documents = ReviewDocuments(partial(ReviewDocumentsWork, paths.database),
                runtime.transfers, runtime.document_imports.changed)
            app.register_blueprint(review_documents_bp)
            def file_recipe(project, filepath):
                project_id = project if isinstance(project, str) else project['id']
                with runtime.project_work() as work:
                    known = work.projects.get(project_id)
                if not known:
                    return None
                try:
                    key = Path(filepath).resolve().relative_to((paths.projects / known.folder).resolve()).as_posix()
                except ValueError:
                    return None
                if key.startswith('output/'):
                    key = key[len('output/'):]
                return runtime.transfers.selected_recipe(known.id, key)
            runtime.templates.file_recipe = file_recipe
            from scriptneko.adapters.translation_jobs import TranslationJobs
            from scriptneko.services.jobs import JobError
            runtime.jobs = TranslationJobs(runtime)
            if initialize_database:
                from .queue_migration import migrate_queue
                with phase(startup_timings, 'factory.queue_migration'):
                    migrate_queue(runtime)
            from scriptneko.services.job_retention import JobRetention
            from scriptneko.adapters.persistence.job_retention import JobRetentionWork
            from scriptneko.adapters.http.job_retention import job_retention_bp
            runtime.job_retention = JobRetention(partial(JobRetentionWork, paths.database), runtime.self_account,
                                                changed=runtime.presence.translation_changed)
            app.register_blueprint(job_retention_bp)
            from scriptneko.services.job_queries import JobQueries
            from scriptneko.adapters.persistence.job_queries import JobQueriesWork
            from scriptneko.adapters.http.job_queries import job_queries_bp
            runtime.job_queries = JobQueries(partial(JobQueriesWork, paths.database), runtime.self_account)
            app.register_blueprint(job_queries_bp)
            from scriptneko.services.job_controls import JobControls
            from scriptneko.adapters.persistence.job_controls import JobControlsWork
            from scriptneko.adapters.http.job_controls import job_controls_bp
            runtime.job_controls = JobControls(partial(JobControlsWork, paths.database), runtime.self_account,
                                              changed=runtime.presence.translation_changed)
            app.register_blueprint(job_controls_bp)
            from scriptneko.services.job_submissions import JobSubmissions
            from scriptneko.adapters.persistence.job_submissions import JobSubmissionsWork
            from scriptneko.adapters.job_preparation import JobPreparation
            runtime.job_submissions = JobSubmissions(partial(JobSubmissionsWork, paths.database), runtime.self_account,
                                                    JobPreparation(runtime), changed=runtime.presence.translation_changed)
            from scriptneko.services.queue_controls import QueueControls
            from scriptneko.adapters.persistence.queue_controls import QueueControlsWork
            from scriptneko.adapters.http.queue_controls import queue_controls_bp
            runtime.queue_controls = QueueControls(partial(QueueControlsWork, paths.database), runtime.self_account,
                                                  changed=runtime.presence.translation_changed)
            from scriptneko.services.queue_starts import QueueStarts
            from scriptneko.adapters.persistence.queue_starts import QueueStartsWork
            from scriptneko.adapters.queue_sources import QueueSources
            runtime.queue_starts = QueueStarts(partial(QueueStartsWork, paths.database), runtime.self_account,
                                               QueueSources(runtime), JobPreparation(runtime),
                                               changed=runtime.presence.translation_changed)
            app.register_blueprint(queue_controls_bp)
            from scriptneko.adapters.http.operations import operations_bp
            from scriptneko.adapters.process_control import RuntimeProcessControl
            from scriptneko.services.process_operations import ProcessOperations
            from scriptneko.adapters.diagnostics import report
            def process_ready():
                status = report(runtime.paths.root, runtime)
                return not runtime.closing.is_set() and status['database']['status'] == 'readable' and status['runner']['status'] == 'healthy'
            runtime.process_control = RuntimeProcessControl(process_ready)
            runtime.process_operations = ProcessOperations(runtime.process_control, runtime.self_account)
            app.register_blueprint(operations_bp)
            from scriptneko.services.translation_diagnostics import TranslationDiagnostics
            from scriptneko.adapters.persistence.translation_diagnostics import DiagnosticsUnitOfWork
            from scriptneko.adapters.diagnostic_files import ActiveDiagnosticFiles
            from scriptneko.adapters.http.translation_diagnostics import diagnostics_bp
            def diagnostic_handlers():
                with runtime.lock:
                    names = {runtime.api_logger: 'api', runtime.error_logger: 'errors'}
                    return {names[logger]: handler for logger, handler in runtime.loggers if logger in names}
            runtime.diagnostic_files = ActiveDiagnosticFiles(diagnostic_handlers, runtime.closing.is_set)
            runtime.translation_diagnostics = TranslationDiagnostics(
                partial(DiagnosticsUnitOfWork, paths.database), runtime.self_account, runtime.diagnostic_files)
            app.register_blueprint(diagnostics_bp)
            def job_error(error):
                return jsonify(success=False, error=str(error), code=error.code), {'not_found': 404, 'input': 400}.get(error.code, 409)
            app.register_error_handler(JobError, job_error)
            from scriptneko.formats import FormatError
            def format_error(error):
                from dataclasses import asdict
                return jsonify(success=False, error=str(error), diagnostic=asdict(error.diagnostic)), 400
            app.register_error_handler(FormatError, format_error)
            def edit_error(error):
                codes = {'invalid': 400, 'precondition': 428, 'not_found': 404, 'forbidden': 403,
                         'locked': 423, 'conflict': 409, 'operation_conflict': 409, 'role_forbidden': 403}
                return jsonify(success=False, error=str(error), code=error.code, current=error.current), codes[error.code]
            app.register_error_handler(EditError, edit_error)
            app.register_blueprint(projects_bp)
            from scriptneko.services.recipe_sources import RecipeSources
            from scriptneko.adapters.recipe_sources import RecipeSourceStorage
            from scriptneko.adapters.http.recipe_sources import recipe_sources_bp
            runtime.recipe_sources = RecipeSources(runtime.project_work, RecipeSourceStorage(paths.projects))
            app.register_blueprint(recipe_sources_bp)
            from scriptneko.services.recipe_previews import RecipePreviews
            from scriptneko.adapters.http.recipe_previews import recipe_previews_bp
            runtime.recipe_previews = RecipePreviews(runtime.project_work, runtime.templates.registry,
                lambda code: runtime.error_logger.error(code))
            app.register_blueprint(recipe_previews_bp)
            from scriptneko.services.recipes import Recipes
            from scriptneko.adapters.http.recipes import recipes_bp
            runtime.recipes = Recipes(runtime.project_work, runtime.recipe_store, runtime.templates.registry,
                runtime.templates.load_definitions)
            app.register_blueprint(recipes_bp)
            app.register_error_handler(ProjectError, project_error)
            from scriptneko.adapters.game_asset_projects import GameAssetProjects
            from scriptneko.adapters.game_asset_exports import GameAssetExports
            from scriptneko.adapters.http.game_assets import game_assets_bp
            runtime.game_asset_projects = GameAssetProjects(runtime)
            runtime.game_asset_exports = GameAssetExports(runtime.game_asset_projects)
            app.register_blueprint(game_assets_bp)
            from scriptneko.adapters.http.video_subtitles import video_subtitles_bp
            from scriptneko.adapters.persistence.video_subtitles import SubtitleWork
            from scriptneko.adapters.video_subtitle_media import VideoMedia
            from scriptneko.services.video_subtitles import VideoSubtitles
            runtime.video_subtitles = VideoSubtitles(partial(SubtitleWork, paths.database),
                                                     VideoMedia(runtime.game_asset_projects))
            app.register_blueprint(video_subtitles_bp)
            from scriptneko.adapters.native_graphic_preview import NativePreviews, routes as native_preview_routes
            from scriptneko.adapters.native_preview_policy import qualified_native_preview_pin
            runtime.native_graphic_previews = NativePreviews(runtime,partial(qualified_native_preview_pin,runtime))
            if initialize_database:
                runtime.native_graphic_previews.cleanup()
            app.register_blueprint(native_preview_routes(runtime.native_graphic_previews))
            from scriptneko.adapters.game_patch_releases import GamePatchReleases
            from scriptneko.adapters.http.game_patches import game_patches_bp
            runtime.game_patch_releases = GamePatchReleases(runtime)
            app.register_blueprint(game_patches_bp)
            from scriptneko.adapters.game_library import GameLibrary
            from scriptneko.adapters.http.game_library import game_library_bp
            runtime.game_library = GameLibrary(runtime)
            app.register_blueprint(game_library_bp)
            from scriptneko.adapters.local_game_launcher import LocalGameLauncher
            from scriptneko.adapters.http.game_launch import game_launch_bp
            runtime.game_launcher = LocalGameLauncher(paths.root / 'game-launcher',
                authorize=runtime.game_asset_projects.authorize,
                initial_directory=runtime.game_asset_projects.launch_directory,
                application_busy=lambda actor, project, *, exclude_operation=None: runtime.game_applications.pending(actor, project, exclude_operation=exclude_operation),
                executor=runtime.executor(1))
            from scriptneko.adapters.native_game_application import NativeGameApplications
            runtime.game_applications = NativeGameApplications(paths.root / 'game-application', runtime)
            app.register_blueprint(game_launch_bp)
            from scriptneko.adapters.local_graphic_editor import LocalGraphicEditor
            from scriptneko.adapters.http.local_graphic_editor import local_graphic_editor_bp
            runtime.local_graphic_editor = LocalGraphicEditor(paths.root / 'image-editor',
                graphics=runtime.project_graphics, authorize=runtime.game_asset_projects.authorize,
                executor=runtime.executor(1))
            app.register_blueprint(local_graphic_editor_bp)
            from scriptneko.services.chat import Chat
            from scriptneko.adapters.persistence.chat import ChatWork
            from scriptneko.adapters.http.chat import chat_bp, chat_account_bp
            runtime.chat = Chat(partial(ChatWork, paths.database), runtime.presence.emit_to_user,
                runtime.presence.is_online, lambda code: runtime.error_logger.error(code))
            app.register_blueprint(chat_bp)
            app.register_blueprint(chat_account_bp)
            runtime.presence.chat_delivery = runtime.chat.delivery_allowed
            from scriptneko.services.appearance_settings import AppearanceSettings
            from scriptneko.adapters.appearance_settings import AppearanceSettingsStore
            from scriptneko.adapters.appearance_images import AppearanceImages
            from scriptneko.adapters.appearance_transfer import AppearanceTransferStore
            from scriptneko.services.appearance_transfer import AppearanceTransfer
            appearance_images = AppearanceImages(paths.root / 'appearance-assets')
            runtime.appearance_settings = AppearanceSettings(
                AppearanceSettingsStore(runtime.appearance, config, appearance_images), runtime.self_account)
            appearance.install(app, registry=runtime.appearance, config=config,
                               administration=runtime.appearance_settings, images=appearance_images,
                               transfer=AppearanceTransfer(AppearanceTransferStore(runtime.appearance, appearance_images),
                                                           runtime.self_account))
            from secrets import token_hex as setup_operation_id
            from scriptneko.services.first_administrator import FirstAdministrator
            from scriptneko.services.installation_setup import InstallationSetup
            from scriptneko.services.appearance_presets import available_presets, customization_for
            from scriptneko.adapters.http.installation_setup import install as install_setup
            runtime.first_administrator = FirstAdministrator(
                partial(AccountsUnitOfWork, paths.database), generate_password_hash)
            def setup_preferences(user_id, language, preset):
                store = runtime.appearance_settings.store
                current = store.read()
                store.execute(user_id, dict(revision=current['revision'], operation_id=setup_operation_id(16),
                    values=dict(template=current['selected'], customization=customization_for(preset, current['customization']))))
            install_setup(app, InstallationSetup(runtime.first_administrator,
                lambda: runtime.localization.snapshot()['languages'], presets=available_presets,
                preferences=setup_preferences))
            from hashlib import sha256
            from flask import session
            from http_security import csrf_token

            def browser_identity():
                token = csrf_token()
                return {'browser_installation_id': runtime.server_id,
                        'ai_chat_enabled': runtime.config.get('AI_CHAT_ENABLED') is True,
                        'browser_guest_id': sha256(token.encode()).hexdigest() if token and not session.get('user_id') else ''}

            app.context_processor(browser_identity)

            @app.errorhandler(404)
            def missing_browser_page(error):
                if (request.method == 'GET' and request.endpoint is None
                        and not request.path.startswith(('/api/', '/static/', '/.well-known/', '/oauth/', '/mcp'))
                        and request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'text/html'):
                    from flask import render_template
                    return render_template('@host/runtime/project-unavailable.html',
                                           status_code=404, general=True), 404
                return error
            from scriptneko.services.plugin_administration import PluginAdministration
            from scriptneko.adapters.plugin_administration import PluginAdministrationAdapter
            runtime.plugin_administration = PluginAdministration(
                PluginAdministrationAdapter(runtime.plugins, runtime.config,
                    game_assets=runtime.game_assets, formats=runtime.templates.registry), runtime.self_account)
            from scriptneko.services.plugin_actions import PluginActions
            from scriptneko.adapters.plugin_actions import PluginActionsAdapter
            from scriptneko.adapters.persistence.plugin_actions import PluginActionsWork
            runtime.plugin_actions = PluginActions(PluginActionsAdapter(runtime.plugins),
                partial(PluginActionsWork, paths.database), runtime.self_account.authorize_credentials)
            from scriptneko.services.plugin_packages import PluginPackages
            from scriptneko.adapters.plugin_packages import PluginPackagesAdapter
            runtime.plugin_packages = PluginPackages(PluginPackagesAdapter(runtime.plugins, runtime.config,
                formats=runtime.templates.registry, game_assets=runtime.game_assets), runtime.self_account)
            app.register_blueprint(create_plugin_blueprint(manager=runtime.plugins,
                administration=runtime.plugin_administration, actions=runtime.plugin_actions, packages=runtime.plugin_packages))
            from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers
            from scriptneko.adapters.http.project_packages import project_packages_bp, install_limits as install_package_limits
            runtime.project_packages = ProjectPackageTransfers(runtime)
            app.register_blueprint(project_packages_bp)
            install_package_limits(app)
            from scriptneko.services.ai_team import AiTeam
            from scriptneko.adapters.persistence.ai_team import AiTeamWork
            from scriptneko.adapters.ai_team_provider import AiTeamProvider
            from scriptneko.adapters.ai_team_runner import AiTeamRunner
            from scriptneko.adapters.http.ai_team import ai_team_bp, install_limits as install_team_limits
            runtime.ai_team_provider = AiTeamProvider(runtime.plugins, runtime.config,
                graphic_evidence=runtime.ai_graphics,graphics_actions=runtime.graphics_actions)
            def ai_team_changed(pid,rid):
                runtime.presence.emit('ai_team_changed',{'run_id':rid},project_id=pid,guests=True)
                runtime.presence.publish(pid)
            runtime.ai_team = AiTeam(partial(AiTeamWork, paths.database),
                runtime.project_configuration, runtime.ai_team_provider.prepare,
                runtime.edits, runtime.tasks,
                changed=ai_team_changed,graphics_actions=runtime.graphics_actions)
            from scriptneko.adapters.graphic_ai_provider import GraphicAiProvider
            from scriptneko.services.graphic_ai_workflow import GraphicAiWorkflow
            runtime.graphic_ai_provider = GraphicAiProvider(runtime.plugins, runtime.config,
                partial(AiTeamWork, paths.database),runtime.project_graphics,runtime.graphic_image_edit_provider)
            runtime.graphic_ai_workflow = GraphicAiWorkflow(runtime.ai_team,
                runtime.graphic_image_edits,runtime.graphic_ai_provider)
            runtime.ai_team.graphics_workflow = runtime.graphic_ai_workflow
            runtime.graphic_image_edits.workflow_gate = runtime.graphic_ai_workflow.image_dispatch_gate
            with phase(startup_timings, 'factory.team_recovery'):
                runtime.ai_team.recover(interrupted=True)
            runtime.ai_team_runner = AiTeamRunner(runtime, runtime.ai_team, runtime.ai_team_provider)
            from scriptneko.services.ai_team_presence import AiTeamPresence
            from scriptneko.adapters.persistence.ai_team_presence import AiTeamPresenceWork
            runtime.ai_team_presence = AiTeamPresence(partial(AiTeamPresenceWork, paths.database),
                changed=runtime.presence.publish)
            runtime.presence.ai_participants = runtime.ai_team_presence.snapshot
            app.register_blueprint(ai_team_bp)
            install_team_limits(app)
            from scriptneko.services.project_automation import ProjectAutomation
            from scriptneko.adapters.persistence.project_automation import AutomationRepository
            from scriptneko.adapters.project_automation_actions import AutomationActions
            from scriptneko.adapters.project_automation_runner import ProjectAutomationRunner
            from scriptneko.adapters.http.project_automation import automation_bp, install_limits as install_automation_limits
            def automation_changed(pid,rid):
                runtime.presence.emit('project_automation_changed',{'run_id':rid},project_id=pid,guests=False)
            runtime.project_automation=ProjectAutomation(partial(AiTeamWork,paths.database),AutomationActions(runtime),
                changed=automation_changed,repository=AutomationRepository,budget_limits=lambda:runtime.config.get('AI_CHAT_LIMITS'))
            runtime.ai_team.automation=runtime.project_automation
            runtime.graphic_image_edits.automation=runtime.project_automation
            with phase(startup_timings, 'factory.automation_recovery'):
                runtime.project_automation.recover(interrupted=True)
            runtime.project_automation_runner=ProjectAutomationRunner(runtime,runtime.project_automation)
            app.register_blueprint(automation_bp)
            install_automation_limits(app)
            from scriptneko.services.dialogue_tags import DialogueTags
            from scriptneko.adapters.persistence.dialogue_tags import DialogueTagsWork
            from scriptneko.adapters.http.dialogue_tags import dialogue_tags_bp, install_limits as install_tag_limits
            runtime.dialogue_tags = DialogueTags(partial(DialogueTagsWork, paths.database),
                changed=lambda pid, eid=None: runtime.presence.emit('dialogue_tags_changed',
                    {'entry_id': eid}, project_id=pid, guests=True))
            app.register_blueprint(dialogue_tags_bp)
            install_tag_limits(app)
            from scriptneko.services.ai_assistant import AiAssistant
            from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
            from scriptneko.adapters.provider_snapshots import ProviderSnapshots
            from scriptneko.adapters.ai_assistant_provider import AiAssistantProvider
            from scriptneko.adapters.ai_assistant_runner import AiAssistantRunner
            from scriptneko.adapters.http.ai_assistant import ai_assistant_bp, install_limits as install_assistant_limits
            runtime.ai_assistant_provider = AiAssistantProvider(runtime.provider_snapshots)
            runtime.ai_assistant = AiAssistant(partial(AiAssistantWork, paths.database),
                runtime.project_configuration, runtime.ai_assistant_provider,
                lambda: runtime.config.get('AI_CHAT_ENABLED') is True,
                tags=runtime.dialogue_tags,
                budget_limits=lambda:runtime.config.get('AI_CHAT_LIMITS'),
                defaults=lambda:runtime.config.get('AI_CHAT_DEFAULTS'))
            from scriptneko.services.ai_assistant_facts import AiAssistantFacts
            from scriptneko.adapters.persistence.ai_assistant_facts import AiAssistantFactsWork
            from scriptneko.services.ai_assistant_changes import AiAssistantChanges
            runtime.ai_assistant.read_tools = AiAssistantFacts(partial(AiAssistantFactsWork, paths.database),
                lambda uid,pid:runtime.ai_assistant.authorize(uid,pid,enabled=True))
            runtime.ai_assistant.actions = AiAssistantChanges(runtime.edits)
            from scriptneko.services.graphics_ai import GraphicsAI
            from scriptneko.adapters.provider_images import prepare_provider_image
            runtime.ai_assistant.graphics = runtime.ai_graphics
            with phase(startup_timings, 'factory.assistant_recovery'):
                runtime.ai_assistant.recover(interrupted=True)
            runtime.ai_assistant_runner = AiAssistantRunner(runtime, runtime.ai_assistant, runtime.ai_assistant_provider)
            app.register_blueprint(ai_assistant_bp)
            install_assistant_limits(app)
            from scriptneko.services.character_gender import CharacterGenderChecks
            from scriptneko.adapters.persistence.character_gender import CharacterGenderWork
            from scriptneko.adapters.character_gender_provider import CharacterGenderProvider
            from scriptneko.adapters.http.character_gender import character_gender_bp
            runtime.character_gender = CharacterGenderChecks(
                partial(CharacterGenderWork, paths.database), runtime.project_configuration,
                CharacterGenderProvider(runtime.provider_snapshots), runtime.executor(1).submit,
                budget_limits=lambda: runtime.config.get('AI_CHAT_LIMITS'),
                stopping=runtime.closing.is_set)
            runtime.character_gender.recover()
            app.register_blueprint(character_gender_bp)
            from scriptneko.services.support_diagnostics import SupportDiagnostics
            from scriptneko.adapters.support_diagnostics import SupportChecks
            from scriptneko.adapters.persistence.support_diagnostics import SupportDiagnosticWork
            from scriptneko.adapters.http.support_diagnostics import support_diagnostics_bp, install_limits as install_support_limits
            runtime.support_diagnostics = SupportDiagnostics(partial(SupportDiagnosticWork, paths.database),
                runtime.self_account, SupportChecks(runtime), runtime.executor(1), stopping=runtime.closing.is_set)
            with phase(startup_timings, 'factory.support_recovery'):
                runtime.support_diagnostics.recover()
            app.register_blueprint(support_diagnostics_bp)
            install_support_limits(app)
            from copy import deepcopy
            def mcp_configuration():
                with config.lock:
                    return {**deepcopy(config.get('MCP')), 'epoch': config.get('MCP_EPOCH')}
            runtime.mcp_config_getter = mcp_configuration
            from scriptneko.services.mcp_oauth import McpOAuthService
            from scriptneko.adapters.persistence.mcp_oauth import McpOAuthWork
            from scriptneko.adapters.http.mcp_client_metadata import ClientMetadataFetcher
            from scriptneko.adapters.http.mcp_oauth import install as install_mcp_oauth
            runtime.mcp_oauth = McpOAuthService(partial(McpOAuthWork, paths.database),
                settings_getter=mcp_configuration, client_metadata_fetcher=ClientMetadataFetcher())
            install_mcp_oauth(app, runtime.mcp_oauth)
            from scriptneko.services.mcp_workspace import McpWorkspace
            runtime.mcp_workspace = McpWorkspace(projects=runtime.projects,
                dialogue_queries=runtime.dialogue_queries, file_catalog=runtime.file_catalog,
                glossary=runtime.glossary, tasks=runtime.tasks, statistics=runtime.statistics,
                discussion=runtime.discussion, authorize=runtime.mcp_oauth.revalidate)
            from scriptneko.services.mcp_mutations import McpMutations
            from scriptneko.services.mcp_tools import McpTools
            from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
            def mcp_command_services(principal, project_id, deadline):
                def guarded(factory):
                    return guarded_work(factory, runtime.mcp_oauth, principal, project_id, deadline=deadline)
                return dict(
                    edits=EditService(guarded(runtime.edits.unit_of_work), runtime.edits.validate, runtime.edits.deliver),
                    glossary=Glossary(guarded(runtime.glossary.work)),
                    tasks=Tasks(guarded(runtime.tasks.work), runtime.tasks.publish,
                        archives=runtime.tasks.archives, media=runtime.tasks.media,
                        notifications_changed=runtime.tasks.notifications_changed),
                )
            runtime.mcp_mutations = McpMutations(mcp_command_services, runtime.mcp_oauth.revalidate)
            from scriptneko.services.mcp_ai_team import McpAiTeam
            def mcp_team_command(principal, project_id, deadline):
                guarded = guarded_work(runtime.ai_team.work, runtime.mcp_oauth,
                    principal, project_id, deadline=deadline)
                def team_work(*, write=False):
                    # Snapshot reads and image decoding do not reserve a writer.
                    # Every publication and receipt replay still uses the OAuth
                    # guard on its canonical writer transaction.
                    return guarded(write=True) if write else runtime.ai_team.work()
                return AiTeam(team_work, runtime.project_configuration,
                    runtime.ai_team_provider.prepare, runtime.edits, runtime.tasks,
                    changed=runtime.ai_team.changed,graphics_actions=runtime.graphics_actions)
            runtime.mcp_ai_team = McpAiTeam(runtime.ai_team, mcp_team_command, runtime.mcp_oauth.revalidate)
            from scriptneko.services.mcp_dialogue_tags import McpDialogueTags
            def mcp_tag_command(principal, project_id, deadline):
                return DialogueTags(guarded_work(runtime.dialogue_tags.work, runtime.mcp_oauth,
                    principal, project_id, deadline=deadline), changed=runtime.dialogue_tags.changed)
            runtime.mcp_dialogue_tags = McpDialogueTags(runtime.dialogue_tags,
                mcp_tag_command, runtime.mcp_oauth.revalidate)
            from scriptneko.services.mcp_graphics import McpGraphics
            def mcp_graphics_command(principal, project_id, deadline):
                return ProjectGraphics(guarded_work(runtime.project_graphics.work, runtime.mcp_oauth,
                    principal, project_id, deadline=deadline), runtime.project_graphics.images,
                    tasks=runtime.project_graphics.tasks_service, changed=runtime.project_graphics.changed,
                    notifications_changed=runtime.project_graphics.notifications_changed)
            from copy import copy
            def mcp_image_edits(principal,project_id,deadline):
                bound=copy(runtime.graphic_image_edits)
                bound.work=guarded_work(runtime.graphic_image_edits.work,runtime.mcp_oauth,
                    principal,project_id,deadline=deadline)
                return bound
            runtime.mcp_graphics = McpGraphics(runtime.project_graphics,
                mcp_graphics_command, runtime.mcp_oauth.revalidate, prepare_image=prepare_provider_image,
                actions=runtime.graphics_actions,uploads=runtime.graphic_uploads,
                uploads_factory=lambda principal,pid,deadline:GraphicsUploads(mcp_graphics_command(principal,pid,deadline)),
                image_edits=runtime.graphic_image_edits,image_edits_factory=mcp_image_edits)
            runtime.mcp_tools = McpTools(runtime.mcp_workspace, runtime.mcp_mutations,
                runtime.mcp_ai_team, runtime.mcp_dialogue_tags, runtime.mcp_graphics)
            from scriptneko.adapters.mcp_server import McpServer
            runtime.mcp_server = McpServer(mcp_configuration, runtime.mcp_oauth,
                runtime.mcp_tools, app_context=runtime.context)
            from flask import Response
            def mcp_endpoint():
                return Response.from_app(runtime.mcp_server, request.environ)
            mcp_endpoint._access_policy = 'mcp-protocol'
            app.add_url_rule('/mcp', 'mcp_endpoint', mcp_endpoint,
                methods=['GET', 'POST', 'DELETE'])
            # Install endpoint body limits before security reads the JSON body.
            http_security.install(app, sessions=runtime.sessions)
            access_policy.install(app)
            http_security.install_body_validation(app)
            app.register_blueprint(editor_bp)
            app.register_blueprint(translator_bp)
            install_pages(app, dashboard=runtime.dashboard)
            app.wsgi_app = http_security.TrustedProxyScheme(app.wsgi_app, settings.trusted_proxy_networks)
            # Package recovery can immediately resume a large detached snapshot
            # and hold the installation writer boundary. Complete synchronous
            # startup recovery first, before scheduling those workers.
            with phase(startup_timings, 'factory.package_recovery'):
                runtime.project_packages.recover()
    except BaseException:
        runtime.close()
        raise
    return app
