'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const port=20505;process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.resolve(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:'.',testMatch:'test_guest_link_ui_bounds.cjs',workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:'../.artifacts/guest-link-ui-bounds-20261008/browser',reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:path.resolve(__dirname,'..'),url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
