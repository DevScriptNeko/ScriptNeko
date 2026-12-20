'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20330;
process.env.SCRIPTNEKO_VNDB_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:'test_vndb_integration_ui.cjs',
    grep:/new project prepares VNDB|new project mapping|new project restores frozen|new project retries a failed/,
    workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:path.join(root,'.artifacts/wizard-collections-20261008/vndb-cache'),reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{cwd:root,command:'"'+python+'" tests/vndb_preview.py --port '+port,
        url:process.env.SCRIPTNEKO_VNDB_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}});
