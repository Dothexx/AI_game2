/* 分钟是世界时间。一回合的分镜、翻页和模型耗时均不影响它。 */
const schoolPlaces=new Set(['school_gate','school_office','school_stairwell','school_yard']);
const worldSchedule=[
 {at:17*60+52,id:'searchStarts'},
 {at:17*60+59,id:'searchEnds'},
 {at:18*60,id:'schoolBarrier'},
 {at:18*60+6,id:'barrierFades'}
];
function clockLabel(minute){
 return [Math.floor(minute/60)%24,minute%60].map(n=>String(n).padStart(2,'0')).join(':');
}
function initWorldClock(s){
 s.worldTime??=17*60+20;
 s.timeline??=[];
 s.searchParty??={goal:'找到士郎，提醒他学校有异常',lastKnownPlace:'warehouse',phase:'planning'};
 if(!s.people.archer)s.people.archer={name:'Archer',place:s.people.rin.place,status:'待命',emotion:'平静',
   motive:'掩护',health:'正常',energy:'一般',affinity:0};
 s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
}
function timedEvent(s,id,place,witnesses,label){
 const event={id,kind:'world',time:s.worldTime,tick:s.log.length,place,witnesses,label};
 s.timeline.push(event);
 return event;
}
function applyDeadline(s,id){
 const party=s.searchParty,rin=s.people.rin,archer=s.people.archer;
 if(id==='searchStarts'){
   const origin=rin.place;
   if(origin===s.place){
    // 已经见过面就不再重新自我介绍：她补一句新信息，不当陌生人。
    const met=party.phase==='met'||s.log.some(b=>b.who==='rin');
    party.phase='met';
    timedEvent(s,id,origin,[...s.present],'凛当面示警');
    // 已在校内追查异常：不再重复示警“学校有异常”，只报新读数，不另起一个话题。
    if(schoolPlaces.has(s.place))return '凛看了一眼手机，眉头收紧：“残余还在涨，源头就在这栋楼里。先把手头的事收掉，别让它涨满。”';
    // 章节已结束：不再抛新悬念逼玩家选择，读数作为收束后的余波交代。
    if(s.ended)return '凛看了一眼手机，眉头收紧：“学校的魔力还在涨。今晚先记下读数——源头的事，明天再查。”';
    return met?'凛看了一眼手机，眉头收紧：“学校的魔力还在涨，比我们分开时更明显了。你打算怎么办？”':'凛叫住你：“学校的魔力不对劲。你最后一次去学校是什么时候？”';
   }
   party.phase='traveling';party.from=origin;party.to=party.lastKnownPlace;
   party.arrival=worldSchedule[1].at;
   relocate(s,['rin','archer'],'night_town');rin.status=archer.status='行动';
   timedEvent(s,id,origin,['rin','archer'],'凛和 Archer 动身寻找士郎');
   if(s.place==='night_town'){
     party.phase='met';
     timedEvent(s,'metOnRoad',s.place,[...s.present],'凛在途中遇见士郎');
     return '街角传来熟悉的声音。凛和 Archer 停下脚步：“正要去仓库找你。学校有异常。”';
   }
   return null;
 }
 if(id==='searchEnds'){
   if(party.phase!=='traveling'){timedEvent(s,id,rin.place,[],'寻找行程已结束');return null}
   relocate(s,['rin','archer'],party.to);rin.status=archer.status='待命';
   party.phase=s.place===party.to?'knocking':'waiting';
   timedEvent(s,id,party.to,s.place===party.to?[...s.present]:['rin','archer'],'凛和 Archer 抵达仓库');
   return party.phase==='knocking'?'仓库门响了三下。门外是凛和 Archer。“士郎，你在里面吗？”你可以开门，也可以先不应声。':null;
 }
 if(id==='barrierFades')return fadeBarrier(s);
 const warned=(s.worldEvents||[]).some(e=>e.kind==='speech'&&e.listener==='school_duty_teacher'&&/危险|不安全|出事|险情/.test(e.content));
 s.barrier={active:true,at:s.worldTime,evacuation:warned?'evacuated':'sheltering'};
 const witnesses=Object.keys(s.people).filter(who=>schoolPlaces.has(s.people[who].place));
 timedEvent(s,id,'school_gate',witnesses,'学校结界发动');
 return schoolPlaces.has(s.place)?schoolReport(s):null;
}
// 结界不是永恒背景：六分钟后自行消退，滞留在学校的人获得新的局面。
function fadeBarrier(s){
 if(!s.barrier?.active)return null;
 s.barrier.active=false;s.barrier.fadedAt=s.worldTime;
 const witnesses=Object.keys(s.people).filter(who=>schoolPlaces.has(s.people[who].place));
 timedEvent(s,'barrierFades','school_gate',witnesses,'学校结界消退');
 return schoolPlaces.has(s.place)?'覆住校舍的红光忽然敛去，警铃停了。走廊深处传来门轴转动的声音——锁着的门，自己开了。':null;
}
function schoolReport(s){
 return s.barrier.evacuation==='evacuated'?'结界的红光覆住校舍。值班老师已按之前的警告带学生撤出了教学楼。':
   '结界的红光覆住校舍。警铃响起，仍在楼里的学生在老师指引下就地避险。';
}
function actionMinutes(s,text){
 const wait=text.match(/^(?:我)?(?:原地)?(?:等待|等候|等)(\d{1,3})分钟[。！]?$/);
 if(wait)return {minutes:Math.max(1,Number(wait[1])),wait:true};
 if(/^(?:等到天黑|等待|原地等待|等到傍晚)[。！]?$/.test(text))return {minutes:Math.max(5,1080-s.worldTime),wait:true};
 if(travelOrder(s,text))return {minutes:4};
 if(/调查|搜寻|检查/.test(text))return {minutes:3};
 return {minutes:2};
}
function clockTurn(s,text,line,who='旁白'){
 const start=s.log.length;
 beat(s,'shirou',text);beat(s,who,line);
 s.diary.push({start,at:s.log.length-1,place:s.place,text,result:line,event:'世界动态'});
 return s;
}
function advanceWorld(old,text){
 const s=structuredClone(old);
 initWorldClock(s);
 if(!text.trim()||text.trim().length>500||s.ended)throw Error('当前无法执行这个行动。');
 const cost=actionMinutes(s,text.trim()),end=s.worldTime+cost.minutes;
 const answer=s.searchParty.phase==='knocking'&&s.place==='warehouse'&&/^(?:我)?(?:开门|打开仓库门|请他们进来|不应声|暂不开门)[。！]?$/.test(text);
 // 回应敲门在当下发生，可赶在下一分钟的结界之前。
 if(answer){
   const opened=!/不/.test(text);
   s.searchParty.phase=opened?'met':'waiting';
   timedEvent(s,opened?'doorOpened':'doorIgnored',s.place,[...s.present],opened?'士郎开门见凛':'屋内没有回应');
   return {done:clockTurn(s,text,opened?'凛一进门便说：“学校的魔力正在聚集。我们来找你一起确认。”':'你没有应声。门外安静下来。',opened?'rin':'旁白')};
 }
 for(const event of worldSchedule){
   if(event.at>end||s.timeline.some(e=>e.id===event.id))continue;
   s.worldTime=event.at;
   const line=applyDeadline(s,event.id);
   if(line){
     if(event.id==='schoolBarrier')s.sawBarrier=true;
     // 世界事件不再吞掉玩家本回合：先照常处理输入，事件作为追加一拍落在回合末尾。
     return {base:s,worldBeat:{who:['searchStarts','searchEnds'].includes(event.id)?'rin':'旁白',line}};
   }
 }
   s.worldTime=end;
   // 晚祷钟点是硬事实：跨过六点时按世界钟补一拍，神父不再说“还有十分钟”这种过期的话。
   const q=schoolThread(s);
   if(q.followUp&&!q.vespersMissed&&s.place!=='church'&&old.worldTime<18*60&&end>=18*60&&!s.fired.includes('chapel-answer')){
     q.vespersMissed=true;
     const line='手机震了一下。陌生号码发来一张照片：教堂地下室的门开着，里面空了。配着一行字：“晚祷结束了。他走了。”之后再没有消息。';
     timedEvent(s,'vespersMissed',s.place,[...s.present],'晚祷已过，伤者被转移，纸条线索中断');
     return {base:s,worldBeat:{who:'旁白',line}};
   }
 if(cost.wait)return {done:clockTurn(s,text,'你在'+places[s.place]+'等到了 '+clockLabel(end)+'。')};
 return {base:s};
}
function observeArrival(s,old){
 if(s.searchParty.phase==='knocking'&&s.place!=='warehouse')s.searchParty.phase='waiting';
 if(s.barrier?.active&&!s.sawBarrier&&schoolPlaces.has(s.place)){
   s.sawBarrier=true;
   timedEvent(s,'barrierObserved',s.place,[...s.present],'目击学校结界及疏散结果');
   beat(s,'旁白',schoolReport(s));
 }else if(s.searchParty.phase==='waiting'&&s.place==='warehouse'&&old.place!==s.place){
   s.searchParty.phase='met';
   beat(s,'rin','凛从仓库门边站起身：“终于等到你了。学校那边有异常。”');
 }else return;
 const entry=s.diary.at(-1);
 entry.at=s.log.length-1;entry.result=s.log.at(-1).text;
}
