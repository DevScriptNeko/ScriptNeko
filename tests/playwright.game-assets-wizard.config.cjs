'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20353;
process.env.SCRIPTNEKO_GAME_ASSETS_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_game_assets_wizard_ui.cjs'],workers:1,retries:0,
 timeout:150000,reporter:'list',outputDir:process.env.SCRIPTNEKO_TEST_OUTPUT_DIR || path.join(root,'.artifacts/game-assets-wizard'),
 use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{command:'"'+python+'" tests/edit_preview.py --synthetic-game-assets --port '+port,cwd:root,
  url:process.env.SCRIPTNEKO_GAME_ASSETS_UI_ORIGIN+'/__fixture_health',reuseExistingServer:process.env.SCRIPTNEKO_TEST_REUSE_SERVER==='1',
  timeout:180000,stdout:'ignore',stderr:'ignore'}});
