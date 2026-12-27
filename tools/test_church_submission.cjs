const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const vm=require('node:vm');

const storage=new Map(), elements=new Map(), requests=[];
const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)};
function element(id){
  if(!elements.has(id))elements.set(id,{style:{},value:'',focus(){}});
  return elements.get(id);
}
const document={getElementById:element,body:{style:{}},addEventListener(){}};
let offline=false;
async function fetchLocal(url, options={}){
  requests.push(url);
  if(url==='/capabilities')return {json:async()=>({ai:false})};
  if(offline&&url==='/church/rank')throw Error('offline');
  return new Promise((resolve,reject)=>{
    const body=options.body||'';
    const req=http.request({host:'127.0.0.1',port:process.argv[2],path:url,method:options.method||'GET',
      headers:{...options.headers,Origin:'http://127.0.0.1:8767',Host:'127.0.0.1:8767',
        'Content-Length':Buffer.byteLength(body)}},res=>{
      let data='';res.setEncoding('utf8');res.on('data',chunk=>data+=chunk);
      res.on('end',()=>resolve({ok:res.statusCode===200,json:async()=>JSON.parse(data)}));
    });
    req.on('error',reject);req.end(body);
  });
}
const ctx=vm.createContext({document,localStorage,location:{protocol:'http:'},structuredClone,
  AbortSignal,fetch:fetchLocal,console});
