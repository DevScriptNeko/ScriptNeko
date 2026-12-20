'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20418;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:'.',testMatch:['test_mcp_tunnel_ui.cjs'],workers:1,retries:0,timeout:60000,
    outputDir:'../.artifacts/mcp-tunnel-ui',reporter:[['list'],['json',{outputFile:path.join(workspace,'.artifacts','mcp-tunnel-ui-results.json')}]],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{cwd:workspace,command:'"'+python+'" tests/mcp_settings_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__audit_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});
