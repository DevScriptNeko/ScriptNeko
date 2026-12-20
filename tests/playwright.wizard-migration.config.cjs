'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20330;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
process.env.SCRIPTNEKO_TEST_PYTHON=python;
module.exports=defineConfig({
    testDir:__dirname,fullyParallel:false,workers:1,retries:0,timeout:60000,
    outputDir:path.join(root,'.artifacts/wizard-migration'),reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure',browserName:'chromium'},
    projects:[
        {name:'wizard-recovery',testMatch:'test_admin_workflows_ui.cjs',grep:/project wizard resumes uploaded draft|wizard retries a lost upload|wizard historical recovery|wizard refuses to upload|wizard account and installation switches|wizard writes use an exclusive browser lock|wizard keeps failed configuration|wizard keeps its configuration revision|late folder hints/},
        {name:'wizard-layout',testMatch:'test_workspace_projects_design_ui.cjs',grep:/manual and AI wizard paths/},
        {name:'wizard-access',testMatch:'test_multiuser_workflow_ui.cjs',grep:/manual creation keeps private access/}
    ],
    // The fixture uses temporary data, copied plugin catalogues and copied themes.
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}
});
