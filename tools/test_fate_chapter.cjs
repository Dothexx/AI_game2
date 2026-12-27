const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const code=['events','game','chapter'].map(k=>fs.readFileSync('fate_demo/'+k+'.js','utf8')).join('\n');
vm.runInNewContext(code+`
function act(s,text){
 const old=JSON.stringify(s),n=chapterTurn(s,text),frames=n.log.slice(s.log.length+1);
 assert.equal(JSON.stringify(s),old);
 assert(frames.length>=3&&frames.length<=9,text+': '+frames.length);
 for(const b of frames){assert(b.route.candidates.some(([id])=>id===b.route.chosen));if(names[b.who])assert(b.graph.present.includes(b.who))}
 return n;
}
for(const q of ['为什么要去教会','去教会有什么用？','如果我去教会呢','可以让 Saber 去教会吗？','为什么要答应契约']){
 const old=chapterStart(),n=chapterTurn(old,q);
 assert.equal(n.place,old.place);assert.equal(JSON.stringify(n.people),JSON.stringify(old.people));
 assert.equal(JSON.stringify(n.fired),JSON.stringify(old.fired));assert.equal(n.contract,false);
 assert.equal(n.diary.at(-1).event,'原地交谈');
}
let s=act(chapterStart(),'答应契约');
assert(s.contract);s=act(s,'我们约定在教会会合');
const branch=JSON.parse(JSON.stringify(s));
s=act(s,'我去教会，Saber 留在仓库');
assert(knows(s,'shirou','bell'));assert(!knows(s,'saber','bell'));assert.equal(s.people.saber.place,'warehouse');
s=act(s,'我等她赴约');assert.equal(s.promise.status,'kept');
s=act(s,'告诉 Saber 我听到了两声钟');assert(knows(s,'saber','bell'));
s=act(s,'问神父为什么锁门');assert(s.fired.includes('chapel-answer'));
s=act(s,'我来守门');assert(s.fired.includes('guard-held'));assert(!s.ended);
s=act(s,'我守住门口，让他留在神父这里');assert(s.ended);assert(s.fired.includes('ending:guard'));assert(!s.fired.includes('ending:open'));
let t=act(branch,'请 Saber 先去教会，我留下等她的消息');
assert(knows(t,'saber','bell'));assert(!knows(t,'shirou','bell'));
const saved=JSON.stringify(t);
t=act(t,'我去教会');
assert.equal(JSON.stringify(t),JSON.stringify(act(JSON.parse(saved),'我去教会')));
assert(knows(t,'shirou','bell'));assert.equal(t.fired.filter(e=>e==='chapel-bell').length,1);
t=act(t,'问神父钟声意味着什么');t=act(t,'打开门');assert(t.fired.includes('basement-met'));assert(!t.ended);
t=act(t,'带他离开这里');assert(t.ended);assert(t.fired.includes('ending:open'));assert(!t.fired.includes('ending:guard'));
assert.equal(new Set(chapterBlocks.map(b=>b.id)).size,chapterBlocks.length);
console.log(chapterBlocks.length+' storylets, two endings, POV, promises, replay OK');
`,{assert,structuredClone,console});
