// SPDX-License-Identifier: GPL-3.0-only
const path=require('node:path');
const root=path.resolve(__dirname,'..');
module.exports={testDir:__dirname,testMatch:'test_manual_site_ui.cjs',timeout:45000,workers:1,fullyParallel:false,reporter:[['list'],['json',{outputFile:path.resolve(__dirname,'../.artifacts/docs-site-20261026/playwright-results.json')}]],outputDir:path.resolve(__dirname,'../.artifacts/docs-site-20261026/browser-output'),use:{browserName:'chromium',headless:true,trace:'retain-on-failure'}};
if (!process.env.SCRIPTNEKO_MANUAL_PREVIEW) {
    module.exports.webServer = {
        cwd:root, command:'python -m http.server 20599 --bind 127.0.0.1 --directory docs/site',
        url:'http://127.0.0.1:20599/', reuseExistingServer:!process.env.CI
    };
}
