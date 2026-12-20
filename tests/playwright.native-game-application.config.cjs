'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path'),root=path.resolve(__dirname,'..'),port=20391;
process.env.SCRIPTNEKO_NATIVE_APPLICATION_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:'test_native_game_application_ui.cjs',workers:1,
    retries:0,timeout:60000,reporter:'list',outputDir:path.join(root,'.artifacts/native-game-application-ui/playwright'),
    use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_NATIVE_APPLICATION_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:90000,stdout:'ignore',stderr:'ignore'}});
