// SPDX-License-Identifier: GPL-3.0-only
const path=require('node:path');
module.exports={testDir:__dirname,testMatch:'test_manual_site_ui.cjs',timeout:45000,workers:1,fullyParallel:false,reporter:[['list'],['json',{outputFile:path.resolve(__dirname,'../.artifacts/docs-site-20261026/playwright-results.json')}]],outputDir:path.resolve(__dirname,'../.artifacts/docs-site-20261026/browser-output'),use:{browserName:'chromium',headless:true,trace:'retain-on-failure'}};
