/* Explicit host HTTP client and same-origin HTML form protection. */
(() => {
  const token = () => document.querySelector('meta[name="csrf-token"]')?.content || '';
  const client = ScriptNekoApi.createClient({fetch: window.fetch.bind(window), baseUrl: location.href, csrf: token});
  window.scriptNekoApi = client;
  window.scriptNekoOperationId = client.operationId;
  document.addEventListener('submit', event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.method.toUpperCase() !== 'POST' || new URL(form.action).origin !== location.origin) return;
    let field = form.querySelector('input[name="csrf_token"]');
    if (!field) { field = document.createElement('input'); field.type = 'hidden'; field.name = 'csrf_token'; form.appendChild(field); }
    field.value = token();
  }, true);
})();