const run=source=>vm.runInContext(source,ctx);
for(const file of ['events','game','chapter','world_events','scene_people','world_clock','school_story','vn'])run(fs.readFileSync('fate_demo/'+file+'.js','utf8'));
async function send(text){
  element('command').value=text;
  await element('entry').onsubmit({preventDefault(){}});
  assert.equal(element('error').textContent,'');
  const s=JSON.parse(storage.get('fuyuki.vn.1')).state;
  for(const b of s.log){
    const g=b.graph,p=g.people;
    assert.equal(b.place,p.shirou.place);
    assert.equal(g.place,b.place);
    assert.deepEqual([...g.present].sort(),Object.keys(p).filter(id=>p[id].place===b.place).sort());
  }
  const last=s.log.at(-1).graph;
  for(const k of ['people','knowledge','clues','place','contract','ended','present','promise'])
    assert.deepEqual(s[k],last[k],k);
  assert.deepEqual(s.fired,last.events);
  run('cursor=state.log.length-1;draw()');
  return s;
}
async function main(){
  await run('churchReady');
  const reset=()=>run('state=chapterStart();cursor=0');
  reset();
  const inspect=await send('调查仓库');
  assert.deepEqual(inspect.knowledge,{shirou:['scar'],saber:['scar']});
  assert.deepEqual(inspect.fired,[]);assert.equal(inspect.contract,false);
  // Old automatic and manual saves use the same reader. Preserve the reading position.
  const old=structuredClone(inspect);delete old.chapterSaveVersion;
  old.contract=true;old.fired=['fixed:summon'];old.knowledge={};
  Object.assign(old.log.at(-1).graph,{contract:true,events:old.fired,knowledge:{}});
  ctx.oldSave={state:old,cursor:1};
  const repaired=JSON.parse(run('JSON.stringify(restoreChapterSave(oldSave))'));
  assert.equal(repaired.cursor,1);assert.deepEqual(repaired.state.knowledge,inspect.knowledge);
  assert.deepEqual(repaired.state.fired,[]);assert.equal(repaired.state.contract,false);
  reset();assert.equal((await send('答应契约')).contract,true);
  reset();const school=await send('我去学校');
  assert.equal(school.place,'school_gate');assert.deepEqual(school.fired,[]);
  for(const bonded of [false,true]){
    reset();if(bonded)await send('答应契约');
    const s=await send('我去教会');
    assert.equal(s.contract,bonded);assert.equal(s.place,'church');
    assert.deepEqual(s.knowledge,{shirou:['bell']});
    assert.equal(s.fired.includes('fixed:summon'),bonded);
  }
  // Reach a competing pair from actual player commands, without editing anyone's knowledge.
  reset();
  await send('请 Saber 先去教会，我留下');
  await send('调查仓库');
  const meeting=await send('我去教会，告诉 Saber 门闩上的划痕');
  const firstReport=meeting.log.find(b=>b.route?.reportScores);
  assert.equal(firstReport.route.chosen,'接收枪痕报告');
  assert.deepEqual(firstReport.graph.knowledge.shirou,['scar']);
  assert(firstReport.graph.knowledge.saber.includes('scar'));
  assert(meeting.knowledge.shirou.includes('bell'));
  // These locations and commands are outside the rank head's training scenes.
  for(const place of ['school_gate','riverside']){
    for(const owner of ['shirou','saber']){
      const bell=owner==='saber'?'剑士转述':'士郎转述';
      for(const [text,wanted] of [['告诉 Saber 门闩的事','接收枪痕报告'],['分享钟楼的消息',bell]]){
        reset();ctx.setup={place,owner};
        run("relocate(state,['shirou','saber'],setup.place);learn(state,'shirou','scar');learn(state,setup.owner,'bell');state.log[0].graph=graphView(state);state.log[0].place=state.place");
        const s=await send(text), route=s.log.find(b=>b.route?.reportScores)?.route;
        assert.equal(route?.chosen,wanted);
        assert(route.reportScores[wanted]>Math.min(...Object.values(route.reportScores)));
      }
    }
  }
  reset();run("learn(state,'shirou','scar');learn(state,'saber','bell')");
  offline=true;const fallback=await send('告诉 Saber 门闩的事');
  assert.equal(fallback.log.find(b=>b.route).route.chosen,'剑士转述');
  offline=false;
  reset();const before=requests.length;
  run("learn(state,'shirou','scar')");
  const single=await send('告诉 Saber 门闩的事');
  assert.equal(single.log.find(b=>b.route).route.chosen,'接收枪痕报告');
  assert.equal(requests.slice(before).includes('/church/rank'),false);
  assert(!requests.includes('/church/apply'));
  element('ai').checked=true;reset();
  const directed=await send('我贴一张寻人启事');
  assert.equal(directed.diary.at(-1).event,'导演支线');assert.equal(directed.people.saber.emotion,'安心');
  const chat=await send('你好');
  assert.equal(chat.diary.at(-1).event,'支线交谈');assert.deepEqual(chat.people,directed.people);
  reset();element('command').value='我想画画';
  await element('entry').onsubmit({preventDefault(){}});
  // 导演离线时静默沿用本地回应：不向玩家亮幕后提示。
  assert.equal(element('error').textContent,'');
  assert.equal(run('state.people.saber.emotion'),'平静');
  assert.equal(requests.filter(u=>u==='/interlude').length,3);
  reset();element('ai').checked=false;
  await send('Saber，小时候是切嗣收养了我');
  for(let i=0;i<7;i++)await send('你好');
  run("({state,cursor}=restoreChapterSave(JSON.parse(localStorage.getItem(key))))");
  assert(run("memoriesFor(state,'saber','切嗣收养').some(e=>e.content?.includes('切嗣收养'))"));
  assert(!run("memoriesFor(state,'rin','切嗣收养').some(e=>e.content?.includes('切嗣收养'))"));
  const recalled=await send('Saber，还记得切嗣收养我的事吗？');
  assert(recalled.diary.at(-1).result.includes('亲口'));
  await send('我和 Saber 一起去商店街');
  await send('我想买一盏油灯');
  assert.equal(run('inventoryAt(state).items.length'),0);
  const bought=await send('成交'), purchase=bought.worldEvents.find(e=>e.kind==='purchase');
  assert(purchase.witnesses.includes('saber'));
  assert(!purchase.witnesses.includes('rin'));
  assert.equal(run('inventoryAt(state).money'),70);
  run("({state,cursor}=restoreChapterSave(JSON.parse(localStorage.getItem(key))))");
  await send('点亮刚买的油灯');
  assert.equal(run('inventoryAt(state).items[0].id'),purchase.item);
  assert(run('inventoryAt(state).items[0].lit'));
  assert.equal(run('inventoryAt(state,'+(purchase.tick-1)+').items.length'),0);
  await send('丢下油灯');
  assert.equal(run('inventoryAt(state).items.length'),0);
  await send('捡起油灯');await send('把油灯送给 Saber');
  assert.equal(run("inventoryAt(state).worldItems.find(x=>x.id==='"+purchase.item+"').holder"),'saber');
  reset();await send('我去凛家');assert.equal(run('state.place'),'rin_house');
  await send('偷一块宝石');assert.equal(run('inventoryAt(state).items.length'),0);
  await send('搜索抽屉');await send('捡起宝石');
  assert.equal(run('inventoryAt(state).items.length'),0);
  await send('偷走红宝石');
  assert.equal(run('inventoryAt(state).items[0].owner'),'rin');
  assert.equal(run('inventoryAt(state).items[0].holder'),'shirou');
  await send('去学校');await send('把宝石还给凛');
  assert.equal(run('inventoryAt(state).worldItems[0].holder'),'rin');
  assert(!run("state.worldEvents.find(e=>e.action==='steal').witnesses.includes('rin')"));
  await send('我去街头');await send('捡了十万元');assert.equal(run('inventoryAt(state).money'),100);
  assert.equal(run('inventoryAt(state).items.length'),0);
  await send('搜寻街道');await send('我刚捡了十万元');
  assert.equal(run('inventoryAt(state).items.length'),0);
  element('ai').checked=true;await send('把那只小袋揣进口袋');
  element('ai').checked=false;await send('搜寻街道');
  assert.equal(run("inventoryAt(state).worldItems.filter(x=>x.product==='purse').length"),1);
  assert.equal(run('inventoryAt(state).items[0].value'),80);
  assert.equal(run('inventoryAt(state).money'),100);
  reset();element('ai').checked=false;
  await send('找路人帮我们合影');
  assert(!run('state.people.shopping_photographer'));
  await send('我和 Saber 去商店街');
  const request=await send('请路人帮我和 Saber 拍照');
  assert(request.people.shopping_photographer);
  assert.deepEqual(request.photoSession.subjects,['shirou','saber']);
  assert(!request.worldEvents.some(e=>e.kind==='photo'));
  run("({state,cursor}=restoreChapterSave(JSON.parse(localStorage.getItem(key))))");
  const photoState=await send('准备好了');
  const photo=photoState.worldEvents.find(e=>e.kind==='photo');
  assert.equal(photo.photographer,'shopping_photographer');
  assert.equal(run('inventoryAt(state).items[0].id'),photo.item);
  await send('谢谢刚才帮忙拍照的路人');
  await send('请路人帮我和凛合影');
  assert(!run('state.photoSession'));
  assert.equal(run("state.worldEvents.filter(e=>e.kind==='encounter').length"),1);
  await send('去学校');
  const gate=await send('告诉老师学校有危险');
  assert(!gate.people.school_duty_teacher);
  await send('我和凛去教师办公室');
  const report=await send('告诉老师学校有危险');
  const warning=report.worldEvents.find(e=>e.listener==='school_duty_teacher');
  assert.deepEqual([...warning.witnesses].sort(),['archer','rin','school_duty_teacher','shirou']);
  assert(!report.fired.includes('school-danger'));
  const whispered=await send('我悄悄告诉老师体育馆也有危险');
  assert.deepEqual(whispered.worldEvents.findLast(e=>e.listener==='school_duty_teacher').witnesses,
    ['shirou','school_duty_teacher']);
  await send('去学校');await send('去办公室');
  run("({state,cursor}=restoreChapterSave(JSON.parse(localStorage.getItem(key))))");
  const recall=await send('老师还记得我的警告吗？');
  assert(recall.diary.at(-1).result.includes('体育馆'));
  assert.equal(recall.worldEvents.filter(e=>e.person==='school_duty_teacher'&&e.kind==='encounter').length,1);
  assert.equal(run("dialogueView(state,'老师你好').who"),'school_duty_teacher');
  reset();await send('我和 Saber 去商店街');
  element('ai').checked=true;
  const inferred=await send('想把快门托付给身边那位');
  assert.equal(inferred.photoSession.person,'shopping_photographer');
  assert(!inferred.worldEvents.some(e=>e.kind==='photo'));
  reset();element('ai').checked=false;
  for(let turn=0;turn<21;turn++)await send('你好');
  assert.equal(run("state.timeline.filter(e=>e.id==='searchEnds').length"),1);
  assert(run("state.barrier.active"));
  reset();
  const waiting=await send('等37分钟');
  assert.equal(waiting.worldTime,1077);assert.equal(waiting.searchParty.phase,'traveling');
  const saved=storage.get('fuyuki.vn.1');
  const knocked=await send('继续聊天');
  assert.equal(knocked.worldTime,1079);assert.equal(knocked.people.archer.place,'warehouse');
  assert.equal(knocked.searchParty.phase,'knocking');assert(!knocked.barrier);
  ctx.restoreInput=saved;
  run('({state,cursor}=restoreChapterSave(JSON.parse(restoreInput)))');
  assert.deepEqual((await send('继续聊天')).timeline,knocked.timeline);
  const opened=await send('开门');assert.equal(opened.searchParty.phase,'met');
  const after=await send('继续聊天');
  assert.equal(after.barrier.at,1080);assert.equal(after.barrier.evacuation,'sheltering');
  assert(!after.sawBarrier);assert(!after.log.some(b=>b.text.includes('结界的红光')));
  const visit=await send('去学校');
  assert(visit.sawBarrier);assert.equal(visit.timeline.filter(e=>e.id==='schoolBarrier').length,1);
  reset();
  await send('去办公室');await send('告诉老师学校有危险');await send('去商店街');
  const missed=await send('等到天黑');
  assert.equal(missed.searchParty.phase,'waiting');assert.equal(missed.people.rin.place,'warehouse');
  assert.equal(missed.barrier.evacuation,'evacuated');assert(!missed.sawBarrier);
  const evacuated=await send('去学校');assert(evacuated.diary.at(-1).result.includes('撤出'));
  const minute=evacuated.worldTime;
  run('draw();next();draw()');assert.equal(run('state.worldTime'),minute);
  reset();element('ai').checked=false;
  assert(run("state.log[0].text.includes('学校')"));
  await send('问问他在哪一层');
  const personal=await send('去学校');assert.equal(personal.schoolStory.stage,'searching');
  const door=await send('我去西楼梯找那个孩子');
  assert.equal(door.place,'school_stairwell');assert(door.schoolStory.atDoor);assert(!door.schoolStory.student);
  const rescued=await send('开门接他出来');
  assert.equal(rescued.schoolStory.student,'shirou');
  assert((await send('留下陪他等家人')).ended);
  reset();await send('你好');await send('交给你，Saber 去接人');
  assert.equal(run('state.people.saber.place'),'night_town');
  for(let i=0;i<3;i++)await send('问问搜寻进展');
 assert.equal(run('state.schoolStory.student'),'saber');
 assert.equal(run('state.people.saber.place'),'school_yard');
  reset();await send('接电话');
  element('ai').checked=true;
  assert.equal((await send('我把这段录音交给教务处')).schoolStory.response,'shirou');
  element('ai').checked=false;await send('等10分钟');
  assert.equal(run('state.schoolStory.student'),'teacher');
  console.log('chapter submission, ranking, fallback and save restoration OK');
}
main().catch(e=>{console.error(e);process.exitCode=1});
