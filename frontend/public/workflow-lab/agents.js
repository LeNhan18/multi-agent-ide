(() => {
'use strict';
// Chooses the squad and agent that the model settings, MCP tools, terminal and AI planner work with.
const {slots,profiles}=window.officeSquads;
const FLOW=[4,5,0,1,2,3]; // order of work: intake, specialist, produce, review, deliver, audit
const host=document.getElementById('agents');
host.innerHTML=`<label class="agent-squad">Đội theo ngành <select id="agent-squad"></select></label>
<div class="agent-picks" id="agent-picks" role="group" aria-label="Chọn agent"></div>`;
const by=id=>document.getElementById(id),squad=by('agent-squad'),picks=by('agent-picks');
for(const [key,[label]] of Object.entries(profiles))squad.add(new Option(label,key));
function select(role){
 window.officeActiveAgent={squad:squad.value,role,name:profiles[squad.value][2][role]};
 for(const b of picks.children)b.setAttribute('aria-pressed',+b.dataset.role===role);
 const {specialty,skills,scope,limit,industryLimit,output}=window.officePolicies[squad.value][role];
 by('agent-policy').replaceChildren(...[
  ['Kỹ năng ngành',specialty],['Kỹ năng vai trò',skills],['Phạm vi được phép',scope],
  ['Ràng buộc vị trí',limit],['Ràng buộc ngành',industryLimit],['Đầu ra cần bàn giao',output]
 ].flatMap(([label,value])=>{
  const term=document.createElement('dt'),description=document.createElement('dd');
  term.textContent=label;description.textContent=value;return [term,description];
 }));
 document.dispatchEvent(new Event('office-agent-changed'));
}
function loadSquad(){
 picks.replaceChildren(...FLOW.map(role=>{
  const button=document.createElement('button'),text=document.createElement('span'),name=document.createElement('strong'),slot=document.createElement('small');
  button.type='button';button.dataset.role=role;button.innerHTML=window.officeIcons.svg(window.officeIcons.roleNames[role]);
  name.textContent=profiles[squad.value][2][role];slot.textContent=slots[role];
  text.append(name,slot);button.append(text);button.onclick=()=>select(role);return button;
 }));
 select(0);
}
window.officeAgents={select(key,role){squad.value=key;loadSquad();select(role);}};
squad.onchange=loadSquad;
loadSquad();
})();
