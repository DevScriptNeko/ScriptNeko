'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20378;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=process.env.SCRIPTNEKO_TEST_PYTHON || path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
const artifacts=path.resolve(workspace,process.env.SCRIPTNEKO_SECURITY_UI_ARTIFACT_DIR || '.artifacts/security-ui');
module.exports=defineConfig({testDir:'.',testMatch:['test_security_xss_ui.cjs','test_mcp_settings_ui.cjs'],workers:1,fullyParallel:false,retries:0,timeout:60000,
    outputDir:path.join(artifacts,'browser'),reporter:[['list'],['json',{outputFile:path.join(artifacts,'results.json')}]],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{cwd:workspace,command:'"'+python+'" tests/security_xss_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__audit_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});
