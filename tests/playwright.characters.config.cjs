'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const port=20274;
process.env.SCRIPTNEKO_CHARACTERS_ORIGIN='http://127.0.0.1:'+port;
const python=path.resolve(process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:'.',testMatch:'test_project_characters_ui.cjs',workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:'../.artifacts/characters-ui',use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{cwd:path.resolve(__dirname,'..'),command:'"'+python+'" tests/characters_preview.py --port '+port,
        url:process.env.SCRIPTNEKO_CHARACTERS_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}
});
