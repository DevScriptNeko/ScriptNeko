/* SPDX-License-Identifier: GPL-3.0-only */
(()=>{'use strict';let theme;try{theme=localStorage.getItem('scriptneko.docs.theme');}catch{}if(theme!=='light'&&theme!=='dark')theme=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';document.documentElement.dataset.theme=theme;})();
