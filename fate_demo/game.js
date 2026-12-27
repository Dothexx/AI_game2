const places={warehouse:'卫宫宅仓库',church:'冬木教会',night_town:'冬木街头',cavern:'地下空洞',outside:'城外',school_gate:'学校门口',school_stairwell:'学校西楼梯',school_yard:'学校操场',shirou_house:'卫宫宅',shopping_street:'商店街',riverside:'河岸',forest:'森林',rin_house:'远坂宅',school_office:'教师办公室'};
const names={shirou:'士郎',saber:'Saber',rin:'远坂凛',lancer:'Lancer',kotomine:'言峰绮礼'};
const scenes=[
 [1,'warehouse',['shirou','saber'],'仓库地面的光纹渐渐熄灭。一名持剑的少女从阵中抬起头。','saber','回应召唤而来。你愿意与我一同作战吗？'],
 [1,'warehouse',['shirou','saber','lancer'],'门上多出三个枪孔。院中，蓝衣的从者收回长枪。','lancer','原来如此。刚才那道光，是你的剑啊。'],
 [2,'church',['shirou','saber','rin','kotomine'],'凛带你穿过坡道。教会的门开着，神父正在等候。','kotomine','在许愿之前，你可曾问过，谁来付出代价？'],
 [3,'night_town',['shirou','rin','saber'],'街灯次第熄灭。凛展开地图，一侧是居民区，一侧是魔力的源头。','rin','两边都需要人。士郎，你先去哪边？'],
 [4,'cavern',['shirou','saber'],'地下空洞传来沉重的回响，暗红的光映上岩壁。','saber','下令吧，士郎。由你决定我们如何结束这一夜。']
];
const clues=['光纹在回应手背的红痕。','三个枪孔的方向指向同一个落脚点。','神父避开了有关祭品的问题。','停电的街区沿着同一条灵脉。','地下的纹路全汇向同一点。'];
function personName(s,id){return s.people?.[id]?.name||names[id]||id}
function beat(s,who,text){
 s.log.push({who,text,place:s.place,chapter:s.chapter,scene:s.scene,face:(s.people?.[who]||names[who])?who:s.face,tick:s.log.length,graph:graphView(s)});
}
function graphView(s){
 return {tick:s.log.length,...(s.worldTime!==undefined?{worldTime:s.worldTime,...(s.sawBarrier?{schoolBarrier:s.barrier}: {})}:{}),...(s.episode?{knowledge:structuredClone(s.knowledge),promise:structuredClone(s.promise)}:{}),people:structuredClone(roster(s)),place:s.place,present:[...s.present],chapter:s.chapter,trust:s.trust,clues:s.clues,
   rescued:s.rescued,contract:s.contract,ended:s.ended,events:[...s.fired]};
}
function enter(s){
 const [chapter,place,present,arrival,face]=scenes[s.scene];
 Object.assign(s,{chapter,place,present,face});
 beat(s,'旁白',arrival);
}
function initial(){
 const s={scene:0,trust:0,clues:0,rescued:false,contract:false,ended:false,fired:[],diary:[],log:[]};
 enter(s);return s;
}
function interpret(text){
 if(/不.{0,3}(?:想|愿|能|要)?(?:签订|缔结|接受)?契约|拒绝|不要|不同意|不离开|不撤离|不走/.test(text))return 'hold';
 // 「契约签了以后要承担什么」是提问不是缔约：先于缔约判定，避免问代价被当成签字。
 if(/契约.{0,12}(?:什么|代价|付出|承担|意味着|条件)|(?:签|缔结|接受).{0,6}(?:之前|以前).{0,10}(?:明白|清楚|知道|问)/.test(text))return 'talk';
 // 「契约我答应」这类宾语前置也是缔约表态，先于其他判定。
 if(/契约.{0,4}(?:答应|接受|同意|签订|缔结)|(?:答应|接受|同意).{0,4}契约/.test(text))return 'bond';
 if(/退出战争|撤离冬木|离开冬木/.test(text))return 'leave';
 if(/救|护送|保护|掩护/.test(text))return 'aid';
 // 催促出发是行动而不是闲聊：要求祈使或第一人称，避免“刚才看到的打架”误判成出发。
 // 「那就冲/冲出去/拉开门闩」也是出发指令。
 if(/现在就走|马上走|立刻出发|这就走|快出发|先出门|跟我(?:一起)?走|我们走|出发吧|走吧|带我去|我们(?:现在|立刻|马上)?(?:去|出发|动身)|那就冲|冲出去|拉开门闩|开门出去|你开路|跟着你冲|跟你冲|我跟着你|我跟着|跟着你/.test(text))return 'go';
 if(/看看|检查|调查|观察|线索|搜索|翻找|勘察/.test(text))return 'probe';
 if(/合作|联手|相信|信任|并肩|同意|握手|答应/.test(text))return 'bond';
 if(/前进|继续|出发|跟上|动身|带路/.test(text))return 'go';
 return 'talk';
}
function response(s,text,kind){
 if(kind==='hold')return '明白。我会等你，你想清楚再告诉我。';
 if(/名字|是谁|叫什么|自我介绍/.test(text))return '你可以叫我'+names[s.face]+'。';
 if(/疼|伤|没事|还好吗/.test(text))return '我还能行动。谢谢你惦记。';
 if(/这里|哪儿|哪里|情况|发生/.test(text))return '这里是'+places[s.place]+'。'+clues[s.scene];
 if(/你好|晚上好|谢谢/.test(text))return '嗯，我听见了。你还有什么想知道的？';
 return '你提到了「'+text.slice(0,40)+'」。我听着。如果已经想好了，我们可以继续走。';
}
function advance(old,raw,library,interpretation=null){
 const text=raw.trim();
 if(!text || text.length>500 || old.ended)throw Error('请输入 1 到 500 字的行动或台词。');
 const s=structuredClone(old),kind=interpretation?.intent||interpret(text);
 const start=s.log.length;
 beat(s,'shirou',text);
 if(kind==='talk'||kind==='hold'){
   beat(s,'旁白',names[s.face]+'停下动作，转向士郎。');
   beat(s,s.face,response(s,text,kind));
   beat(s,'旁白',kind==='hold'?'两人留在原地，暂缓了行动。':'短暂的交谈结束，周围的动静重新清晰起来。');
 }else if(kind==='leave'){
   beat(s,'旁白','士郎转身向城外走去。');
   beat(s,'shirou','我已经决定离开冬木。');
   s.place='outside';s.present=['shirou'];s.face='shirou';s.ended=true;
   beat(s,'尾声','你沿着河岸走出冬木。回头时，街灯已经隐入晨雾。');
 }else{
   const e=library[s.scene],r=e.requires;
   if(s.chapter<r['world.chapter'][1]||!r['world.place'][1].includes(s.place)||!r['world.present'][1].every(p=>s.present.includes(p))||s.fired.includes(e.id))throw Error('场景条件不满足');
   if(kind==='probe'){s.clues++;beat(s,'旁白',clues[s.scene]);}
   if(kind==='aid'){s.trust++;if(s.place==='night_town')s.rescued=true;beat(s,'旁白',s.rescued&&s.place==='night_town'?'居民跟在你身后，跑进了避难所。':'你让身后的人先退到安全处。');}
   if(kind==='bond'){s.trust+=2;beat(s,'saber','我明白。接下来，一同前行。');}
   if(kind==='go')beat(s,'旁白','士郎迈出一步，在场的人循声望去。');
   s.fired.push(e.id);beat(s,s.face,scenes[s.scene][5]);
   if(s.scene===0){s.contract=true;beat(s,'旁白','手背上的令咒亮起，你与剑士的契约成立了。');}
   if(s.scene+1===scenes.length){
     s.ended=true;beat(s,'尾声',s.clues>=3?'你沿着调查过的纹路找到供魔之源，指引 Saber 斩断了术式。':s.trust>=5?'Saber 听见你的声音便挥下了剑。你们一起走出了崩塌的空洞。':'岩层开始崩塌。你和 Saber 赶在洞口封闭前回到了地面。');
     if(s.rescued)beat(s,'旁白','回城时，避难所里的人认出了你。');
   }else{s.scene++;enter(s);}
 }
 s.diary.push({at:s.log.length-1,place:old.place,text,result:s.log[s.log.length-1].text,event:s.fired.length>old.fired.length?library[old.scene].title:null,start});
 return s;
}

