// Immediate fixture setup only. Actual forms must retain their opening revision.
async function writeProjectConfiguration(page, folder, values) {
    return page.evaluate(async ({folder, values}) => {
        const current = await readProjectConfiguration((await listAccessProjects()).find(project => project.folder === folder).id);
        return scriptNekoApi.request('/api/v1/projects/' + encodeURIComponent(current.id) + '/configuration', {
            method: 'PATCH', json: {...values, revision: current.revision}
        });
    }, {folder, values});
}
module.exports = {writeProjectConfiguration};
