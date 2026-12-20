'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path'),root=path.resolve(__dirname,'..'),port=20349;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:'test_project_packages_ui.cjs',fullyParallel:false,workers:1,retries:0,timeout:60000,
 outputDir:path.join(root,'.artifacts/project-packages-ui'),reporter:[['list']],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1050}}},{name:'mobile',use:{browserName:'chromium',viewport:{width:390,height:950}}}],
 webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
