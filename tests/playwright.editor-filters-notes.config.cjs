'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20326;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:'.',
    testMatch:['test_compact_editor_files_ui.cjs','test_dialogue_queries_ui.cjs',
        'test_file_catalog_ui.cjs','test_personal_notes_ui.cjs','test_editor_filters_notes_design_ui.cjs'],
    grep:/compact file|advanced filters|late filter|filter errors|edited-by names|saved translations refresh|filter keyboard|catalogue keyboard keeps selection|notes|note|filter design/,
    workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:'../.artifacts/editor-filters-notes',reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{cwd:workspace,command:'"'+python+'" tests/edit_preview.py --port '+port,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}
});
