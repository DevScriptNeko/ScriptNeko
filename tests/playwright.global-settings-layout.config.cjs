'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20422;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_global_settings_layout_ui.cjs','test_ai_assistant_settings_ui.cjs'],
    workers:1,retries:0,timeout:120000,outputDir:path.join(root,'.artifacts/global-settings-layout'),
    reporter:[['list']],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}});
