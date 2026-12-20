'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20390;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:'test_game_directory_store.cjs',workers:1,
    retries:0,timeout:30000,reporter:'list',outputDir:path.resolve(__dirname,'../.artifacts/game-directory-store/playwright'),
    use:{headless:true,browserName:'chromium',channel:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:'http://127.0.0.1:'+port+'/__fixture_health',reuseExistingServer:false,
        timeout:90000,stdout:'ignore',stderr:'ignore'}});
