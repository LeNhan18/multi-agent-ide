(() => {
'use strict';
// What each role picks before it works: a skill, a plugin (a bundle of tools) and an MCP server.
// Used by the agent network replay only; real tool grants stay in MCP_SERVERS_JSON on the server.
const mcp={
 word:{name:'Word',plugin:'docs'},notion:{name:'Notion',plugin:'docs'},outlook:{name:'Outlook',plugin:'mail'},
 docling:{name:'Docling',plugin:'reading'},playwright:{name:'Playwright',plugin:'web'},docker:{name:'Docker',plugin:'sandbox'}
};
const plugins={docs:'Tài liệu văn phòng',mail:'Thư tín',reading:'Đọc tài liệu',web:'Nghiên cứu web',sandbox:'Chạy thử an toàn'};
// [MCP server, first tool] by role: produce, review, deliver, audit, intake, specialist
const usual=[['word','word_create_draft'],['word','word_read'],['outlook','outlook_create_draft'],['notion','notion_read'],['outlook','outlook_list'],['docling','docling_convert']];
const web=['playwright','browser_get_text'],sandbox=['docker','run_in_sandbox'];
const special={engineering:{0:sandbox,1:sandbox,5:web},research:{5:web},marketing:{5:web}};
// Skills from the suggested set in the shared chat; other squads use the specialty in policies.js.
const skills={
 engineering:['test-driven-development','code-review-and-quality','documentation-and-adrs','security-and-hardening','spec-driven-development','debugging-and-error-recovery'],
 marketing:['copywriting','copy-editing','launch','content-strategy','marketing-plan','customer-research']
};
window.officeToolkits={
 mcp,plugins,
 for(squad,role){
  const [server,tool]=special[squad]?.[role]??usual[role];
  const names=skills[squad]??window.officePolicies[squad].map(p=>p.specialty);
  const skill=[0,2,4].map(step=>names[(role+step)%6]);  // the role's own skill among two neighbours
  return {tool,server,
   skill:{pick:names[role],from:skill.map(n=>({id:n,name:n}))},
   plugin:{pick:mcp[server].plugin,from:Object.entries(plugins).map(([id,name])=>({id,name}))},
   mcp:{pick:server,from:Object.entries(mcp).map(([id,{name}])=>({id,name}))}};
 }
};
})();
