// SPDX-License-Identifier: GPL-3.0-only
const svg={
  tour:'<path d="M5 3.5h11.5c2.4 0 3.5 1.4 3.5 3.5v7c0 2.2-1.6 3.3-3.5 3.3H10l-5.8 4 .3-4.1C2.5 16.9 1.5 15.6 1.5 14V7C1.5 4.9 2.5 3.5 5 3.5Z"/><path d="M6 8.5h8M6 12.5h4.5" stroke="white" fill="none"/><path d="M20 1.5c.6 3 1.3 4 4.2 4.7C21.5 7 20.5 7.7 20 11c-.8-3.3-1.3-4-4.5-4.8 3.2-.7 3.8-1.7 4.5-4.7Z" stroke="#f88fba" fill="#f88fba"/>',
  library:'<path d="M8 5a14 14 0 0 0 9 0c2.7-.8 4.5 1.3 5.2 4L24 16c.9 4.4-2.7 6.1-5.2 3.1L16 16.3H9l-2.8 2.8c-2.5 3-6.1 1.3-5.2-3.1l1.8-7C3.5 6.3 5.3 4.2 8 5Z"/><path d="M5.5 11h5m-2.5-2.5v5m8-1.5h.2M19 9.5h.2" fill="none" stroke="white" stroke-width="2.1"/>',
  console:'<rect x="1" y="3.7" width="23" height="17.5" rx="4"/><path d="m6.3 9 3.7 3.4-3.7 3.4M13 16h5" fill="none" stroke="white" stroke-width="2.15"/>',
  photos:'<rect x="1.5" y="3" width="22" height="18.5" rx="4"/><path d="M4.6 18 10 12.3l3.3 3.5 2.8-2.8 4.3 5Z" fill="white" stroke="white"/><circle cx="17.8" cy="8.7" r="2" fill="#ffdfef" stroke="none"/>',
  team:'<circle cx="8.7" cy="8" r="4.65"/><path d="M.8 20.5c0-4.1 3-6 7.8-6s7.8 1.9 7.8 6Z"/><path d="M16.5 4.8a3.7 3.7 0 1 1 0 7.4M18.5 15.1c3.3 0 5.4 2.4 5.4 5.4H20C20 18 19.8 16.5 18.5 15.1Z" stroke="#ad82ee" fill="#ad82ee"/>',
  favorite:'<path d="M12.5 21.5 4 13.7C-4 6.5 6.8-1 12.5 6.3 18.2-1 29 6.5 21 13.7Z" stroke="#eb659b" fill="#ed78a9"/><path d="M5.3 9.5C5 7.8 6.6 6.6 8 6.8" stroke="#fff1fd" fill="none"/>'
};
const headings=Object.entries(svg).map(([id,path])=>`<article id="i-${id}" style="width:34px;height:24px"><svg viewBox="-1 0 35 24" width="34" height="24" stroke="#8559ee" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" fill="url(#ink-${id})"><defs><linearGradient id="ink-${id}" x2="1" y2="1"><stop stop-color="#7149e8"/><stop offset="1" stop-color="#a077ff"/></linearGradient></defs>${path}</svg></article>`).join('');

const buttons={
 start:['Get started','<path d="m4 6 6 6-6 6M12 18h8"/>'],
 demo:['Watch demo','<circle cx="12" cy="12" r="9.5"/><path d="m10 8.6 5.3 3.4-5.3 3.4Z" fill="currentColor" stroke-width="1.25"/>'],
 games:['Game list','<path d="M7 5c-2.7 0-3.7 2-4.5 5.5C1.5 15 1 19 3.6 19c2.4 0 3.1-3.5 5.6-3.5h5.6c2.5 0 3.2 3.5 5.6 3.5C23 19 22.5 15 21.5 10.5 20.7 7 19.7 5 17 5c-2.2 0-3.2.9-5 .9S9.2 5 7 5Z"/><path d="M6 10.8h4m-2 -2v4m7-.8h.1m2-2.5h.1"/>'],
 docs:['Docs','<path d="M12 6C8.5 3.9 5.3 4 2 4.5v14c3.3-.5 6.5-.6 10 1.5 3.5-2.1 6.7-2 10-1.5v-14c-3.3-.5-6.5-.6-10 1.5Zm0 0v14"/>'],
 discord:['Discord','<path d="M7.5 5.2 7 3.9C5.4 4.1 3.8 4.7 2.8 5.5 1.4 8.3.8 11.6.7 15.9c1.6 1.5 3.3 2.2 4.9 2.7l1.5-2.1M16.5 5.2l.5-1.3c1.6.2 3.2.8 4.2 1.6 1.4 2.8 2 6.1 2.1 10.4-1.6 1.5-3.3 2.2-4.9 2.7l-1.5-2.1M6.7 5.6a21 21 0 0 1 10.6 0M5.2 15.3c3.9 2.6 9.7 2.6 13.6 0" transform="translate(1 1) scale(.92)"/><circle fill="currentColor" stroke="none" cx="8.5" cy="11.5" r="1.7"/><circle fill="currentColor" stroke="none" cx="15.5" cy="11.5" r="1.7"/>'],
 support:['Support','<path fill="currentColor" stroke-width="1.6" d="M12 20.7 3.4 12C-2.1 5.5 6.7-.7 12 6.1 17.3-.7 26.1 5.5 20.6 12Z"/>']
};
buttons['ko-fi']=['Support on Ko-fi',buttons.support[1]];
module.exports={headings,buttons};
