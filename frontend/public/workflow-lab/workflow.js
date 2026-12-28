(() => {
'use strict';
// The ai-office/2 protocol as data: which role sends each event, to whom, and the status it leads to.
const rules={
 'task.scoped':['QUEUED','SCOPING',4,5,'tasks'],
 'inputs.prepared':['SCOPING','READY',5,0,'tasks'],
 'work.started':['READY','WORKING',4,0,'tasks'],
 'review.requested':['WORKING','IN_REVIEW',0,1,'review'],
 'review.approved':['IN_REVIEW','APPROVED',1,2,'delivery'],
 'review.rejected':['IN_REVIEW','CHANGES_REQUESTED',1,0,'review'],
 'work.retried':['CHANGES_REQUESTED','WORKING',4,0,'tasks'],
 'delivery.started':['APPROVED','DELIVERING',4,2,'delivery'],
 'delivery.completed':['DELIVERING','DELIVERED',2,3,'audit'],
 'human.required':['CHANGES_REQUESTED','WAITING_FOR_HUMAN',1,3,'audit']
};
// Steps of each scenario; the agent network replays them.
const intake=[['task.scoped'],['inputs.prepared']];
const scenarios={
 approve:[...intake,['work.started','review.requested'],['review.approved','delivery.started'],['delivery.completed']],
 reject:[...intake,['work.started','review.requested'],['review.rejected'],['work.retried','review.requested'],['review.rejected'],['work.retried','review.requested'],['review.rejected','human.required']]
};
window.officeWorkflow={
 script:scenario=>scenarios[scenario].flat().map(type=>{const [,status,from,to,channel]=rules[type];return {type,status,from,to,channel};})
};
})();
