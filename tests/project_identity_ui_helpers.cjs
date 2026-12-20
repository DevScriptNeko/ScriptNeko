// Trusted setup for disposable browser fixtures; never loaded by the host.
async function installProjectFixtures(page) {
    await page.addInitScript(() => {
        window.fixtureProjectId = async folder => {
            // Both dashboard and editor fixtures use this helper. Do not
            // depend on a dashboard-only function or assume a single page.
            let offset = 0;
            while (true) {
                const page = await scriptNekoApi.request(`/api/v1/projects?limit=100&offset=${offset}`);
                const project = page.items.find(project => project.folder === folder);
                if (project) return project.id;
                offset += page.items.length;
                if (!page.items.length || offset >= page.total) throw new Error('Unknown fixture project');
            }
        };
        window.fixtureReviewDestination = async label => {
            const slash = label.indexOf('/');
            if (slash < 1) throw new Error('Invalid fixture file label');
            return {project_id:await fixtureProjectId(label.slice(0, slash)), file_key:label.slice(slash+1)};
        };
    });
}
module.exports = {installProjectFixtures};
