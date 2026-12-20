/* V3 presentation text delegates to the shared declarative language owner. */
/** @param {Window & typeof globalThis & import('../docs/workspace-i18n').WorkspaceI18nRuntime} root */
(function(root) {
    'use strict';
    /** @param {string} key @param {Readonly<Record<string,string|number>>} [values] */
    function text(key,values = {}) {
        return root.I18N.t('v3.'+key,values);
    }
    /** @param {Element} node @param {string} key @param {'text'|'placeholder'|'title'|'aria-label'|'label'|'data-label'} [attribute] @param {Readonly<Record<string,string|number>>} [values] */
    function label(node,key,attribute = 'text',values = {}) {
        const name=attribute === 'text'?'data-i18n':'data-i18n-'+attribute;
        node.setAttribute(name,'v3.'+key);
        if(Object.keys(values).length)node.setAttribute('data-i18n-values',JSON.stringify(values));else node.removeAttribute('data-i18n-values');
        if(attribute === 'text')node.textContent=text(key,values);else node.setAttribute(attribute,text(key,values));
    }
    root.ScriptNekoWorkspaceI18n=Object.freeze({text,label});
})(/** @type {Window & typeof globalThis & import('../docs/workspace-i18n').WorkspaceI18nRuntime} */(globalThis));
