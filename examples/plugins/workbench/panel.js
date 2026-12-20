/* Works on the editor and translator using only the public browser SDK. */
ScriptNeko.register('workbench', host => {
    const body = host.mount(host.t('panel.title'));
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = host.t('panel.documents');
    const output = document.createElement('pre');
    body.append(button, output);
    host.on('i18n:changed',()=>{button.textContent=host.t('panel.documents');});
    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            /** @type {{items:Array<{file_key:string}>}} */
            const result = await host.action('documents');
            output.textContent = result.items.map(item => item.file_key).join('\n') || host.t('panel.empty');
        } catch (error) { output.textContent = error instanceof Error ? error.message : String(error); }
        finally { button.disabled = false; }
    });
});