const terms={
 status:['待命','行动','交谈','观察','战斗','休息','离场'],
 motive:['援助','调查','等待','完成','照料','掩护','撤离','守护','求胜','试探'],
 emotion:['平静','警惕','焦虑','愤怒','悲伤','安心','惊讶','坚定'],
 health:['正常','轻伤','重伤','失能'],energy:['充沛','一般','疲惫','耗尽']
};
function roster(s){
 const people=structuredClone(s.people||{
   shirou:{place:'warehouse',status:'警觉'},saber:{place:'warehouse',status:'戒备'},
   lancer:{place:'night_town',status:'巡视'},rin:{place:'school_gate',status:'调查'},
   kotomine:{place:'church',status:'等待来访者'}
 });
 const motives={shirou:'调查',saber:'守护',rin:'调查',lancer:'调查',kotomine:'试探'};
 for(const [id,p] of Object.entries(people)){
   const defaults={status:'待命',motive:motives[id],emotion:'平静',health:'正常',energy:'一般'};
   for(const [field,values] of Object.entries(terms)){
     if(!values.includes(p[field])){
       if(p[field])p.legacy={...p.legacy,[field]:p[field]};
       p[field]=defaults[field];
     }
   }
   p.affinity??=0;
 }
 for(const id of s.present)people[id].place=s.place;
 return people;
}
function scriptRequest(s,text){
 return {terms,requiredArrival:travelOrder(s,text),mustStay:stationaryPeople(s,text),player:text,initial:graphView(s),peopleNames:Object.fromEntries(Object.keys(roster(s)).map(id=>[id,personName(s,id)])),places,
   history:s.log.slice(-12).map(b=>[b.who,b.text]),nextEvent:events[s.fired.length]||null,...(s.episode&&typeof schoolCaption==='function'?{threads:threadSummary(s)}:{})};
}
// 未完结的线索摘要。导演必须让它们留在场景里，直到解决或明确出事。
function threadSummary(s){
 const q=schoolThread(s),out=[schoolCaption(s)];
 // 空间与通话拓扑是铁的事实：谁在哪、通过什么说话，任何文本不得与之矛盾。
 if(s.episode&&!q.student){
   const where=s.place==='warehouse'?'士郎在卫宫宅仓库':'士郎在'+places[s.place];
   // 老师的搜寻进度只往前走，不倒退：已到器材室门外就不再写他还在逐层喊整层楼。
   const teacherLine=q.teacherHere?'值班老师已到器材室门外，就在士郎身边，他的声音是当面说的，不是广播或电话。不得再写他还在逐层搜寻、喊整层楼或只知道大致方位。':
     (q.stage==='searching'&&q.response==='shirou')?'值班老师已知道孩子的位置（西楼梯器材室），正往那边找，他的声音经孩子的听筒或广播传来，不是另一通电话。不得再写他只知道大致方位。':
     '值班老师在学校楼里逐层搜寻，他的声音经孩子的听筒或广播传来，不是另一通电话。';
   out.push('空间事实（不得推翻）：孩子在学校西楼梯器材室里，不在士郎身边；'+where+'。手机通话连着孩子；'+teacherLine+'玩家若说错位置，角色要自然纠正。');
 }
 // 站在器材室门外：孩子就在一门之隔，写敲门、门内回应都成立，但门还没开。
 if(s.episode&&!q.student&&s.place==='school_stairwell'&&!q.atDoor)out.push('空间事实（不得推翻）：士郎站在器材室门外，孩子就在一门之隔的里面，'+(wireRemoved(s)?'门把上的铁丝已被拆下，门只是没锁的门，推门就能开。':'门从外面被铁丝拧死。可以敲门、隔门说话；门还没有开。'));
 if(q.atDoor&&!q.student)out.push('空间事实（不得推翻）：孩子已听出士郎的声音、确认门外是他，'+(wireRemoved(s)?'门把上的铁丝已经取下，门只是没锁的门。':'铁丝已拧开一半。')+'下一步是开门接他，不得退回没相认过的状态。');
 if(s.episode&&s.place==='school_stairwell'&&s.people.rin?.place==='school_stairwell')out.push('人物事实（不得推翻）：凛和 Archer 是循着学校的异常魔力从校门方向上楼的，此刻与士郎同在器材室门外。Archer 负责望风楼道，凛在帮士郎。');
 // 学生常识：凛和士郎都是本校学生，教学楼的布局他们知道，不得以“没探过”为由放弃常识。
 if(schoolPlaces.has(s.place)&&s.people.rin?.place===s.place)out.push('常识事实（不得违反）：凛和士郎都是穗群原学园的学生。教学楼东西各有一道楼梯，西楼梯下来直通操场侧门，走廊两侧是教室和器材室。被问到楼的布局、别的出路时应按此回答，不得说“没探过别的楼梯”“不知道有没有退路”。');
 // 楼梯下的脚步是悬念不是永恒背景：引擎按回合推进，导演不得让它原地重复。
 if(s.place==='school_stairwell'&&schoolThread(s).withShirou&&!schoolThread(s).stairResolved){
   out.push(schoolThread(s).stairTurns>=2?'局势事实（不得推翻）：楼梯下的人已逼到半层，就在拐角下方。他就是逐层找人的值班老师，只是没弄清上面是谁之前不肯亮脸——写他谨慎、压光、先问话可以，不得把他写成危险来源或另一个可疑人。下一拍他必须露面或发生新的变化（开口、亮牌、退走），不得再写“又响了一下”“再数几息”这类原地重复。':
     '局势事实：楼梯下有人一步一停地上来，是逐层找人的值班老师在确认上面的动静。这是悬念不是危险：最多再渲染一回，之后必须有可见变化；玩家小心移动时应当真的挪出去，不得每回合都拦下。');
 }
 if(schoolThread(s).stairResolved)out.push('已确认：楼梯下的人就是逐层找人的值班老师，他已在楼梯口与众人会合——平台上的人影、问话的男人、值班老师是同一个人，不是两拨人。他已提出带众人撤到操场，脚步声这条线已收束，不得再写成神秘脚步或危险逼近，也不得再写他“找了过来”。');
 // 孩子托付后老师还在楼梯口：玩家问那扇门的来历，老师当面答他知道的，不得说不知道或推给电话。
 if(s.episode&&q.handedToTeacher&&q.teacherAtLanding&&s.people.school_duty_teacher?.place===s.place){
   out.push('空间事实（不得推翻）：孩子已自己下楼去操场，值班老师还留在士郎身边（楼梯口），没有走。玩家可以当面问他器材室那扇门的来历。');
   out.push('已确认的证词（老师知道的）：他上来时门已经被铁丝从外面拧死，拧痕很新；他没有亲眼见过拧门的人，是逐层喊人喊到这层才听见里面有人。他会报给校方查监控。被问“那扇门怎么回事/您见过吗”时按此回答，不得编造他见过拧门的人，也不得说完全不知道。');
 }
 // 时间事实：当前时刻与晚祷余量随线程下发，玩家问时间要能答上。
 if(s.episode&&q.student){
   out.push('时间事实：现在是 '+clockLabel(s.worldTime)+'。'+(q.followUp&&!q.vespersMissed?'纸条上的晚祷六时还有 '+Math.max(0,18*60-s.worldTime)+' 分钟。玩家问时间或期限时按此回答；时限逼近时在场人物可以主动提起。':q.followUp?'晚祷时限已过。':'')+'报时不是台词的填充物：同一个人不得连续两回合都以剩余分钟数收尾，整段最多两人各报一次，其余时候写眼前具体的事。');
 }
 // 在场人物以状态为准：Saber 被派出去就不在仓库，文本不得写她按住门闩或凭空出现。
 if(s.episode&&q.student){
   const saberWhere=s.people.saber?.place;
   if(saberWhere&&saberWhere!==s.place)out.push('空间事实（不得推翻）：Saber 此刻在'+(places[saberWhere]||saberWhere)+(q.saberWindowWatch?'盯着后窗那排钉子（士郎电话里托付的）':'')+'，不在士郎身边。不得写她在场说话或动作；她的消息只能经电话传来。');
 }
 // 通话状态以剧情标记为准：导演不得自行宣布挂断或重连。
 if(q.fetchDone&&q.student==='saber')out.push('人物事实（不得推翻）：孩子已被 Saber 找到，此刻在'+(places[s.people.saber?.place]||'学校操场')+'由她照看，安全，电话已挂断。不得再写孩子独自被困、又跑出来或听筒里传来他的声音；他不会再离开 Saber，除非故事明确演出原因。');
 if(q.childWhere==='yard')out.push('人物事实（不得推翻）：孩子'+(q.unverified?'被一个没露面的人从器材室带出来，放在操场边上，那人走了。他独自在操场，没见到老师，电话还通着，害怕。不得写他“安全/和老师在一起/已获救”。':q.student==='saber'?'已被 Saber 从器材室接出，此刻在学校操场由她照看，安全，电话已挂断。':(q.handedToTeacher?'已被士郎当面托付给值班老师':'已被值班老师从器材室救出')+'，此刻在学校操场，老师陪着他，安全，电话已挂断。')+'所有人都知道这件事。不得再问“孩子在哪/还在器材室吗"'+(q.unverified?'':'，不得写他还跟着士郎')+'。要见他得去操场。'+(q.followUp?'纸条内容已读到：冬木教会，晚祷六时。':q.unverified?'他攥着那张门缝里塞来的纸条，还没人读过背面——让他念给你听。':q.student==='saber'?'他手里攥着那张门缝里塞来的纸条，还没人读过背面——可以请 Saber 电话里念，或去操场当面问他。':'他手里攥着那张门缝里塞来的纸条，还没人读过背面——可以请老师电话里念，或去操场当面问他。'));
 if(q.archerGuard)out.push('人物事实（不得推翻）：士郎已委派 Archer 留在学校照看孩子，Archer 答应了。孩子此刻在 Archer 身边，安全，不在士郎身上也不在电话里。Archer 留在学校，不随士郎移动；士郎去教会时只有自己和点名同行的人。不得再写孩子攥着士郎的袖口或 Archer 在士郎身边说话。');
 if(q.student&&!q.phoneClosed&&!q.withShirou&&q.childWhere!=='yard'&&q.student==='saber')out.push('人物事实（不得推翻）：孩子由 Saber 在'+(places[s.people.saber?.place]||'学校')+'照看，安全。士郎与孩子、Saber 的联系只能经电话。');
 else if(s.episode&&q.student&&!q.phoneClosed&&!q.withShirou&&q.childWhere!=='yard')out.push('通话事实（不得推翻）：电话仍通着，孩子还在听筒那头。不得写“通话结束/挂了电话/屏幕暗了”。');
 // Saber 已动身去接孩子：她在路上或已到，文本不得写她还在士郎身边说话。
 if(q.fetching&&!q.fetchDone)out.push('人物事实（不得推翻）：Saber 已动身去接孩子，不在士郎身边。她的消息只能经电话传来；孩子'+(q.childWhere==='yard'?'独自在操场等着':'还困在器材室里')+'，电话通着。');
 if(q.phoneClosed&&!q.withShirou)out.push('通话事实（不得推翻）：电话已挂断。不得再写听筒里传来孩子的声音或“通话还连着”。玩家若还对着手机跟孩子说话，角色要自然提醒他电话已经挂了、孩子听不见，要联系得重新拨过去或去操场当面说。');
 // 玩家把手机揣进兜里但没挂断：通话仍在，只是隔着布料，不得写成挂断或孩子当面说话。
 if(q.student&&!q.phoneClosed&&!q.withShirou&&q.childWhere!=='yard'&&/揣进兜|放进兜|揣兜|塞进兜|手机.{0,6}兜里/.test(s.log.at(-1)?.text||''))out.push('通话事实（不得推翻）：手机在士郎兜里，通话没有挂断。孩子的声音隔着布料从兜里传出，很轻；他不在士郎身边，不得写他当面说话或递东西。');
 // 孩子性别与处境定死，后续文本不得来回换。获救存疑时不得写成确认安全。
 if(s.episode&&!q.student)out.push('人物事实（不得推翻）：求助的孩子是男孩，全文用“他”，不得写“她”。他在学校器材室里，还没被救出。');
 if(q.student&&q.unverified)out.push('人物事实（不得推翻）：孩子是男孩，用“他”。器材室的门被人从外面拧开，他被带了出来，放在操场边上，那人走了。他独自在操场，没见到老师，电话还通着，害怕。发假短信的是陌生号码，短信发到士郎手机上、孩子看不到。不得写他“已获救/安全/和老师在一起”。玩家应当核实他的处境。');
 else if(q.student&&q.fakeSms)out.push('人物事实（不得推翻）：孩子还在器材室里，'+(wireRemoved(s)?'门把上的铁丝已被拆下，门没锁了，但他不敢自己开，':'门从外面拧死着，他推不开，')+'电话通着。陌生号码给士郎的手机发来“老师找到我了”的假短信和高处拍的操场照片——短信孩子看不到，做局冲的是士郎。不得写成孩子已经出来或已获救。');
 else if(q.student)out.push('人物事实（不得推翻）：获救的孩子是男孩，全文用“他”。他记得自己在学校西楼梯器材室被救，记得是谁接的他。不得写他“不知道这里叫什么”或退回独自被困的状态。'+(q.student==='shirou'?'器材室的门是士郎亲手拧开铁丝拉开的，门已经开过，孩子已被带出。不得再写“门还拧死着/从来没开过/铁丝还拧在门上/孩子还关在里面”——拧痕是旧的痕迹，门此刻是开的。':''));
 if(q.student&&!q.followUp&&q.childWhere==='yard')out.push('孩子攥着一张门缝里塞来的纸条，还没人读过背面。'+(q.student==='saber'?'可以请 Saber 电话里念给你听，或去操场当面问他。':'可以请老师电话里念给你听，或去操场当面问他。'));
 else if(q.student&&!q.followUp)out.push('获救的孩子攥着一张门缝里塞来的纸条，还没人问过上面写了什么。可以让孩子自己念，或请他拍下来。');
 if(q.followUp&&!s.fired.includes('chapel-answer'))out.push('纸条写着：冬木教会，晚祷六时。“神父带他走了”——“他”不是孩子，是另一个被神父带进教会的人。纸条没写这个人是谁、是否受伤：在言峰开口之前，任何角色不得说出“伤者”“受伤的人”，只能说“纸上没写他是谁，得去教会问”。教会六点一过人就转移，这是有截止时刻的一条。'+(s.people.rin&&s.people.rin.place===s.place?'学校楼里的魔力读数异常是凛在查的另一条线：它没有截止时刻。两条线并存时，角色应说清哪条更急、另一条谁在管，不得让玩家同时面对三个没有优先级的目标。':'凛此刻不在场，魔力读数这条线玩家还没见过，不得凭空提起它或把它当成已知情报。'));
 // 纸条的措辞钉死：它是告知伤者去向，不是叫孩子去教会。玩家复述错时在场人物要纠正。
 if(q.followUp)out.push('纸条事实（不得改口）：纸条写的是“神父带他走了”，叫孩子别出声——它是告知另一个人被带往冬木教会、晚祷六时，不是叫孩子六点去教会。玩家把它复述成“让孩子去找神父”时，知情的在场人物要自然纠正。'+(s.fired.includes('chapel-answer')?'言峰已认下：被带走的是个伤者。此后角色可以说“伤者”。':'言峰还没开口，纸上没写那个人是谁、是否受伤——角色不得先说出“伤者”“受伤的人”。'));
 if(q.childName)out.push('人物事实：获救的男孩叫'+q.childName+'，'+(q.childGrade||'四年级')+'。之后写到他用这个名字，不得再写“没有说名字”或让他重新自我介绍。');
 else if(childAlong(s,q))out.push('人物事实：孩子还没说过名字。玩家问他叫什么、几年级时，他应当小声回答（他叫小雨，四年级二班），不得沉默或岔开；引擎会在下一拍记入他的名字。');
 if(q.followUp&&s.fired.includes('chapel-answer'))out.push('言峰已认下伤者：纸条是他托人递出去的。送信的人发现器材室已被别人从外面拧死、里面关着孩子，没有开门，把纸从门缝塞进去借孩子转交——锁门的另有其人，言峰已说会去学校讨说法。伤者就在地下室门后，活着；街上仍有人在找那个人。');
 if(q.surveyDone)out.push('已确认：士郎同意凛的方案后真的上楼测过读数——楼梯口逐层升高，三楼拐角回落，源头在楼板下方，探针穿不透。凛记下了读数分布，说源头今晚之后她来查。角色可以引用这次测量结果，不得说“还没测/没上过楼”。');
 if(s.place==='church'&&s.fired.includes('basement-met')&&!s.ended)out.push('人物事实（不得推翻）：士郎已亲手拉开地下室的门，见过门后的少年——脸色苍白，手腕只剩令咒残痕，把折断的令咒护符交给了士郎，说“我的从者死了，追我的人还在街上”。门开着，少年扶着门框站着。不得再写“门还关着”“隔着门问话”；现在的决定是带他走还是留在神父这里。');
 // 教会门前的对峙按回合升级：导演不得让追兵消失或让局面原地踏步。
 if(s.place==='church'&&s.fired.includes('chapel-answer')&&!s.fired.includes('basement-met')&&!s.fired.includes('guard-held')&&s.doorTicks){
   out.push('局势事实（不得推翻）：'+(s.doorTicks>=3?'追兵已叩响教堂正门，正在台阶上。言峰已明说拦不了太久，玩家必须尽快在“开门带他走”与“留在神父门后”之间拍板；不得再写“你可以慢慢问”“等你开口”这类拖延收尾。':s.doorTicks>=2?'追兵已绕到教堂外墙、停在正门台阶下。威胁在逼近，每一回合都要有可见变化（脚步上台阶、叩门、言峰施压），不得连续两回合写同一种“喘息又轻了一些”。':'街上找伤者的人正在接近教堂。门后的对峙不能原地循环：写局势的变化，不只写玩家挤出一句新台词。'));
 }
 // 魔力读数是凛在查的线：它是什么、查到什么程度，被问到时按此回答，不得只提醒不解释。
 if(q.followUp&&s.people.rin?.place===s.place)out.push('人物事实：凛说的“魔力读数”指她用手机上的术式探针测到的校舍残留魔力浓度——器材室附近最浓，且还在缓慢上涨，像有人在楼里持续抽取魔力。她只知道浓度和走向，不知道施术者是谁；被问到时按此直说，不得只说“我来盯”而不解释这是什么。');
 if(q.phoneClosed&&!q.withShirou)out.push(q.student==='saber'?'电话已挂断，孩子由 Saber 在'+(places[s.people.saber?.place]||'学校')+'照看，安全。这条线已收束。':q.unverified?'':q.childWhere==='yard'?'电话已挂断，孩子在学校操场由值班老师照看。这条线已收束，不必再找孩子。':'电话已挂断，孩子由值班老师照看。这条线已收束，不必再提。');
 if(childAlong(s,q))out.push('空间事实（不得推翻）：获救的孩子就在士郎身边，此刻在'+places[s.place]+'。已发生的位移不得倒退：人不在操场就不得写“在操场上”，要换地方必须由玩家的移动提交。他害怕神父和地下室的门，安置他由玩家决定。'+(q.unverified?'他攥着一张门缝里塞来的纸条，还没人读过背面——让他念给你听。':''));
 if(q.archerGuard)out.push('空间事实（不得推翻）：孩子已交给 Archer 照看，留在学校，不在士郎身边。士郎移动时孩子不随行；不得写孩子攥着士郎的袖口、跟着士郎赶路或在士郎面前说话。');
 if(q.policeCalled)out.push('已报警：接线员登记了孩子的位置，说巡逻车十分钟内到。'+(q.childName?'孩子的名字是'+q.childName+'，已报给接线员。':'接线员还在等孩子的姓名和年级。')+'警察到达前士郎答应陪着孩子，不能一走了之。');
 if(q.policeArrived)out.push('警察已到校门，正在了解经过。孩子交给他们之前，士郎答应过一直陪着。');
 if(q.rinToChurch)out.push('凛已带着 Archer 去教会赴六点的约——这是她自己提出的。士郎留下陪孩子。教会那边的消息只能事后由她转述，不得写他们在士郎身边说话。');
 if(q.archerSpoke&&!q.carResolved)out.push('Archer 已报告：街对面停着一辆没熄火的黑色轿车，从士郎出校门起就在，不是警察的车，车里的人没下来过。这条线索还没有查明，角色应记得，玩家可以追查。');
 if(s.warehouseThreat?.nailsNoted)out.push('未解的线头（角色应记得）：Saber 在电话里说过，仓库后窗的钉子是从里面钉的、钉帽很新——有人不想让仓库里的东西出去。这与门外撞门的东西、学校器材室从外面拧死的铁丝可能同源。角色可以提起或建议之后查，不得当它没说过。');
 if(q.saberWindowWatch)out.push('已确认：士郎出发前给 Saber 打过电话，让她盯着仓库后窗那排钉子、别让人碰。她答应了，此刻在卫宫宅守后窗——不是守仓库大门。提到她时按此说。');
 if(q.lockWire)out.push('已确认：'+q.lockWire);
 // 已确认的事实钉死证词，后续对话不得改口（比如孩子先说看见人，后说没看见）。
 if(q.testimony)out.push('已确认的证词（不得推翻）：'+q.testimony.join('；'));
 // 设计好的异常：角色应当察觉并允许玩家追查，不能当它不存在。
 if(q.anomaly&&!q.anomalyResolved)out.push('未解的异常（角色应察觉，玩家可追查）：'+q.anomaly);
 // 仓库外的威胁若已追出，是持续的压力，在场人物应当警戒。
 if(s.warehouseThreat?.followed&&!s.warehouseThreat.dealt)out.push(s.warehouseThreat.target==='saber'?'门外的东西循着 Saber 的气味追出去了，不在仓库门口。士郎独自守仓库，正门暂时安全。':
   s.people.saber?.place==='warehouse'&&!s.present.includes('saber')?'那个东西撞开了仓库门，但 Saber 留守在仓库，正把它挡在里面。士郎这边暂时安全，她的消息只能经电话传来。':'撞开仓库门的东西正循着气味追来，尚未被甩脱或拦下。它随时可能现身。');
 // 威胁是物不是人：全文用“它”，不得写成“他”或赋予人的意图。
 if(s.episode&&s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&!s.warehouseThreat?.checkedQuiet)out.push('威胁事实（不得推翻）：仓库门外的东西是物，用“它”，不是人，没有人的意图，不会说话，不会模仿人声。它还在门外。');
 // 孩子问过“它会不会学会喊名字”：这是他的恐惧，不是设定漏洞。角色可以安抚（它不会说话、别出声它就认不出），
 // 但不得反过来断言“它会模仿人声”把孩子的恐惧坐实成事实；孩子这句问话应当被记得、被回应，不无声消失。
 if(s.episode&&!q.student&&(s.log||[]).slice(-16).some(b=>/学会了|模仿|听到你喊/.test(b.text)))out.push('未解的线头（角色应记得）：孩子在电话里问过“要是它听到你喊，学会了呢”。他怕的是门外的东西学会人声骗他开门。在场角色或士郎应当回应这份恐惧（它不会说话、不出声它就认不出、开门前会先报名字），不得当它没问过。');
 // 门口那一团已斩散：散了就是没了。任何文本不得让它复活、不得再写它顶门/压门缝/绕巷子。
 if(s.episode&&s.warehouseThreat?.slain&&!q.doorStalemate)out.push('已确认（不得推翻）：仓库门口那团黑影已被 Saber 开门斩散成灰，门外暂时没有东西。不得再写它顶门、压门缝、绕到巷口或“还在门外”；玩家要出门，正门的路是通的。若局势需要升级，只能是巷口后来赶到的另一团（更大、新的湿痕），并明说与斩散的那团无关。');
 if(s.episode&&s.warehouseThreat?.slain&&q.doorStalemate&&!q.doorBroken)out.push('局势事实（不得推翻）：门口那团已斩散；巷口后来赶到的另一团更大的黑影堵住了正门出去的路。这是新的一团，不是复活。出路只有正门，冲出去由玩家拍板。');
 // 信息边界：玩家还没读到的内容，角色不得引用。纸条没念过就不许提教会和六点。
 if(q.student&&!q.followUp)out.push('信息边界（不得违反）：纸条背面还没有人读过，玩家不知道上面写了什么。任何角色不得提起“教会”“六点”“晚祷”或纸条的内容，只能说“纸条还没人看过，让孩子念”。');
 // 晚祷时限的结果：迟到与赶上要影响神父的态度。
 if(q.vespersNoted)out.push(q.late?'士郎迟到了，晚祷已开始。言峰对此有察觉，态度更冷，可以提起他等过这件事。':'士郎赶在晚祷前抵达。言峰承认这份守时，可以提起。');
 if(q.vespersMissed)out.push('晚祷已过，士郎没有去教会。陌生号码发来空地下室的照片：“他走了。”伤者被转移，纸条线索中断——这是不去的代价，角色应当提起，不能当它没发生。');
 if(q.doorStalemate&&s.place==='warehouse'&&!q.doorBroken)out.push((s.warehouseThreat?.slain?'巷口后来赶到的另一团黑影':'门外的东西')+'堵在正门出去的路上，没有消失。后窗钉死，出路只有正门，'+(q.followUp?'要赶六点':'要出去救孩子')+'就得趁它没合围冲出去。文本不得写“它走了/消失了”，也不得提议翻后窗。');
 if(q.doorBroken)out.push('空间事实（不得推翻）：士郎和 Saber 已经冲出仓库，仓库的正门和门闩不再出现在他们身边。不得再写“按住门闩”“后窗钉死”“守在门口”这类仓库里的话。');
 // 玩家还在仓库、门口已清：出路是通的，导演不得每回合都拦。催促出发时给出门的路，不替他拍板。
 if(s.place==='warehouse'&&s.warehouseThreat?.slain&&!q.doorStalemate&&!q.doorBroken)out.push('空间事实（不得推翻）：仓库正门敞着，门外的路空着，出门没有阻拦。玩家说要走就写他真的跨出门上路；不得再写“门外的东西还在”“得先斩开它”。');
 // 威胁被 Saber 引走：正门已空，玩家随时可以出门，不再被“门外的东西”拦在屋里。
 if(s.place==='warehouse'&&s.warehouseThreat?.followed&&s.warehouseThreat.target==='saber'&&!q.doorStalemate)out.push('空间事实（不得推翻）：门外的东西已被 Saber 引向街口，仓库正门空着，出门没有阻拦。玩家说要走就写他真的跨出门上路；不得再写“它还在门外”“得先解决它”。');
 // 玩家亲眼确认过门外没人（导演已演出门缝外只有铁皮和水桶）：这个观察算数，不得再写威胁还在门外。
 if(s.place==='warehouse'&&s.warehouseThreat?.checkedQuiet&&!q.doorStalemate)out.push('空间事实（不得推翻）：士郎已亲眼从门缝确认过，门外只有檐下松脱的铁皮和一只空水桶，没有东西盯着门。不得再写“门外的东西还在”“门外的动静还在”；铁皮被风吹的闷响不是威胁。玩家要出门，路是通的。');
 // 孩子的“那时候”是作者埋的钩子：孩子已开口提过，在场人物应当记得并可以追问，不能无声消失。
 if(childAlong(s,q)&&q.pastHook)out.push('未解的线头（角色应记得）：孩子亲口说过的只有这一句：“跟那时候一样……先听见脚步声，没有人说话。”再问那时候是什么时候，他摇头不肯说。“那时候”具体是什么、谁带他去过哪，孩子从未说过，任何角色不得替他补出“下面的门”“被人带走”这类他没讲过的细节；可以提起这句话本身、建议等他缓过来再问。');
 return out;
}
function applyPlan(old,input,plan){
 if(!Array.isArray(plan.beats)||plan.beats.length<3||plan.beats.length>9)throw Error('分镜数应为 3 至 9。');
 const s=structuredClone(old);s.people=roster(old);const start=s.log.length;
 const stay=stationaryPeople(old,input);
 beat(s,'shirou',input);
 for(const [i,b] of plan.beats.entries()){
   if(b && typeof b.who==='string'){
     const speaker=b.who.trim();
     b.who=Object.keys(s.people).find(id=>id===speaker.toLowerCase()||personName(s,id)===speaker)||({'narrator':'旁白','旁白':'旁白'}[speaker.toLowerCase()]||speaker);
   }
   if(!b||!['action','dialogue','decision'].includes(b.kind)||(b.kind==='decision')!==(i===plan.beats.length-1)||typeof b.text!=='string'||!b.text.trim()||b.text.length>500)throw Error('剧本缺少有效的行动交接点。');
   for(const [id,change] of Object.entries(b.people||{})){
     if(!Object.hasOwn(s.people,id)||!change||typeof change!=='object')throw Error('角色更新无效。');
     if(change.place!==undefined){
       if(!Object.hasOwn(places,change.place))throw Error('目的地无效。');
       s.people[id].place=change.place;
     }
     for(const field of Object.keys(terms)){
       if(change[field]===undefined)continue;
       if(!terms[field].includes(change[field]))throw Error('角色心理状态无效。');
       s.people[id][field]=change[field];
     }
     if(change.affinityDelta!==undefined){
       if(!Number.isInteger(change.affinityDelta)||Math.abs(change.affinityDelta)>5)throw Error('好感变化超出单拍范围。');
       s.people[id].affinity=Math.max(-100,Math.min(100,s.people[id].affinity+change.affinityDelta));
     }

   }
   for(const [id,place] of Object.entries(stay)){
     if(s.people[id].place!==place)throw new TravelConflict(names[id]+' 被要求留在原地，分镜中却发生了移动。');
   }
   s.place=s.people.shirou.place;s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
   s.face=s.present.includes(s.face)?s.face:(s.present.find(id=>id!=='shirou')||'shirou');
   if(b.who!=='旁白'&&!s.present.includes(b.who))throw Error('发言者不在现场。');
   if(b.event){
     const e=events[s.fired.length],r=e?.requires;
     if(e?.id!==b.event||!r['world.place'][1].includes(s.place)||!r['world.present'][1].every(id=>s.present.includes(id)))throw Error('事件条件不满足。');
     s.fired.push(e.id);s.contract=true;s.chapter=Math.max(s.chapter,r['world.chapter'][1]);s.scene=Math.min(s.fired.length,scenes.length-1);
     if(s.fired.length===events.length)s.ended=true;
   }
   if(b.who!=='旁白')s.face=b.who;
   const before=graphView(s);
   beat(s,b.who,b.text.trim());
   s.log.at(-1).kind=b.kind;
   // 导演分镜也记 route：/render 按提交的状态差写正文，不再照抄导演的手写句。
   s.log.at(-1).route={chosen:'导演:'+b.kind,candidates:[],before};
 }
 const travel=travelOrder(old,input);
 if(travel && travel.ids.some(id=>s.people[id].place!==travel.place))throw new TravelConflict('剧本未落实本次移动，进度已保留。');
 s.diary.push({start,at:s.log.length-1,text:input,place:old.place,result:s.log.at(-1).text,event:s.fired.length>old.fired.length?events[s.fired.length-1].title:null});
 return s;
}
// 导演回合压拍：丢弃没有状态变化的前置垫拍，玩家的动作先发生；保留全部有变化的拍和末拍。
// 至少保留三拍，维持 /render 的帧数下限。
function compressInterlude(planned,start){
 const fresh=planned.log.slice(start+1);
 if(fresh.length<4)return planned;
 const changed=b=>{const d=frameDelta(b.route.before,b.graph,false);return d.set.length||d.add.length||d.affinity.length};
 let keep=fresh.filter((b,i)=>i===fresh.length-1||changed(b));
 if(keep.length===fresh.length)return planned;
 if(keep.length<3)keep=fresh.slice(fresh.length-3);
 const head=planned.log.slice(0,start+1);
 planned.log=head.concat(keep);
 for(const [i,b] of planned.log.entries())b.tick=i;
 const entry=planned.diary.at(-1);
 entry.at=planned.log.length-1;entry.result=planned.log.at(-1).text;
 return planned;
}
class TravelConflict extends Error {}
function stationaryPeople(s,text){
 const people=roster(s),stay={};
 if(/我(?:先|要|就)?留(?:下|在)|我(?:暂时|现在)?不(?:出发|动身|离开)|(?:我只是问|等.{0,10}(?:答复|回答)再动身)|取消(?:行程|出发)/.test(text))stay.shirou=people.shirou.place;
 if(/(?:Saber|剑士)[，, ]*(?:帮我)?(?:留在|留下|看住|守住)|(?:我们|大家|两人)都?留在/i.test(text))stay.saber=people.saber.place;
 return stay;
}
function asksWithoutActing(text){
 // An explicit movement clause may precede a question addressed at the destination.
 const first=text.trim().split(/[，,。；;]/)[0];
 if(/^(我(?:们)?(?:现在|立刻|决定|先)?(?:去|往|前往|走到|回到)|请\s*Saber\s*先?去)/i.test(first)&&!/[？?吗呢]|为何|为什么|要不要|好不好/.test(first)&&/[，,。；;]/.test(text))return false;
 // 句中出现带催促词的明确出发指令（我们现在就去学校），不算纯提问；「为什么要去」仍算提问。
 if(/(?:现在|这就|马上|立刻)(?:就)?(?:去|前往|出发去|动身去|赶去|回)\s*(?:冬木的?|卫宫家的?)?(?:教会|教堂|学校|校门|仓库|街头|商店街|办公室|西楼梯|器材室)/.test(text)&&!/不去|别去|要不要|如果|为什么/.test(text))return false;
 // “我现在就往西楼梯跑”这类第一人称即刻移动，即使句尾带问句，也是行动不是纯提问。
 if(/我(?:现在|这就|马上|立刻)?(?:就)?(?:往|向|去|跑向|赶到)\s*(?:冬木的?|卫宫家的?)?(?:教会|教堂|学校|校门|仓库|街头|商店街|办公室|西楼梯|器材室|操场)/.test(text)&&!/不去|别去|要不要|如果|为什么/.test(text))return false;
 // 「我们赶紧过去找他吧」「先去孩子那层看看」：催促词+同行的“我们”也是出发指令，句尾带问句不算纯提问。
 if(/(?:我们|咱们)(?:俩|两个)?(?:也|就)?(?:赶紧|赶快|快|马上|现在|这就|先)(?:过去|去|赶过去|跑过去|出发|动身|走)/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 // 「Saber，走，带路吧」这类对同伴的催促出发也是行动：句子里没有问句词时不算纯提问。
 if(/(?:走|出发|带路|开路)[，, ]*(?:吧|啊|呀)?[。！!]*$/.test(text)&&!/[？?吗]|为什么|要不要|该不该/.test(text))return false;
 // 「先去孩子那层看看」：先行动词+明确去处是行动，句尾的问号是顺带问同伴，不吞掉移动。
 if(/(?:我们)?先去.{0,10}(?:看看|找|接|救)/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 // 「我在旁边帮你扶着门/我跟着你」：玩家把自己排进同伴的行动里，也是行动不是纯提问。
 if(/我(?:在旁边|跟着你|跟在你|贴着你|我贴着)|你开路|我跟你(?:一起|后面)/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 // 「我把门闩上/贴着门听/蹲下来/握住门把」：第一人称的具体身体动作是行动，句尾顺带问孩子不算纯提问。
 if(/我(?:把|将|用|拿|握|贴|蹲|站|走|靠|扶|摸|听|看|望|收|掏|举|抬|低|压|凑|伸|缩|退|转|侧|屏|闭|睁|点|摇)/.test(text)&&/门|窗|电话|手机|听筒|孩子|地上|墙|袖|书包|纸/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 // 「我下楼跑到操场找老师问钥匙」：第一人称移动到某地去做某事，句尾的问句是到了之后要问的，不算纯提问。
 if(/我(?:现在|这就|马上|立刻|先)?(?:就)?(?:下楼|上楼|下去|上去|跑|走|赶|去|往|到)[^。？?]{0,12}?(?:操场|学校|校门|教会|教堂|仓库|西楼梯|器材室|办公室|街头|商店街|门口)/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 // 「我从西楼梯下去，走侧门到操场」：第一人称从某处下去/走侧门到某地，也是移动，句尾问同伴不算纯提问。
 if(/我(?:从|沿|顺)[^。？?]{0,10}(?:下去|下来|出去|过来|走|跑|赶)[^。？?]{0,12}?(?:操场|学校|校门|教会|教堂|仓库|西楼梯|器材室|办公室|街头|商店街|门口|侧门)/.test(text)&&!/不去|别去|要不要|如果|为什么|该不该/.test(text))return false;
 return /为什么|为何|凭什么|干嘛|怎么|是否|要不要|该不该|能不能|可不可以|难道|[？?]|吗[呀啊呢。！!]*$|(?:问|打听).{0,16}(?:去|前往|到达)|(?:如果|假如|要是)/.test(text);
}
function travelOrder(s,text){
 if(asksWithoutActing(text))return null;
 if(/不去|别去|不要去|如果|假如|要不要|去过/.test(text))return null;
 // “去某地之前/以前/再说”是条件从句不是出发指令：“去教会之前先安置孩子”不得被当成动身去教会。
 if(/(?:教会|教堂|学校|校门|仓库|操场|办公室|西楼梯|器材室|商店街|街头)(?:那边|那侧)?(?:之前|以前|前先|再说|的事(?:先|等))/.test(text)&&!/现在(?:就)?(?:去|动身|出发)|这就去|马上(?:去|动身)/.test(text))return null;
 // 「现在往/就去某地跑」也是移动指令：副词插在动词与地点之间同样成立；「跑过去」的“跑”同样算。
 const destRe=/(?:前往|赶往|抵达|出发去|去一趟|去|前去|赶到|来到|转移到|走到|回到|返回|往|向)(?:现在|立刻|马上|这就|先)?(?:就)?(?:往|向|跑)?\s*(?:冬木的?|卫宫家的?)?(教会|教堂|学校办公室|教师办公室|办公室|学校门口|学校操场|操场|学校|校门|仓库|凛的家|凛家|远坂宅|街头|街上|商店街|河岸|森林|地下空洞|卫宫宅|西楼梯|器材室|教学楼)(?:那边|那侧|方向)?/;
 let match=text.match(destRe);
 // 「孩子那层/孩子那边」指的是孩子被困的器材室：口语目的地同样落到西楼梯。
 if(!match&&/孩子(?:那层|那边|那里|那儿)|去孩子/.test(text)&&typeof schoolThread==='function'&&!schoolThread(s).withShirou&&s.place!=='school_stairwell')match=[null,'西楼梯'];
 // 「我们赶紧过去找他吧」没点名地点：孩子还没接到手时，目的地就是孩子所在处，不反问玩家。
 // 玩家明说“我们俩去教会”时不在此列：那是去教会，不是去找孩子。
 if(!match&&!/去教会|去教堂/.test(text)&&/(?:赶紧|赶快|快|马上|现在|这就|先)?(?:过去|赶过去|跑过去)(?:找|接|救)(?:他|她|孩子|那孩子)|我们(?:也|就)?(?:赶紧|赶快|快|马上|现在|这就|先)(?:过去|去|赶过去|跑过去)/.test(text)&&typeof schoolThread==='function'){
   const q=schoolThread(s);
   if(!q.withShirou&&!q.fetchDone&&q.childWhere!=='yard'&&q.student!=='saber'){
     const dest=q.unverified?'school_yard':(q.stage==='call'?'school_gate':'school_stairwell');
     if(dest!==s.place)match=[null,{school_yard:'操场',school_gate:'学校',school_stairwell:'西楼梯'}[dest]];
   }
 }
 if(!match)return null;
 // “先去A问完再去B”是多站行程：只执行第一站（按“下去/先到/先去”这类先行动词定位），B 留到玩家下一步再走。
 // 目的地允许隔着短语出现：“下去，在操场上找到老师”第一站是操场，不是句尾的教会。
 const firstLeg=text.match(/(?:下去|先去|先到|先回|过去)[，,、]?[^。？?]{0,10}?(教会|教堂|学校办公室|教师办公室|办公室|学校门口|学校操场|操场|学校|校门|仓库|凛的家|凛家|远坂宅|街头|街上|商店街|河岸|森林|地下空洞|卫宫宅|西楼梯|器材室|教学楼)/);
 if(firstLeg&&/再|然后|问完|办完|之后|完了/.test(text))match[1]=firstLeg[1];
 // “我下楼跑到操场/先下楼去操场找老师”：先行动词与目的地隔着“下楼跑到”等短语，同样只执行第一站。
 // 玩家明说“我们俩去教会”时不在此列：那是去教会，不是顺路下楼。
 if(!firstLeg&&/再|然后|问完|办完|之后|完了|马上就/.test(text)&&!/我们(?:俩|两个)?(?:现在|这就|直接)?(?:去|往|到)(?:教会|教堂)/.test(text)){
   const leg2=text.match(/(?:下楼|下去|上楼|上去|先|这就|马上)(?:跑到|走到|去|到|往)[^。？?]{0,8}?(教会|教堂|学校办公室|教师办公室|办公室|学校门口|学校操场|操场|学校|校门|仓库|凛的家|凛家|远坂宅|街头|街上|商店街|河岸|森林|地下空洞|卫宫宅|西楼梯|器材室|教学楼)/);
   if(leg2)match[1]=leg2[1];
 }
 // “我去操场问老师，五分钟就够”：第一人称去某地做某事，句尾的教会是之后的事，第一站是操场。
 // 只在玩家没有明说“我们一起去教会”时生效，避免吞掉真正的集体出发。
 if(!firstLeg&&/我(?:现在|这就|马上|立刻|先)?(?:就)?(?:去|到|往|跑)[^。？?]{0,6}?(操场|学校办公室|教师办公室|办公室|学校门口|学校|校门|仓库|西楼梯|器材室|教学楼)/.test(text)&&!/我们(?:一起|俩|都)?(?:去|往|到)(?:教会|教堂)/.test(text)){
   const leg3=text.match(/我(?:现在|这就|马上|立刻|先)?(?:就)?(?:去|到|往|跑)[^。？?]{0,6}?(操场|学校办公室|教师办公室|办公室|学校门口|学校|校门|仓库|西楼梯|器材室|教学楼)/);
   if(leg3)match[1]=leg3[1];
 }
 // “走之前我想看一眼器材室里面”：先看再走是两件事，先执行“看”，不被句尾的出发吞掉。
 // 玩家说“先去A再去B”时同理：第一站是A，B 留到下一步。
 const lookFirst=/走之前|去之前|出发之前|动身之前|先.{0,6}(?:看一眼|看看|瞧一眼|看一眼里面|看里面)|先看|先瞧/.test(text)&&/看一眼|看看|瞧|看里面|看器材室|看门|看窗/.test(text);
 if(lookFirst)return {lookFirst:true};
 // 西楼梯/器材室是独立地点：玩家说去那里，人就站在器材室门外，接人由 rescue 动作完成。
 const aliases={学校办公室:'school_office',教师办公室:'school_office',办公室:'school_office',凛的家:'rin_house',凛家:'rin_house',远坂宅:'rin_house',教会:'church',教堂:'church',学校门口:'school_gate',学校操场:'school_yard',操场:'school_yard',学校:'school_gate',校门:'school_gate',西楼梯:'school_stairwell',器材室:'school_stairwell',教学楼:'school_stairwell',仓库:'warehouse',街头:'night_town',街上:'night_town',商店街:'shopping_street',河岸:'riverside',森林:'forest',地下空洞:'cavern',卫宫宅:'shirou_house'};
 const stay=stationaryPeople(s,text);
 const delegate=/(?:请|让|派)\s*(?:Saber|剑士).{0,8}(?:去|到|前往)/i.test(text);
 const ids=delegate?['saber']:['shirou'];
 if(!delegate&&stay.shirou)return null;
 // 已经在目的地就不再“抵达”一次：原地走动不是旅行。
 if(!delegate&&aliases[match[1]]===s.place)return null;
 // 玩家分派凛/Archer 去别处（“远坂你带着孩子先往教会”“你先去看看情况”）：他们按分工动身，
 // 不跟士郎走，也不凭空留在原地。分派的目标地点单独解析，士郎的目的地不受影响。
 const rinDispatch=s.present.includes('rin')&&/(?:远坂|凛)[，, ]*(?:你|你们)?(?:先|带着?|带|和 Archer)?[^。？?]{0,14}?(?:去|往|到|赶|出发)[^。？?]{0,8}?(教会|教堂|学校|校门|操场|仓库|办公室|西楼梯|器材室|街头|商店街)/.test(text);
 if(rinDispatch){
   const dm=text.match(/(?:远坂|凛)[，, ]*(?:你|你们)?(?:先|带着?|带|和 Archer)?[^。？?]{0,14}?(?:去|往|到|赶|出发)[^。？?]{0,8}?(教会|教堂|学校|校门|操场|仓库|办公室|西楼梯|器材室|街头|商店街)/);
   const dest=aliases[dm[1]];
   if(dest&&dest!==s.place){
     // travelOrder 是纯函数：这里只标记分派，真正的位移在 chapterSteps 里执行，不改传入状态。
     return {place:aliases[match[1]],ids:[...new Set(ids)],rinTo:dest};
   }
 }
 if(s.present.includes('saber')&&/带.{0,8}(?:saber|剑士)|(?:和|跟|与)\s*(?:saber|剑士)|(?:saber|剑士).{0,4}(?:一起|同行)/i.test(text))ids.push('saber');
 if(!delegate&&s.present.includes('rin')&&/(?:和|跟|与|带上?|叫上)\s*(?:远坂)?凛/.test(text))ids.push('rin');
 // 明确点名随行的 Archer 一并动身：说了“跟远坂一起”，她的从者不会凭空留在原地。
 if(!delegate&&ids.includes('rin')&&s.present.includes('archer'))ids.push('archer');
 return {place:aliases[match[1]],ids:[...new Set(ids)]};
}
function localTurn(s,text){
 const travel=travelOrder(s,text);
 if(!travel&&Object.keys(stationaryPeople(s,text)).length)return advance(s,text,events,{intent:'hold'});
 if(!travel)return advance(s,text,events);
 const people=Object.fromEntries(travel.ids.map(id=>[id,{place:travel.place,status:'行动'}]));
 return applyPlan(s,text,{beats:[
  {kind:'action',who:'旁白',text:travel.ids.map(id=>names[id]).join('和')+'沿路赶往'+places[travel.place]+'。'},
  {kind:'action',who:'旁白',people,text:travel.ids.map(id=>names[id]).join('和')+'在'+places[travel.place]+'停下脚步。'},
  {kind:'decision',who:'旁白',text:'附近传来一声闷响，随后是一串远去的脚步。追上去，还是先查看声响的来处？'}
 ]});
}
