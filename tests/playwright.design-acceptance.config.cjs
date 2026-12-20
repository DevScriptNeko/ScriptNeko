'use strict';
const path=require('node:path');
const {defineConfig}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),port=20531;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
module.exports=defineConfig({testDir:__dirname,
    testMatch:['test_collaboration_design_ui.cjs','test_editor_task_reply_drafts_ui.cjs','test_shared_design_ui.cjs','test_workspace_projects_design_ui.cjs','test_editor_workspace_design_ui.cjs'],
    workers:1,retries:0,timeout:120000,outputDir:path.join(root,'.artifacts/design-acceptance'),
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});
