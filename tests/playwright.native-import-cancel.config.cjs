'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20384;
process.env.SCRIPTNEKO_NATIVE_FOLDER_INTAKE_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_game_assets_ui.cjs','test_native_folder_intake_ui.cjs'],
    grep:/imports stream progress|interrupted part upload|closing and resetting|cancel stops|unconfirmed cancellation|publication winning|complete wizard keeps Cancel/,
    workers:1,retries:0,timeout:45000,reporter:'list',outputDir:path.join(root,'.artifacts/native-import-cancel-ui'),
    use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_NATIVE_FOLDER_INTAKE_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}});
