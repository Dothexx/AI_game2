const placeArt=id=>id==='school_office'||id==='school_stairwell'||id==='school_yard'?'school_gate':id==='rin_house'?'shirou_house':id==='outside'?'night_town':id;
const $=id=>document.getElementById(id);
const key='fuyuki.vn.1';
let state=chapterStart(),cursor=0,busy=false;
try{const saved=JSON.parse(localStorage.getItem(key));if(saved?.state?.log?.[saved.cursor])({state,cursor}=restoreChapterSave(saved))}catch{}
function save(){try{localStorage.setItem(key,JSON.stringify({state,cursor}))}catch{$('error').textContent='浏览器无法保存本次进度。'}}
function draw(){
 const b=state.log[cursor],pending=cursor<state.log.length-1;
 document.body.style.backgroundImage='url(art/'+placeArt(b.place)+'.webp)';
 $('portrait').hidden=!Object.hasOwn(names,b.face);
 if(!$('portrait').hidden)$('portrait').src='art/'+b.face+'.webp';
 $('portrait').alt=personName(b.graph||state,b.face);
 $('place').textContent=places[b.place];$('chapter').textContent='第 '+b.chapter+' 章'+(state.episode?' · '+clockLabel(b.graph.worldTime??1040):'');
 $('speaker').textContent=personName(b.graph||state,b.who);$('line').textContent=b.text;
 $('count').textContent='第 '+(cursor+1)+' 拍';$('next').hidden=!pending;
 $('entry').hidden=pending||state.ended;$('restart').hidden=pending||!state.ended;
 $('hint').textContent=pending?'Enter · 下一句':state.ended?'本篇结束':(state.episode?'Enter · 发送行动或台词':'Enter · 发送　／　输入「继续」推进主线');
 $('lead').hidden=pending||state.ended||!state.episode;
 if(!$('lead').hidden){
   $('leadText').textContent=schoolCaption(state);
   const suggestions=schoolOptions(state);
   for(const [i,id] of ['ideaA','ideaB'].entries()){
     $(id).textContent=suggestions[i];$(id).disabled=busy;
     $(id).onclick=()=>{if(!busy){$('command').value=suggestions[i];$('entry').requestSubmit()}};
   }
 }
 $('send').disabled=busy;$('command').disabled=busy;
}
function next(){if(cursor<state.log.length-1){cursor++;save();draw();if(!$('entry').hidden)$('command').focus()}}
$('next').onclick=next;
document.addEventListener('keydown',e=>{if($('launch').hidden&&e.key==='Enter'&&!e.isComposing&&!$('panel').open&&document.activeElement?.tagName!=='BUTTON'&&!$('next').hidden){e.preventDefault();next()}});
function sameVal(a,b){return JSON.stringify(a??null)===JSON.stringify(b??null)}
// 末拍没有状态差时，选择码与 chapter.js「交还决定」同一顺序，只读已提交的状态。
// turnEvents 是本回合新增的情节标记：钟声刚响过就不再问「要不要问钟声」，落到下一档选择。
function pendingChoice(g,turnEvents=[]){
 if(g.ended)return null;
 const events=g.events||[],present=g.present||[];
 if(events.includes('chapel-answer')&&g.place==='church')return 'door';
 // 已在教会且 Saber 不在场：先交代她的去向，不再问“要不要去教会”。
 if(!present.includes('saber'))return g.place==='church'?null:'reunite';
 // 契约只在召唤现场或她于教会主动提出后成为选项，不在半路上凭空弹出。
 if(!g.contract&&present.includes('saber')&&(g.place==='warehouse'||g.place==='church'))return 'contract';
 // 钟声本回合刚响过、或士郎已知其含义，都不再问「要不要问钟声」，落到下一档。
 if(g.place==='church'&&present.includes('saber')&&!turnEvents.includes('chapel-bell')&&!(g.knowledge?.shirou||[]).includes('bell'))return 'bell';
 if(g.place==='church'&&g.promise&&g.promise.status==='open')return 'keep';
 // 约定已订立就不再提供「约她会合」，避免重问刚执行完的选项。
 if(g.promise)return null;
 return 'depart';
}
function frameDelta(before,graph,isLast){
 const set=[],add=[],affinity=[];
 const people=new Set([...Object.keys(before.people||{}),...Object.keys(graph.people||{})]);
 for(const who of people){
  const from=before.people?.[who]?.place??null,to=graph.people?.[who]?.place??null;
  if(from!==to)set.push({k:'place',who,from,to});
 }
 for(const k of ['promise','contract','ended','clues'])if(!sameVal(before[k],graph[k]))set.push({k,from:before[k]??null,to:graph[k]??null});
 const oldKnow=before.knowledge||{},nowKnow=graph.knowledge||{};
 for(const who of Object.keys(nowKnow)){const had=new Set(oldKnow[who]||[]);for(const v of nowKnow[who])if(!had.has(v))add.push({k:'knowledge',who,v})}
 const hadEvents=new Set(before.events||[]);
 for(const v of graph.events||[])if(!hadEvents.has(v))add.push({k:'event',v});
 for(const who of people){const by=(graph.people?.[who]?.affinity??0)-(before.people?.[who]?.affinity??0);if(by)affinity.push({who,by})}
 const empty=!set.length&&!add.length&&!affinity.length;
 return {set,add,affinity,choice:isLast&&empty?pendingChoice(graph):null};
}
async function rankReports(request){
 const memories=new Map();
 for(const who of request.before.present){
   for(const e of memoriesFor(state,who,request.text))memories.set(e.id,e);
 }
 request.before.experiences=[...memories.values()].map(({id,speaker,witnesses})=>({id,speaker,witnesses}));
 request.before.items=inventoryAt({...state,people:request.before.people}).worldItems.filter(x=>x.holder&&request.before.present.includes(x.holder));
 const response=await fetch('/church/rank',{method:'POST',signal:AbortSignal.timeout(2500),
   headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
 if(!response.ok)throw Error('排序服务不可用');
 return (await response.json()).scores;
}
const fillerBlocks=new Set(['夜间动静','观察现场','交还决定']);
function needsInterlude(planned,start){
 return !planned||planned.diary.at(-1).event==='原地交谈'||
   planned.log.slice(start+1).every(b=>fillerBlocks.has(b.route?.chosen));
}
async function generateInterlude(old,text){
 const payload=scriptRequest(old,text);
 delete payload.nextEvent;
 const view=dialogueView(old,text), audience=view.who?[view.who]:[];
 payload.sceneLead=schoolCaption(old);
 payload.threads=threadSummary(old);
 payload.schoolActions=schoolActions(old);
 payload.addressee=view.who;
 payload.memories=view.who?memoriesFor(old,view.who,text):[];
 payload.encounters=Object.values(encounterRoles).filter(role=>(old.people[role.id]?.place??role.place)===old.place).map(role=>role.role);
 const {money,items}=inventoryAt(old);
 payload.inventory={money,items};
 payload.visibleItems=availableItems(old);
 payload.goods=old.place==='shopping_street'?shopGoods:[];
 const observed=new Map((old.worldEvents||[]).map(e=>[e.tick,e.witnesses]));
 for(const e of old.worldEvents||[]){
   if(e.kind==='transfer'&&e.action==='steal')observed.set(e.tick-1,e.witnesses);
   if(Number.isInteger(e.inputTick))observed.set(e.inputTick,e.witnesses);
 }
 payload.history=old.log.filter(b=>audience.every(id=>(observed.get(b.tick)||b.graph?.present||[]).includes(id))&&b.place===old.place).slice(-18).map(b=>[b.who,b.text]);
 payload.model=localStorage.getItem('fuyuki.model')||'';
 const response=await fetch('/interlude',{method:'POST',signal:AbortSignal.timeout(100000),
   headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
 // 一次失败重试一次：网络或超时抖动不该让整回合退回本地回应。
 let plan;
 if(response.ok)plan=await response.json();
 else{
   const retry=await fetch('/interlude',{method:'POST',signal:AbortSignal.timeout(100000),
     headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
   if(!retry.ok)throw Error();
   plan=await retry.json();
 }
 const chat=plan.mode==='chat';
 if(plan.schoolAction){
   if(plan.mode!=='director'||!payload.schoolActions.includes(plan.schoolAction))throw Error();
   const next=schoolAction(old,text,plan.schoolAction);
   if(!next)throw Error();
   return next;
 }
 if(plan.personAction){
   if(plan.mode!=='director'||plan.itemAction||plan.offer)throw Error();
   const turn=encounterTurn(old,text,plan.personAction);
   if(!turn)throw Error();
   return turn;
 }
 if(plan.itemAction){
   const intent=plan.itemAction;
   if(plan.mode!=='director'||plan.offer||!intent||!['search','pickup','drop','give','steal'].includes(intent.action)||
      Object.keys(intent).some(k=>!['action','item','target'].includes(k))||
      (intent.action!=='search'&&typeof intent.item!=='string')||isReportedAction(text))throw Error();
   const turn=worldItemTurn(old,text,intent);
   if(!turn)throw Error();
   return turn;
 }
 if((!chat&&plan.mode!=='director')||!Array.isArray(plan.beats)||(chat&&plan.beats.length>6))throw Error();
 for(const b of plan.beats){
   if(!b||!['旁白',...Object.keys(old.people||names).filter(id=>id!=='shirou')].includes(b.who)||
      Object.keys(b).some(k=>!['kind','who','text','people'].includes(k))||
      (chat&&b.people!==undefined))throw Error();
   if(b.people!==undefined){
     if(!b.people||typeof b.people!=='object'||Array.isArray(b.people))throw Error();
     for(const [id,change] of Object.entries(b.people)){
       if(!old.present.includes(id)||!change||typeof change!=='object'||Array.isArray(change)||
          Object.keys(change).some(k=>!['place','affinityDelta',...Object.keys(terms)].includes(k)))throw Error();
     }
   }
 }
 if(plan.offer){
   if(chat||old.place!=='shopping_street'||!shopGoods.some(g=>g.key===plan.offer))throw Error();
   return tradeTurn(old,text,plan.offer);
 }
 const next=applyPlan(old,text,plan);
 next.diary.at(-1).event=chat?'支线交谈':'导演支线';
 return next;
}
$('entry').onsubmit=async e=>{
 e.preventDefault();if(busy||!$('command').value.trim())return;
 let notice='';const text=$('command').value;busy=true;draw();$('error').textContent='';
 try{
  if(state.episode==='church-meeting-v1'||asksWithoutActing(text)){
    const church=state.episode==='church-meeting-v1';
    const advanced=church?advanceWorld(state,text):{};
    const base=advanced.base||state;
    const trade=advanced.done||church&&(schoolAction(base,text)||encounterTurn(base,text)||worldItemTurn(base,text)||tradeTurn(base,text));
    let planned;
    try{
      planned=trade||(church?await playChapterTurn(base,text,await churchReady?rankReports:null):conversation(base,text));
    }catch(err){
      if(!(err instanceof UnmatchedChapterIntent)||!$('ai').checked)throw err;
    }
    if(!trade&&church&&$('ai').checked&&needsInterlude(planned,base.log.length)){
      $('error').textContent='正在规划本回合的剧情与对白…';
      try{planned=await generateInterlude(base,text)}catch{
        // 本地已给出有内容的回应时静默沿用；只有垫拍兜底或整回合无响应才报错保留进度。
        const fresh=planned?planned.log.slice(base.log.length+1):[];
        const substantive=fresh.some(b=>b.route?.chosen&&!fillerBlocks.has(b.route.chosen))||
          (planned&&['支线交谈','原地交谈'].includes(planned.diary.at(-1).event)&&fresh.length>=3);
        if(!substantive)throw Error('这一回合没有回应，进度已保留。再说一次你想做的事。');
      }
    }else if(!trade&&$('ai').checked){
      // 导演回合先压拍再渲染：动作先行，正文按提交的状态差重写。
      if(planned.diary.at(-1).event==='导演支线')planned=compressInterlude(planned,base.log.length);
      const talk=planned.diary.at(-1).event==='原地交谈';
      const view=dialogueView(base,text),frames=planned.log.slice(base.log.length+1);
      const renderable=frames.length>=3&&frames.every(b=>b.route&&b.route.before&&b.graph);
      const payload={player:text,initial:view,model:localStorage.getItem('fuyuki.model')||'',contract:planned.contract};
      if(!talk&&renderable){
        const turnEvents=new Set();
        const interlude=planned.diary.at(-1).event==='导演支线';
        payload.frames=frames.map((b,i)=>{
          const d=frameDelta(b.route.before,b.graph,false);
          for(const a of d.add)if(a.k==='event')turnEvents.add(a.v);
          // 章节块的台词是作者写定的回应（如言峰的对质），随帧下发照写，不让渲染器按旧事件文重写。
          if(!interlude&&b.route&&b.text)d.authored=b.text;
          // 导演回合的悬念在末拍正文里，不套章节的选择码；章节回合维持原逻辑。
          // 学校场景的末拍用章节写好的提示：选择码里的“去教会会合”与校内处境对不上。
          const schoolScene=planned.episode&&schoolPlaces.has(planned.place);
          if(!interlude&&!schoolScene&&i===frames.length-1&&!d.set.length&&!d.add.length&&!d.affinity.length)d.choice=pendingChoice(b.graph,[...turnEvents]);
          return {who:b.who,delta:d};
        });
        // 导演末拍把已写好的悬念交给渲染器照写；若它恰好等于某个章节问句，仍走选择码保证可解析。
        const CHOICE_TEXT={'打开地下室的门，还是守住门口？':'door','答应契约，还是先问来历？':'contract',
          '向神父询问第二声钟的含义，还是先不问？':'bell','留下等 Saber 赴约，还是独自去问神父？':'keep',
          '留在原地调查，还是动身去教会与 Saber 会合？':'reunite','自己去教会、派 Saber 先去，还是留在原地？':'depart'};
        if(interlude){
          const last=frames.at(-1),d=payload.frames.at(-1).delta;
          const code=CHOICE_TEXT[last.text.trim()];
          if(code){d.choice=code;delete payload.closing}
          else payload.closing=last.text;
        }
      }
      if(talk||payload.frames){
      $('error').textContent='正在根据已提交的状态差写对白…';
      try{
        let res=await fetch(talk?'/dialogue':'/render',{method:'POST',signal:AbortSignal.timeout(100000),headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
        if(!res.ok)throw Error();
        const data=await res.json();
        if(talk){
          if(!Array.isArray(data.beats)||data.beats.length<3||data.beats.length>6||
             data.beats.some(b=>!['gesture','speech'].includes(b.role)||typeof b.text!=='string'||!b.text.trim()||(b.role==='speech'&&!view.who)))throw Error();
          planned.log.length=base.log.length+1;
          for(const b of data.beats)beat(planned,b.role==='speech'?view.who:'旁白',b.text);
        }else{
          if(!Array.isArray(data.lines)||data.lines.length!==frames.length||data.lines.some(t=>typeof t!=='string'||!t.trim()))throw Error();
          frames.forEach((b,i)=>{
            // 作者写定的台词（章节回应、移动过渡）不被渲染器改写：第二人称与时序以写定的为准。
            if(payload.frames[i].authored)b.text=payload.frames[i].authored;
            else b.text=data.lines[i];
          });
        }
        planned.diary.at(-1).at=planned.log.length-1;
        planned.diary.at(-1).result=planned.log.at(-1).text;
      }catch{
        // 渲染失败不外露幕后提示：作者写定的台词已在本地，玩家看到的仍是完整剧情。
        // 只有整回合都没有任何正文时才需要提示，这里 frames 都有写定文本，静默沿用。
        if(payload.frames)frames.forEach((b,i)=>{if(payload.frames[i].authored)b.text=payload.frames[i].authored});
        planned.diary.at(-1).at=planned.log.length-1;
        planned.diary.at(-1).result=planned.log.at(-1).text;
      }
      }
    }
    if(church){
      if(!['物品','人物互动','世界动态'].includes(planned.diary.at(-1).event))recordSpeech(planned,base.log.length);
      if(planned.photoSession?.place!==planned.place)delete planned.photoSession;
      if(planned.place!=='shopping_street')delete planned.shopOffer;
    }
    if(church){observeArrival(planned,state);continueSchoolScene(planned,state)}
    // 本回合触发的世界事件追加在玩家行动之后，不再顶掉玩家的输入；只有说话人在场才借其口。
    if(advanced.worldBeat){
      const wb=advanced.worldBeat,who=wb.who==='旁白'||planned.present.includes(wb.who)?wb.who:'旁白';
      beat(planned,who,wb.line);
      const entry=planned.diary.at(-1);entry.at=planned.log.length-1;entry.result=wb.line;
    }
    state=planned;
  }else{state=localTurn(state,text)}
  cursor++;save();$('command').value='';$('error').textContent=notice;
 }catch(err){$('error').textContent=err.message}finally{busy=false;draw()}
};
function add(parent,tag,text,cls){const node=document.createElement(tag);node.textContent=text;if(cls)node.className=cls;parent.append(node);return node}
function panel(mode){
 const root=$('content');root.replaceChildren();$('title').textContent={map:'冬木地图',diary:'士郎的日记',backlog:'对话回想'}[mode];
 const read=state.log.slice(0,cursor+1),b=read.at(-1);
 if(mode==='map'){
  const grid=add(root,'div','','places'),detail=add(root,'p','');
  for(const [id,name] of Object.entries(places)){
   
   const visits=read.filter(x=>x.place===id),status=id===b.place?'当前位置':visits.length?'已到访':'未到访';
   const people=b.graph?.people||roster({place:b.place,present:b.graph?.present||[b.face,'shirou']});
   const here=Object.entries(people).filter(([,p])=>p.place===id);
   const btn=add(grid,'button',name+' · '+status+'　'+(here.map(([id])=>personName(b.graph,id)).join('、')||'无人'));
   btn.style.backgroundImage='linear-gradient(#10182455,#101824bb),url(art/'+placeArt(id)+'.webp)';
   btn.onclick=()=>{detail.replaceChildren();add(detail,'b',name);for(const [who,p] of here)add(detail,'div',personName(b.graph,who)+' · '+p.status+'｜动机：'+(p.motive||'未记录')+'｜情绪：'+(p.emotion||'未记录')+'｜身体：'+(p.health||'未记录')+'｜体力：'+(p.energy||'未记录')+'｜对士郎好感：'+(p.affinity??'未记录'));for(const [who] of here){
     const facts=(b.graph?.knowledge?.[who]||[]).map(k=>({bell:'两声钟与地下室',scar:'仓库枪痕',seal:'令咒仍有感应'}[k]||k));
     const heard=(state.worldEvents||[]).filter(e=>e.tick<=cursor&&e.witnesses.includes(who)).slice(-4);
     for(const e of heard)add(detail,'div',e.kind==='speech'?personName(b.graph,e.speaker)+'曾说：“'+e.content+'”':'目击'+({purchase:'购买',light:'点亮',discover:'发现',transfer:transferNames[e.action],encounter:'相遇',photoRequest:'拍照请求',photoConsent:'同意拍照',photoDecline:'婉拒拍照',photo:'拍照'}[e.kind]||'物品变化')+'：'+(e.label||personName(b.graph,e.person)));
     if(facts.length)add(detail,'div',personName(b.graph,who)+'的见闻：'+facts.join('、'));
   }
   if(b.graph?.promise&&here.some(([id])=>id==='saber'))add(detail,'div','教会会合约定 · '+(b.graph.promise.status==='kept'?'已履行':'待履行'));
   const floor=inventoryAt(state,cursor).worldItems.filter(x=>!x.holder&&x.place===id);
   if(floor.length)add(detail,'div','已发现的物品：'+floor.map(x=>x.name).join('、'));
   if(!here.length)add(detail,'div','当前无人驻留。')};
  }
 }else if(mode==='diary'){
  if(state.episode){
    const inv=inventoryAt(state,cursor);
    add(root,'p','余额 '+inv.money+' 元 · 随身物品：'+(inv.items.map(x=>x.name+(x.lit?'（已点亮）':'')).join('、')||'无'));
  }
  const entries=state.diary.filter(d=>d.at<=cursor);
  if(!entries.length)add(root,'p','读完一次行动的回应后，见闻会记在这里。');
  for(const d of entries.slice().reverse()){const item=add(root,'section','','record');add(item,'b',places[d.place]+(d.event?' · '+d.event:''));add(item,'div',d.text);add(item,'div',d.result)}
 }else{for(const x of read){
    const item=add(root,'div',personName(x.graph||state,x.who)+'　'+x.text,'record');
    if(x.route){const d=add(item,'details','');add(d,'summary','本拍决策 · '+x.route.chosen);
      add(d,'div','合格候选与规则优先级：'+x.route.candidates.map(([id,n])=>id+' '+n).join('、'));
      if(x.route.reportScores)add(d,'div','见闻网络评分：'+Object.entries(x.route.reportScores).map(([id,n])=>id+' '+n.toFixed(2)).join('、'));
      const before=x.route.before, after=x.graph;
      for(const k of ['people','knowledge','promise','contract','events','ended']){
        if(JSON.stringify(before[k])!==JSON.stringify(after[k]))add(d,'div',k+' → '+JSON.stringify(after[k]));
      }
    }
  }}
 $('panel').showModal();
}
for(const mode of ['map','diary','backlog'])$(mode).onclick=()=>panel(mode);
$('close').onclick=()=>$('panel').close();
$('restart').onclick=()=>{state=chapterStart();cursor=0;save();draw()};
let churchReady=Promise.resolve(false);
if(location.protocol==='http:'){
 fetch('/capabilities').then(r=>r.json()).then(x=>{$('modelLabel').hidden=!x.ai;$('ai').checked=Boolean(x.ai)}).catch(()=>{});
 churchReady=fetch('/church/status',{signal:AbortSignal.timeout(2500)}).then(r=>r.ok?r.json():null).then(x=>!!x?.report_ranking).catch(()=>false);
}
draw();
