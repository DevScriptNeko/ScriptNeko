'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20332;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:'.',testMatch:['test_editor_filters_notes_design_ui.cjs','test_personal_notes_ui.cjs'],
    grep:/notes redesign|compact notes show|blocked note storage|unreadable storage|corrupt current note|guest notes survive|two tabs preserve|legacy import is explicit|v2 note recovery|different installation/,
    workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:'../.artifacts/notes-compact',reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{cwd:workspace,command:'"'+python+'" tests/edit_preview.py --port '+port,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}
});
