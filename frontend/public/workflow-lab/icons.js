(() => {
'use strict';
// One line-icon set for the whole Workflow Lab: 24 px grid, round joins, colour from the text around it.
const PATHS={
 up:'M12 19V5M6 11l6-6 6 6',
 folder:'M3.5 7.5a2 2 0 0 1 2-2h3.6a2 2 0 0 1 1.5.7l1.1 1.3h6.8a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z',
 handoff:'M4 8h13M13.5 4.5L17 8l-3.5 3.5M20 16H7M10.5 12.5L7 16l3.5 3.5',
 board:'M5.5 4h13A1.5 1.5 0 0 1 20 5.5v13a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5v-13A1.5 1.5 0 0 1 5.5 4zM8.5 8v8M12 8v4.5M15.5 8v6',
 home:'M4 11l8-6.5l8 6.5V18.5a1.5 1.5 0 0 1-1.5 1.5H14v-5.5h-4V20H5.5A1.5 1.5 0 0 1 4 18.5z',
 chat:'M5.5 4.5h13A1.5 1.5 0 0 1 20 6v9.5a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3.5V17h-1A1.5 1.5 0 0 1 4 15.5V6a1.5 1.5 0 0 1 1.5-1.5zM8 9h8M8 12.5h5',
 server:'M5.5 4.5h13A1.5 1.5 0 0 1 20 6v3.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 9.5V6a1.5 1.5 0 0 1 1.5-1.5zM5.5 13h13a1.5 1.5 0 0 1 1.5 1.5V18a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18v-3.5A1.5 1.5 0 0 1 5.5 13zM7.5 7.8h.01M7.5 16.2h.01',
 code:'M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.5 5l-3 14',
 files:'M8.5 4h6L19 8.5V16a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 7 16V5.5A1.5 1.5 0 0 1 8.5 4zM14 4v5h5M7 8H6a1.5 1.5 0 0 0-1.5 1.5v9.5A1.5 1.5 0 0 0 6 20.5h8.5a1.5 1.5 0 0 0 1.5-1.5v-1.5',
 search:'M10.5 4.5a6 6 0 1 0 0 12a6 6 0 1 0 0-12M15 15l5 5',
 branch:'M7 3.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4M7 16.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4M17 6.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4M7 7.5v9M17 10.5c0 3.5-4 3-7 4.2c-1.5.600-3 1-3 1.8',
 terminal:'M5.5 4.5h13A1.5 1.5 0 0 1 20 6v12a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18V6a1.5 1.5 0 0 1 1.5-1.5zM7.5 9l3 3l-3 3M12.5 15h4',
 spark:'M12 3.5l1.9 5.6l5.6 1.9l-5.6 1.9L12 18.5l-1.9-5.6L4.5 11l5.6-1.9zM18.5 16.5v4M16.5 18.5h4',
 refresh:'M19.5 12a7.5 7.5 0 1 1-2.3-5.4M19.5 4v4h-4',
 undo:'M8.5 5L4.5 9l4 4M4.5 9H14a5 5 0 0 1 0 10h-3',
 minus:'M5 12h14',
 screen:'M4 5.5h16v13H4zM4 9.500h16M7 7.500h.01',
 bell:'M12 4a5 5 0 0 0-5 5v4l-2 3.5h14L17 13V9a5 5 0 0 0-5-5M10 19.5h4',
 check:'M5 12.5l4.5 4.5L19 7.5',
 trash:'M5 7h14M9.5 7V4.5h5V7M7 7l.8 12.5h8.4L17 7M10.5 10.5v5.5M13.5 10.5v5.5',
 palette:'M12 4a8 8 0 1 0 0 16zM12 4a8 8 0 0 1 0 16',
 chevron:'M9.5 6.5L15 12l-5.5 5.5',
 menu:'M4 7h16M4 12h16M4 17h16',
 fold:'M5.500 4.500h13a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2zM9.500 4.500v15',
 agent:'M12 4a3.6 3.6 0 1 0 0 7.2a3.6 3.6 0 1 0 0-7.2M5 19.5c.6-3.6 3.4-5.6 7-5.6s6.4 2 7 5.6',
 network:'M12 3.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4M5.5 16a2 2 0 1 0 0 4a2 2 0 1 0 0-4M18.5 16a2 2 0 1 0 0 4a2 2 0 1 0 0-4M11.1 7.3l-4.7 8.9M12.9 7.3l4.7 8.9M7.5 18h9',
 key:'M8 11.5a4 4 0 1 0 0 8a4 4 0 1 0 0-8M10.9 12.6l8.6-8.6M15.3 8.2l2.9 2.9M18 5.5l2 2',
 plus:'M12 5v14M5 12h14',
 close:'M6 6l12 12M18 6L6 18',
 produce:'M14 6.5l3.5 3.5M4.5 19.5l1-4.5L15.7 4.8a1.8 1.8 0 0 1 2.5 0l1 1a1.8 1.8 0 0 1 0 2.5L9 18.5z',
 review:'M12 3.5l7 2.5v5.5c0 4.2-2.9 7.4-7 9c-4.1-1.6-7-4.8-7-9V6zM9 11.8l2.2 2.2l4-4.2',
 deliver:'M20.5 3.5L10 14M20.5 3.5L14 20.5L10 14L3.5 10z',
 audit:'M18 10V8l-4.5-4.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h3.5M13.5 3.5V8H18M15.5 12.5a3.2 3.2 0 1 0 0 6.4a3.2 3.2 0 1 0 0-6.4M17.9 18l2.6 2.5',
 intake:'M4 13.5h4l1.5 2.5h5l1.5-2.5h4M6.5 5.5h11L20 13.5V18a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18v-4.5z',
 skill:'M12 6.5c-2-1.4-4.6-2-8-2v13c3.4 0 6 .6 8 2c2-1.4 4.6-2 8-2v-13c-3.4 0-6 .6-8 2zM12 6.5v13',
 plugin:'M9.5 5.5a2 2 0 1 1 4 0V7H17a1 1 0 0 1 1 1v3h1.2a2 2 0 1 1 0 4H18v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-4.2h1.3a1.9 1.9 0 1 0 0-3.8H5V8a1 1 0 0 1 1-1h3.5z',
 mcp:'M9 3.5V8M15 3.5V8M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0zM12 17v3.5',
 analyze:'M4 4.5V18a1.5 1.5 0 0 0 1.5 1.5H20M8 14.5l3.2-4l3 2.5L19 7'
};
const svg=name=>`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[name]}"/></svg>`;
// Role order follows squads.js: produce, review, deliver, audit, intake, specialist.
const roleNames=['produce','review','deliver','audit','intake','analyze'];
window.officeIcons={svg,path:name=>PATHS[name],roleNames,roles:roleNames.map(n=>PATHS[n])};
for(const el of document.querySelectorAll('[data-icon]'))el.insertAdjacentHTML('afterbegin',svg(el.dataset.icon));
})();
