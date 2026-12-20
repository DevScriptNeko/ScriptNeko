'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20387;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=process.env.SCRIPTNEKO_TEST_PYTHON||path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:'.',testMatch:['test_ai_assistant_ui.cjs'],workers:1,retries:0,timeout:60000,
 outputDir:'../.artifacts/ai-assistant-ui',reporter:[['list'],['json',{outputFile:path.join(workspace,'.artifacts/ai-assistant-ui-results.json')}]],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{cwd:workspace,command:'"'+python+'" tests/edit_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
