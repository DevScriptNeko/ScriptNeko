// An explicit acceptance gate, separate from routine UI regression.
const path = require('node:path');
const {defineConfig} = require('@playwright/test');
const root = path.resolve(__dirname, '..');
const config = require(path.join(root, 'playwright.config.cjs'));
module.exports = defineConfig({...config, testDir:path.join(root, 'tests'),
    testMatch:['test_dashboard_scale_ui.cjs'], timeout:420000,
    outputDir:path.join(root, '.artifacts/dashboard-scale-ui'),
    webServer:[{...config.webServer[1], cwd:root}]});
