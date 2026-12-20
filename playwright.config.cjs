const { defineConfig } = require('@playwright/test');
const path = require('node:path');
const python = path.resolve(process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
process.env.SCRIPTNEKO_V3_UI_ORIGIN = 'http://127.0.0.1:20136';

module.exports = defineConfig({
  testDir: './tests',
  testMatch: ['test_editor_group_read_failure_ui.cjs', 'test_editor_read_lifecycle_ui.cjs', 'test_multiuser_workflow_ui.cjs', 'test_editor_remaining_lifecycle_ui.cjs', 'test_editor_overlay_lifecycle_ui.cjs', 'test_editor_hook_lifecycle_ui.cjs', 'test_editor_editing_lifecycle_ui.cjs', 'test_editor_tasks_lifecycle_ui.cjs', 'test_dialogue_linked_tasks_ui.cjs', 'test_editor_batch_lifecycle_ui.cjs', 'test_editor_download_lifecycle_ui.cjs', 'test_editor_glossary_lifecycle_ui.cjs', 'test_editor_project_tools_lifecycle_ui.cjs', 'test_editor_lifecycle_ui.cjs', 'test_editor_media_lifecycle_ui.cjs', 'test_appearance_settings_ui.cjs', 'test_plugin_settings_ui.cjs', 'test_task_notifications_ui.cjs', 'test_review_mobile_ui.cjs', 'test_review_comment_pages_ui.cjs', 'test_comment_pages_ui.cjs', 'test_task_replies_ui.cjs', 'test_tasks_list_ui.cjs', 'test_glossary_transfer_ui.cjs', 'test_replace_scope_ui.cjs', 'test_self_account_form_ui.cjs', 'test_dashboard_list_ui.cjs', 'test_recipe_sources_ui.cjs', 'test_format_workspace_ui.cjs', 'test_translator_list_ui.cjs', 'test_theme_migration_ui.cjs', 'test_queue_starts_ui.cjs', 'test_queue_controls_ui.cjs', 'test_job_submissions_ui.cjs', 'test_job_controls_ui.cjs', 'test_translation_previews_ui.cjs', 'test_translation_diagnostics_ui.cjs', 'test_process_operations_ui.cjs', 'test_global_settings_ui.cjs', 'test_translation_subtabs_ui.cjs', 'test_sessions_ui.cjs', 'test_self_account_ui.cjs', 'test_overlay_windows_ui.cjs', 'test_dialogue_translation_ui.cjs', 'test_glossary_ui.cjs', 'test_browser_hook_ui.cjs', 'test_device_connections_ui.cjs', 'test_review_edits_ui.cjs', 'test_batch_edits_ui.cjs', 'test_project_features_ui.cjs', 'test_guest_policy_ui.cjs', 'test_project_exports_ui.cjs', 'test_file_catalog_ui.cjs', 'test_editor_file_selection_ui.cjs', 'test_luna_compact_ui.cjs', 'test_review_discussion_ui.cjs', 'test_tasks_ui.cjs', 'test_guest_access_ui.cjs', 'test_project_links_ui.cjs', 'test_guest_link_ui_bounds.cjs', 'test_speaker_avatars_ui.cjs', 'test_personal_notes_ui.cjs', 'test_history_info_ui.cjs', 'test_project_list_ui.cjs', 'test_project_settings_ui.cjs', 'test_statistics_ui.cjs', 'test_notifications_presence_ui.cjs', 'test_file_workflow_ui.cjs', 'test_dialogue_queries_ui.cjs', 'test_admin_workflows_ui.cjs', 'test_collaboration_ui.cjs', 'test_translation_memory_ui.cjs', 'test_edit_conflicts_ui.cjs', 'test_document_transfers_ui.cjs', 'test_jobs_ui.cjs', 'test_plugin_extension_ui.cjs', 'test_frontend_ui.cjs', 'test_themes_ui.cjs', 'test_editor_preferences_ui.cjs', 'test_project_command_identity_ui.cjs', 'test_v3_workspace_ui.cjs', 'test_tasks_v3_ui.cjs', 'test_v3_statistics_ui.cjs', 'test_v3_configuration_ui.cjs', 'test_v3_project_creation_ui.cjs', 'test_workspace_i18n_ui.cjs', 'test_v3_editor_modules_ui.cjs', 'test_v3_startup_ui.cjs', 'test_dialogue_refresh_ui.cjs', 'test_v3_glossary_transfer_ui.cjs', 'test_v3_sidebar_navigation_ui.cjs', 'test_tasks_presentation_ui.cjs', 'test_project_queue_scopes_ui.cjs', 'test_v3_home_presentation_ui.cjs', 'test_v3_settings_layout_ui.cjs', 'test_workspace_translator_ui.cjs', 'test_v3_editor_layout_ui.cjs', 'test_v3_overlay_layout_ui.cjs', 'test_v3_glossary_presentation_ui.cjs', 'test_v3_task_activity_presentation_ui.cjs', 'test_v3_project_cards_ui.cjs', 'test_v3_workspace_compaction_ui.cjs', 'test_localization_modules_ui.cjs', 'test_project_cover_ui.cjs', 'test_tasks_polls_ui.cjs', 'test_editor_character_gender_ui.cjs', 'test_prompt_layers_ui.cjs', 'test_wizard_languages_ui.cjs'],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  outputDir: '.artifacts/playwright',
  reporter: [['list']],
  use: { headless: true },
  webServer: [{
    command: '"' + python + '" tests/plugin_preview.py --port 20135',
    url: 'http://127.0.0.1:20135/__fixture_health',
    // Never attach tests to a pre-existing server, even on a developer machine.
    reuseExistingServer: false,
    timeout: 30_000,
  }, {
    command: '"' + python + '" tests/edit_preview.py --port 20136',
    url: 'http://127.0.0.1:20136/__fixture_health',
    reuseExistingServer: false,
    timeout: 30_000,
  }],
});
