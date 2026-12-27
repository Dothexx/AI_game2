const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=['events','game'].map(n=>fs.readFileSync('fate_demo/'+n+'.js','utf8')).join('\n');
vm.runInNewContext(source+`
const s=initial();
const order='请 Saber 先去学校门口找凛，我留下等她的消息。';
const n=localTurn(s,order);
assert.equal(n.place,'warehouse');assert.equal(n.people.saber.place,'school_gate');
const hold='我先问 Saber 是否愿意去河岸，等她答复再动身。';
assert.equal(travelOrder(s,hold),null);assert.equal(localTurn(s,hold).place,'warehouse');
const goBack=[{kind:'action',who:'旁白',people:{shirou:{place:'riverside'}},text:'途中'},
{kind:'action',who:'旁白',people:{shirou:{place:'warehouse'}},text:'折返'},{kind:'decision',who:'旁白',text:'停步'}];
assert.throws(()=>applyPlan(s,hold,{beats:goBack}),TravelConflict);
assert.equal(s.place,'warehouse');
`,{assert,structuredClone});
