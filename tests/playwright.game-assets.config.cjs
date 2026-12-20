'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_game_assets_ui.cjs'],fullyParallel:false,
 workers:1,retries:0,timeout:30000,reporter:'list',outputDir:path.resolve(__dirname,'../.artifacts/game-assets-ui'),
 use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'}});
