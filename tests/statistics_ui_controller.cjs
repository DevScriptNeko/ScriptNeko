'use strict';

// Capture the real read-owner contract before page scripts mount it. Refresh
// lifecycle/race coverage does not require a removed user-facing button.
async function captureStatistics(page) {
    await page.addInitScript(() => {
        let current;
        Object.defineProperty(window, 'ScriptNekoEditorStatistics', {
            configurable: true,
            get: () => current,
            set(value) {
                current = Object.freeze({...value, create(ports) {
                    const controller = value.create(ports);
                    window.fixtureStatisticsController = controller;
                    return controller;
                }});
            }
        });
    });
}
const refreshStatistics = page => page.evaluate(() => {void window.fixtureStatisticsController.refresh();});
module.exports = {captureStatistics, refreshStatistics};
