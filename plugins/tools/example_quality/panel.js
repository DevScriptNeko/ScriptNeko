ScriptNeko.register('example_quality', host => {
    const panel = host.mount(host.t('panel.title'));
    const input = document.createElement('textarea'); input.rows = 3;
    input.style.cssText = 'width:100%;box-sizing:border-box;font-size:16px';
    input.setAttribute('aria-label', host.t('panel.input'));
    const button = document.createElement('button'); button.type = 'button';
    button.textContent = host.t('panel.check'); button.className = 'plugin-action-button';
    const result = document.createElement('pre'); result.style.whiteSpace = 'pre-wrap'; result.setAttribute('role', 'status');
    panel.append(input, button, result);
    host.on('i18n:changed', () => {
        const heading = panel.parentElement?.querySelector('h3');
        if (heading) heading.textContent = host.t('panel.title');
        input.setAttribute('aria-label', host.t('panel.input'));
        button.textContent = host.t('panel.check');
    });
    host.on('editor:translation-input', /** @param {{text:string}} event */ event => { input.value = event.text; });
    button.onclick = async () => {
        button.disabled = true;
        try { result.textContent = JSON.stringify(await host.action('inspect', {text: input.value}), null, 2); }
        catch (error) { result.textContent = error instanceof Error ? error.message : String(error); }
        finally { button.disabled = false; }
    };
});
