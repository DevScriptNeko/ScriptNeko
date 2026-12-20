'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const port=20237;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.resolve(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:'./tests',testMatch:['test_v3_workspace_ui.cjs','test_tasks_v3_ui.cjs','test_v3_statistics_ui.cjs','test_v3_configuration_ui.cjs','test_v3_project_creation_ui.cjs','test_workspace_i18n_ui.cjs','test_v3_editor_modules_ui.cjs','test_v3_startup_ui.cjs', 'test_dialogue_refresh_ui.cjs', 'test_v3_glossary_transfer_ui.cjs', 'test_v3_sidebar_navigation_ui.cjs', 'test_tasks_presentation_ui.cjs', 'test_project_queue_scopes_ui.cjs', 'test_v3_home_presentation_ui.cjs', 'test_v3_settings_layout_ui.cjs', 'test_workspace_translator_ui.cjs', 'test_v3_editor_layout_ui.cjs', 'test_v3_overlay_layout_ui.cjs', 'test_v3_glossary_presentation_ui.cjs', 'test_v3_task_activity_presentation_ui.cjs', 'test_v3_project_cards_ui.cjs', 'test_v3_workspace_compaction_ui.cjs', 'test_localization_modules_ui.cjs', 'test_project_cover_ui.cjs', 'test_project_draft_badge_ui.cjs', 'test_sidebar_initial_layout_ui.cjs', 'test_editor_clarity_ui.cjs'],
    fullyParallel:false,workers:1,retries:0,timeout:60000,
    outputDir:'.artifacts/v3-acceptance',reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}},{name:'firefox',use:{browserName:'firefox'}},{name:'webkit',use:{browserName:'webkit'}}],
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}
});
