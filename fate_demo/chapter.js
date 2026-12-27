/* 本章把地点、目击知识、会合约定和一次性事件保存在同一份存档。 */
function chapterStart(){
 const s=initial();
 s.episode='church-meeting-v1';
 s.chapterSaveVersion=2;
 s.knowledge={};
 s.promise=null;
 s.people=roster(s);
 if(typeof initWorldClock==='function')initWorldClock(s);
 // 开场门外有东西在顶门：它是持续的压力，离开仓库要有代价，不能无声消失。
 s.warehouseThreat={active:true};
 s.log[0].text='仓库门还在晃，门闩上有东西在外面顶了一下，又松开了。你的手机响了，是学校打来的。一个孩子只说了半句：“楼梯的门从外面……”随后传来三下拍门声。Saber 用肩抵住仓库门，把手机推回你手边：“我守这里。先听清他在哪。门外那个东西没有走，它在等。”你扫了一眼仓库：正门是唯一出路，后墙高处有扇窄气窗，人钻不出去；最里面的后窗钉着三排新钉子。';
 s.log[0].graph=graphView(s);
 return s;
}
const knows=(s,id,fact)=>(s.knowledge[id]||[]).includes(fact);
function learn(s,id,fact){
 if(!knows(s,id,fact))(s.knowledge[id]??=[]).push(fact);
}
function relocate(s,ids,place){
 for(const id of ids)s.people[id].place=place;
 s.place=s.people.shirou.place;
 s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
 s.face=s.present.find(id=>id!=='shirou')||'shirou';
}
function chapterBlock(id,priority,when,run){return {id,priority,when,run}}
// 移动主语：士郎用“你”，同伴用名字；多人用顿号加“和”，不产生“你和远坂凛和”这类残句。
function travelParty(ids){
 const parts=ids.map(x=>x==='shirou'?'你':(names[x]||({archer:'Archer',school_duty_teacher:'值班老师',shopping_photographer:'商店街路人'}[x])||x));
 return parts.length>1?parts.slice(0,-1).join('、')+'和'+parts.at(-1):parts[0]||'';
}
// 玩家已下达开门/守门的行动指令：垫拍写走向决定的过程，不再复读“门还关着”。
function doorDecision(s,c){
  if(s.place!=='church'||!c.hadAnswer)return false;
  const open=/(?:我|我们)?(?:去|来|这就|现在|先)?(?:开门|打开门|推门|拉开门|把门打开|开门吧|开这扇门|把门拉开)/.test(c.text)&&!/躲开|避开|让开|闪开|不急着开|先不开|暂不开|不开门|别开|再决定|决定开不开/.test(c.text);
  return open||/守门|守住|保护|掩护|留他|让他留|留在神父/.test(c.text);
}
const chapterBlocks=[
 // 门口清障：玩家明确让 Saber 开门斩掉门外的东西（或自己拉开门闩）。斩散就是没了：入库 slain，之后任何文本不得让它复活。
 // 同句说要去某地时，清障后紧接着动身，抵达块接着走，玩家的整句决定都算数。
 chapterBlock('门口清障',102,(s,c)=>{
   if(s.place!=='warehouse'||!s.warehouseThreat?.active||s.warehouseThreat?.slain)return false;
   if(!s.present.includes('saber'))return false;
   return /(?:开门|拉开门|拔开门|打开门|门打开|动手|斩|劈|砍|解决掉|清掉|除掉|冲出去)/.test(c.text)&&!/别开|不开|先不|为什么|要不要|该不该|能不能|吗[？?。]*$/.test(c.text);
 },(s,c)=>{
   s.warehouseThreat.active=false;s.warehouseThreat.slain=true;s.warehouseThreat.slainAt=s.worldTime;
   timedEvent(s,'doorCleared','warehouse',[...s.present],'Saber 开门斩散门外的东西，正门路空了');
   const q=typeof schoolThread==='function'?schoolThread(s):null;
   const phone=q&&q.student&&!q.phoneClosed&&!childAlong(s)&&q.childWhere!=='yard'?' 听筒里孩子小声问：“刚才那一声……是你们吗？”':'';
   // 同句说了要去哪：清障紧接着动身，玩家的整句决定都算数，下一拍抵达块接着走。
   const go=c.travel?'她收剑让出正门的路，你贴着她跨出门槛。':'';
   return ['旁白','Saber 拔开门闩，门拉开的一瞬，门缝下那团黑影贴着地面涌进来。她抬臂横斩，把它从中截成两段——两截在门槛上抽搐一下，散成灰，被灌进来的夜风卷走。门槛上只剩一道发黑的湿痕。'+go,'saber','“散了。门外我看过，没有第二个。”她把剑尖垂下，“要出去，趁现在。它一时不会再有——巷子里若再出现别的，那是后来赶到的，不是这一团。”'+phone];
 }),
 // 操场相见：孩子独自在操场、士郎已到且做出见面动作（蹲下/抱起/到面前）：孩子归到身边，电话收束。
 // 优先于一切垫拍与交谈：玩家做过的事世界要记住，不再出现“人在怀里、听筒里还在喘气”。
 chapterBlock('操场相见',101,(s,c)=>{
   if(s.place!=='school_yard'||typeof schoolThread!=='function')return false;
   const q=schoolThread(s);
   return q.student&&q.unverified&&!q.fetchDone&&!q.withShirou&&/蹲下|跑过去|抱住|抱起|面前|哥哥来了|揽|搂/.test(c.text);
 },(s,c)=>{
   const q=schoolThread(s);
   q.unverified=false;q.withShirou=true;q.phoneClosed=true;
   timedEvent(s,'childReached','school_yard',[...s.present],'士郎走到孩子面前，孩子归到身边，电话收束');
   return ['旁白','你在孩子面前蹲下来。他看清是你，攥住你的袖口，肩膀抖了两下才停住。你把还亮着通话的手机按灭，收进口袋——人就在眼前，不用再隔着听筒说话。'];
 }),
 chapterBlock('启程',100,(s,c)=>c.travel&&!c.departed,(s,c)=>{
   c.departed=true;
   // 玩家分派凛/Archer 去别处：他们按分工真的动身，不跟士郎走，也不凭空留在原地。
   if(c.travel.rinTo&&s.present.includes('rin')){
     relocate(s,['rin',...(s.present.includes('archer')?['archer']:[])],c.travel.rinTo);
     if(s.people.rin)s.people.rin.status='行动';
     if(s.people.archer)s.people.archer.status='行动';
     schoolBeat(s,'旁白','凛应了一声，带着 Archer 往'+places[c.travel.rinTo]+'去了。你们在路口分开，各走各的路。');
   }
   // 玩家说先送孩子去别处：第一站照办，不直接跳到教会。
   const home=/我家|卫宫宅|先送.*回家|送他.*安全/.test(c.text)&&c.travel.place==='church';
   if(home){c.travel.place='shirou_house';c.viaHome=true;}
   const escort=typeof schoolThread==='function'&&childAlong(s)?' 孩子攥着你的袖口，跟在你身侧。':'';
 // 孩子在电话那头等着时动身：他问一句“你要去哪儿”，玩家的安抚有回响。
 const q0=typeof schoolThread==='function'?schoolThread(s):null;
 const phoneCall=q0&&q0.student&&!q0.phoneClosed&&!childAlong(s)&&q0.childWhere!=='yard'?' 听筒里孩子小声问：“哥哥，你要去哪儿？”':'';
   // Saber 反对过独自出门：玩家还是走了，她的立场要有回响，不是摆设。门口已清时不再写“它进不来”。
   if(c.travel.place!=='warehouse'&&s.place==='warehouse'&&s.people.saber?.place==='warehouse'&&!c.travel.ids.includes('saber')&&s.log.some(b=>b.who==='saber'&&/不能过去|我守着门/.test(b.text)))
     return ['saber',s.warehouseThreat?.slain?'“……你决定了。”她没有拦，跨过门槛上的湿痕送你到门口。“去吧。门口这团散了，巷子我再盯一阵。你那边一有不对，立刻打给我。”':'“……你决定了。”她没有拦，只把门闩又压紧一分。“去吧。这扇门我看着，它进不来。你那边一有不对，立刻打给我。”'];
   // 玩家在动身同句里给留守的 Saber 打电话下指令：电话真的打出去，她有回应，指令入库。
   if(/(?:打电话|打个电话|拨|通话|给.{0,6}电话)/.test(c.text)&&s.people.saber?.place==='warehouse'&&!c.travel.ids.includes('saber')){
     const q1=typeof schoolThread==='function'?schoolThread(s):null;
     if(q1&&/后窗|窗|钉/.test(c.text)){
       q1.saberWindowWatch=true;
     return ['saber','出发前你拨通了 Saber。她在那头听完，答了一句：“后窗我看着，谁碰钉子我都知道。它被我钉在墙根，起不来。你去，这边有我。”通话没有挂断，手机里传来她那边院墙下的风声——'+travelParty(c.travel.ids)+'动身前往'+places[c.travel.place]+'。'+escort];
     }
   }
   // 赶路写出一小段过程：玩家上一句还在电话里，不能下一句已瞬移到门外。电话里的呼吸声只在孩子还在听筒那头时写。
   const onPhone=q0&&q0.student&&!q0.phoneClosed&&!childAlong(s)&&q0.childWhere!=='yard';
   // 校内移动走的是楼道和操场，不上街；傍晚五点半天还亮着，不写“夜里”。
   const inSchool=typeof schoolPlaces!=='undefined'&&schoolPlaces.has(s.place)&&schoolPlaces.has(c.travel.place);
   const dusk=s.worldTime<18*60+30;
   // 只有士郎一人动身时用“你”，不写“你们”：同行者以 travel.ids 为准。
   const solo=c.travel.ids.filter(id=>id!=='shirou').length===0&&!escort;
   const road=inSchool?(c.travel.place==='school_yard'?(solo?' 你从西楼梯一级级下来，推开侧门。操场的灯亮着一半，天还没黑透。':' 你们从西楼梯一级级下来，推开侧门。操场的灯亮着一半，天还没黑透。'):(solo?' 楼道里只有你的脚步声。':' 楼道里只有你们的脚步声。')):
     escort?(dusk?' 天还没黑透，你们抄近路小跑着过去。':' 街道在夜里空得很，你们抄了近路，跑了两三分钟。'):
     onPhone?(dusk?' 你把手机贴回耳边，孩子的呼吸声一路跟着你。天还没黑透，你抄近路小跑着过去。':' 你把手机贴回耳边，孩子的呼吸声一路跟着你。街道在夜里空得很，你抄近路小跑着过去。'):
     solo?(dusk?' 天还没黑透，你抄近路小跑着过去。':' 夜里的街道空得很，你抄近路小跑着过去。'):
     (dusk?' 天还没黑透，你们抄近路小跑着过去。':' 夜里的街道空得很，你们抄近路小跑着过去。');
   // 老师带路去操场：他说过“跟我走”，就真的同行，到了操场他在场，不凭空消失。
   const teacherLeads=c.travel.place==='school_yard'&&s.people.school_duty_teacher?.place===s.place&&/跟(?:您|你|老师)(?:去|走|下)|跟老师/.test(c.text);
   if(teacherLeads){c.travel.ids.push('school_duty_teacher');}
   return ['旁白',travelParty(c.travel.ids)+'动身前往'+places[c.travel.place]+'。'+escort+phoneCall+road+(s.place==='warehouse'&&s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&s.people.saber?.place==='warehouse'?(s.warehouseThreat.breachSeen=true,' 你跨出门槛的那一刻，身后传来一声闷响——那个东西撞上了门板，Saber 的肩抵住了它。'):'')];
 }),
 chapterBlock('抵达',99,(s,c)=>c.departed&&!c.arrived,(s,c)=>{
   c.arrived=true;
   // 离开仓库时门外的东西还在：留下可见的后果，玩家知道它没有消失。判定要在移动之前。
   // 已被斩散（slain）的威胁不复活：门口那一团没了就是没了。
   const leaving=s.place==='warehouse'&&s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&c.travel.place!=='warehouse';
   if(leaving){
     s.warehouseThreat.active=false;s.warehouseThreat.followed=true;
     relocate(s,c.travel.ids,c.travel.place);
     // 电话还通着就交代它的去向：孩子线不能无声消失。
     const q=typeof schoolThread==='function'?schoolThread(s):null;
     const phone=q&&q.student&&!q.phoneClosed&&!childAlong(s)&&q.childWhere!=='yard'?' 你把手机贴着耳朵，孩子的呼吸声还在听筒里。':'';
 // 亲自走到操场、孩子独自困着：见面这一刻孩子归到士郎身边，电话收束，不再隔空喊话。
 if(c.travel.place==='school_yard'&&q?.unverified&&!q.fetchDone){
   q.unverified=false;q.withShirou=true;q.phoneClosed=true;
   timedEvent(s,'childReached','school_yard',[...s.present],'士郎在操场灯杆下找到孩子，孩子归到身边');
   return ['旁白','你穿过半个操场，在灯杆底下蹲下来。孩子看清是你，扑过来攥住你的袖口，哭出了声：“哥哥……我以为你不来了。”你把手机挂断，把他拢到身侧。'+(s.people.saber?.place==='school_yard'?'Saber 站在两步外，收剑入鞘，朝你点了点头。':'')];
 }
 // 玩家亲口说人到面前了、蹲下看他：这也是见面，引擎认账，孩子归到身边，不再留在电话里。
 // 此处不依赖本回合的移动块：无论怎么到操场，见面语义都收口。见下方独立块「操场相见」。
     const rinHere=c.travel.place==='school_gate'&&s.people.rin?.place==='school_gate'?' 校门边站着凛，Archer 在她身后半步。凛扬了扬手机：“学校的魔力不对劲，我检测到异常就过来了，正要去仓库找你——你倒先来了。”':'';
     // 门口僵局里玩家同意冲出去：写真的拉开门闩、从它身边冲过的那一下，不再停在门口数数。
     if(q?.doorStalemate&&!q.doorBroken&&s.present.includes('saber')&&/冲|开路|走/.test(c.text)){
       q.doorBroken=true;
       return ['旁白','Saber 抬手拉开门闩。它就在正门对面。她的剑背横扫把它逼向墙根，你贴着她的背侧冲了过去——身后传来它撞上院墙的闷响，接着是拖拽般的刮擦：它爬起来了，循着你们的气味追出巷口。你们一路赶到'+places[c.travel.place]+'。'+rinHere+phone];
     }
     const saberLine=s.people.saber?.place==='warehouse'?(typeof schoolThread==='function'&&schoolThread(s).saberWindowWatch?' Saber 留在卫宫宅，盯着后窗那排钉子，没有跟来。':' Saber 留在仓库守着门，没有跟来。'):'';
     // 撞门那一下在出门时已当面演过：抵达不再追述“你出门时传来过”，她的消息经电话传来。
     const chase=s.warehouseThreat.dealt?'':s.people.saber?.place==='warehouse'?'Saber 正把它挡在仓库里，你这边暂时安全，她的消息会经电话传来。':'它正沿着你们的气味追出来。';
     return ['旁白',travelParty(c.travel.ids)+'抵达'+places[c.travel.place]+'。'+chase+saberLine+rinHere+phone];
   }
   relocate(s,c.travel.ids,c.travel.place);
   // 电话未断时每次抵达都交代孩子还在听筒里，玩家不用猜他去哪了。
   const q=typeof schoolThread==='function'?schoolThread(s):null;
   // 带着电话里的孩子到了教会：他先报平安，老师接手挂断。收束发生在抵达这一拍，不在回合末尾凭空响铃。
   if(c.travel.place==='church'&&q&&q.student&&!q.phoneClosed&&!q.unverified&&q.student!=='saber'&&!q.withShirou){
     q.phoneClosed=true;
     timedEvent(s,'phoneClosed','church',[...c.travel.ids],'孩子在教会门前被托付给值班老师，电话挂断');
     return ['旁白',travelParty(c.travel.ids)+'抵达冬木教会。教堂的彩窗透着烛光，门廊下站着一个人影。孩子在那头小声问：“到了吗？”老师的声音接了过来：“人交给我，你去忙。”电话挂断了。'];
   }
   // 电话未断时每次抵达都交代孩子还在听筒里，玩家不用猜他去哪了。
   // 到操场且孩子就在灯杆下：见面在眼前发生，不再写“听筒里他跟着赶路”的双重存在。
   const yardMeet=c.travel.place==='school_yard'&&q&&q.unverified&&!q.fetchDone;
   if(yardMeet){
     q.unverified=false;q.withShirou=true;q.phoneClosed=true;
     timedEvent(s,'childReached','school_yard',[...s.present],'士郎抵达操场，孩子归到身边，电话收束');
   }
   // 孩子被锁在器材室时不会“跟着赶路”：听筒里只有他的呼吸和声音，人还在门后。
   const phone=!yardMeet&&q&&q.student&&!q.phoneClosed&&!childAlong(s)&&q.childWhere!=='yard'?(q.withShirou?' 孩子攥着你的袖口，跟在你身侧。':' 听筒里孩子的呼吸声还在，他人在器材室门后，声音一路跟着你。'):'';
   // 玩家指定了路线就写进过渡：出门、路上、抵达第一眼，不是一句“抵达”跳过。
   const route=/河边|过桥|大路/.test(c.text)?'你们从正门出去，沿大路走到河边，过桥时水声盖过了脚步。':'';
   const first=c.travel.place==='church'?' 教堂的彩窗透着烛光，门廊下站着一个人影。':
   c.travel.place==='school_stairwell'?' 教学楼里空无一人，只有西楼梯最里侧那扇门后传来极轻的响动。门上钉着“器材室”的牌子。'+(s.people.rin?.place==='school_stairwell'?'凛和 Archer 跟着上来了——学校的魔力异常就是他们一路查到这里的。':''):
   c.travel.place==='school_yard'?' 操场的灯还亮着一半。'+(yardMeet?'灯杆底下缩着一个小小的身影——是那个孩子。看清是你，他扑过来攥住你的袖口。你把手机挂断，把他拢到身侧。':q&&q.childWhere==='yard'?'孩子坐在升旗台边，值班老师蹲在他旁边说着什么。看见你，孩子站了起来。':c.travel.ids.includes('school_duty_teacher')?'值班老师走在前面，手电只照脚下。到了操场他停住，回头看你身边的孩子：“先让我看看他有没有事。”':
     // 孩子已交给老师、玩家来问门的事：老师就在操场，问话有回应，不写“没有人回答”。
     q&&q.handedToTeacher?'升旗台边，值班老师正陪着那个孩子。看见你下来，他直起身：“门的事？三楼器材室那扇——钥匙在我这串上，今晚我没开过它。我巡楼是七点开始的，到那儿时门已经拧死了。拧的人不是我，我会报给校方。”孩子拉了拉老师的衣角，老师低头拍了拍他的背。':''):
   c.travel.place==='school_gate'&&s.people.rin?.place==='school_gate'?' 校门边站着凛，Archer 在她身后半步。凛扬了扬手机：“学校的魔力不对劲，我检测到异常就过来了，正要去仓库找你——你倒先来了。”':
   c.viaHome?' 你把孩子安置在客厅，给他倒了杯水。他攥着你的袖口不肯松。纸条上的教会还在等你。':'';
   return ['旁白',route+travelParty(c.travel.ids)+'抵达'+places[c.travel.place]+'。'+first+phone];
 }),
 // 让 Archer 留下陪孩子是委派：他照办或当面提出异议，孩子的位置随之收口，玩家腾出手去教会。
 chapterBlock('留守委派',96,(s,c)=>{
   if(typeof schoolThread!=='function')return false;
   const q=schoolThread(s);
   return q.student&&q.withShirou&&s.present.includes('archer')&&
     /(?:让|请|能.{0,4}让|拜托).{0,8}Archer.{0,12}(?:留下|陪着?|照看|看着|守)/i.test(c.text)&&!/为什么|要不要|该不该/.test(c.text);
 },(s,c)=>{
   const q=schoolThread(s);
   q.archerGuard=true;q.withShirou=false;q.phoneClosed=true;
   const nm=q.childName||'小雨';
   timedEvent(s,'archerGuard',s.place,[...s.present],'Archer 受士郎委派留下照看孩子');
   return ['archer','“可以。”Archer 蹲到'+nm+'面前，声音放平，“我守在这里，你哥哥去去就回。”'+nm+'看了看你，见你点头，慢慢松开攥着你袖口的手，挪到 Archer 身侧。Archer 抬眼看你：“亮堂的地方等你们。去吧，这边有我。”'];
 }),
 chapterBlock('缔结契约',95,(s,c)=>!s.contract&&s.present.includes('saber')&&c.intent==='bond',(s)=>{
   s.contract=true;s.fired.push('fixed:summon');s.people.saber.affinity+=2;
   return ['saber','那么，从今夜起，我的剑便守在你身前。'];
 }),
 chapterBlock('约定会合',94,(s,c)=>c.meet&&s.present.includes('saber')&&!s.promise,(s)=>{
   s.promise={from:'saber',to:'shirou',place:'church',status:'open'};
   return ['saber','约定好了。如果走散，就在教会门前会合。'];
 }),
 chapterBlock('听见钟声',88,s=>!s.fired.includes('chapel-bell')&&['shirou','saber'].some(id=>s.people[id].place==='church'),(s)=>{
   const witnesses=['shirou','saber'].filter(id=>s.people[id].place==='church');
   for(const id of witnesses)learn(s,id,'bell');
   s.fired.push('chapel-bell');
   return ['旁白',s.place==='church'?'钟楼连响两声。神父听到第二声，立刻合上了地下室的门。':'教会方向的灯影隔着屋顶一闪。你看不见门廊下发生了什么。'];
 }),
 chapterBlock('仓库后窗',81,(s,c)=>c.intent==='probe'&&s.place==='warehouse'&&/后窗|窗/.test(c.text)&&!knows(s,'shirou','window'),s=>{
   // 问后窗就给后窗的答案：有，但被钉死，出路只剩正门。
   for(const id of s.present)learn(s,id,'window');
   s.clues++;return ['旁白','仓库最里面有一扇后窗，窗框上钉着三排新钉子——有人不想让里面的人从这儿出去。窗外是院墙，翻过去就是街上。'];
 }),
 chapterBlock('仓库枪痕',80,(s,c)=>c.intent==='probe'&&s.place==='warehouse'&&!knows(s,'shirou','scar'),s=>{
   for(const id of s.present)learn(s,id,'scar');
   s.clues++;return ['旁白','门闩背面有一道新划痕。有人在门外试过锁，又把铁屑擦掉了。'];
 }),
 chapterBlock('履行约定',79,(s,c)=>s.promise?.status==='open'&&s.place==='church'&&s.people.saber.place!=='church'&&/会合|等她|赴约/.test(c.text)&&!c.stay.saber,s=>{
   relocate(s,['saber'],'church');s.promise.status='kept';
   return ['saber','我说过会来。路上没有被人跟踪。'];
 }),
 chapterBlock('会合确认',78,s=>s.promise?.status==='open'&&s.place==='church'&&s.present.includes('saber'),s=>{
   s.promise.status='kept';return ['saber','人到齐了。进门以前，我们先交换见闻。'];
 }),
 chapterBlock('剑士转述',74,s=>s.present.includes('saber')&&knows(s,'saber','bell')&&!knows(s,'shirou','bell'),s=>{
   learn(s,'shirou','bell');return ['saber','第二声钟响的时候，神父关了地下室的门。他在防着谁？'];
 }),
 chapterBlock('士郎转述',73,(s,c)=>c.share&&s.present.includes('saber')&&knows(s,'shirou','bell')&&!knows(s,'saber','bell'),s=>{
   learn(s,'saber','bell');return ['shirou','钟响了两次。他听到第二声才去关门。'];
 }),
 chapterBlock('纸条对质',75,(s,c)=>!s.fired.includes('chapel-answer')&&s.place==='church'&&typeof schoolThread==='function'&&schoolThread(s).followUp&&c.ask&&/纸条|伤者|带走|地下室|门后/.test(c.text),(s,c)=>{
   // 拿着纸条来问的人，言峰认下伤者，但只答玩家问的那一部分——其余的留着，玩家追问才说。
   // 一口气讲完所有答案会毁掉追问的过程：他是有立场的人，不是说明书。
   s.fired.push('chapel-answer');s.clues++;
   // 玩家同句问孩子能不能托付给教会：正面回答，不吞问题。孩子不在身边时不写“你身后那孩子”。
   const q3=typeof schoolThread==='function'?schoolThread(s):null;
   const childHere=q3&&childAlong(s,q3);
   const childCare=childHere&&/孩子|小孩|学生/.test(c.text)&&/照看|照顾|收留|安置|托付|交给|待一会|躲/.test(c.text)?
     '你身后那孩子，可以留在长椅这边，教会的门内没有追杀。但他的家人在找他——天亮之前，得让他回到大人手里，这里不是收孩子的地方。':'';
   // 玩家若给 Saber 打过电话安排守后窗：这里认账，抵达提示不再说她在守大门。
   if(/(?:打电话|打个电话|拨|通话|电话).{0,18}(?:Saber|剑士)/i.test(c.text)&&/后窗|窗|钉/.test(c.text)){
     const q2=typeof schoolThread==='function'?schoolThread(s):null;if(q2)q2.saberWindowWatch=true;
   }
   const askBell=/钟|关门|为什么.{0,6}关/.test(c.text);
   const askNote=/纸条|送信|塞|谁写的|来历/.test(c.text);
   const askWho=/他是谁|是谁|什么人|伤者/.test(c.text);
   let line;
   if(askBell){
     // 问钟声：先答钟声的含义，伤者只点一句“门后有人”，来历和条件留给追问。
     line='第一声钟是迎客，第二声是警告——街上有人在找他，我听到第二声才合上门。他就在门后，活着。我收留他，也看着他：监督者的职责是别让这场战争烧到街上。你想知道他是谁、为什么被追，问，我看心情答。';
   }else if(askNote){
     // 问纸条：认下递信，但锁门的人、伤者的身份不一次倒完。
     const childNow=q3&&q3.student==='shirou'?'那孩子你已经亲手救出来了——锁门的人把他关在那里，这笔账我记下了。':'锁门的另有其人，不是我的人——孩子被关在那里，这笔账我记下了，等伤者安置好，我会去学校讨一个说法。';
     line='那张纸条是我托人递出去的。送信的人到了学校，发现器材室的门已从外面拧死，里面关着个孩子。他没有开门，把纸从门缝塞了进去，赌一个拿到纸的人会去教会。'+childNow+'至于门后那位是谁——你问这个做什么？';
   }else{
     // 问门后的人：认下伤者活着，但身份和追兵留一手，逼玩家表态。
     line='门后躲着一个刚刚失去从者的人，活着。街上还有人在找他。我收留他，也看着他。你要开这扇门，就得想好，开门之后你护不护得住他——护不住，就让他留在我的门后。他是谁、追他的是谁，你拿什么来换？';
   }
   // “问得太多”只在玩家真的同句问了两个以上的问题时才说：没问就不说，不凭空指责。
   const asked=[askBell,askNote,askWho].filter(Boolean).length;
   if(asked>=2)line+='你一次问得太多。剩下的，看你接下来怎么做。';
   return ['kotomine',line+childCare];
 }),
 // 追问：言峰已经开过口，玩家继续问纸条/钟声/身份/追兵，他把留着的那部分说出来。只演一次。
 // 钟声的含义上一段已答过就不再复读；孩子获救的事言峰不在场，他只能从纸条和玩家的话里得知，不凭空全知。
 chapterBlock('追问言峰',74,(s,c)=>s.fired.includes('chapel-answer')&&!s.fired.includes('chapel-full')&&!s.fired.includes('basement-met')&&s.place==='church'&&c.ask&&/他是谁|是谁|什么人|追|纸条|送信|钟|为什么|代价|条件|换/.test(c.text),(s,c)=>{
   s.fired.push('chapel-full');
   const q3=typeof schoolThread==='function'?schoolThread(s):null;
   // 言峰知道孩子获救，只能是从玩家嘴里或纸条链条推出来的：写明来源，不凭空全知。
   const childNow=q3&&q3.student==='shirou'?'你带来的那张纸，原本是要借那孩子的手递出去的——听你的意思，你已经把他救出来了。锁门的人我会去讨说法。':'孩子被关在器材室那笔账，我记下了，会去学校讨一个说法。';
   return ['kotomine','他叫什么的，不重要——重要的是他手腕上只剩一道令咒残痕，从者死了，追他的人还在街上。'+childNow+'我只要一样：你若带他走，留下他的名字和你们去的地方，我得知道火会往哪边烧。开不开门，你定。'];
 }),
 chapterBlock('教会对质',72,(s,c)=>!s.fired.includes('chapel-answer')&&s.contract&&s.place==='church'&&s.present.includes('saber')&&knows(s,'shirou','bell')&&c.ask,s=>{
   s.fired.push('chapel-answer');return ['kotomine','第一声是迎客，第二声是警告。门后躲着一个刚刚失去从者的人。你还要我开门吗？'];
 }),
 chapterBlock('守住门口',98,(s,c)=>c.count>=2&&c.hadAnswer&&/守门|守住|守门|保护|掩护|留他|让他留|留在神父/.test(c.text)&&s.place==='church'&&!asksWithoutActing(c.text),(s,c)=>{
   const q=typeof schoolThread==='function'?schoolThread(s):null;
   const childHere=q&&q.withShirou;
   // 守门是过程不是终点：先守一回合，追兵逼近、门后的人开口，玩家再决定带他走还是留他。
   if(!s.fired.includes('basement-met')&&!s.fired.includes('guard-held')){
     s.fired.push('guard-held');
     return ['旁白','你挡在地下室门前。言峰看了你一眼，没有拦。街上的脚步声近了，在教堂外墙停住。门后传来极轻的一声：“……外面几个人？”'+(childHere?'孩子攥着你的袖口，跟着你贴在门边，大气不敢出。':'')];
   }
   // 见过少年后选择让他留下：结局是把他留在神父的庇护下，不是守一扇空门。
   if(s.fired.includes('basement-met')){
     const saberCost=s.people.saber?.place==='warehouse'?'Saber 独自守了一夜仓库，那东西天亮前又撞过一次门，被她钉了回去——你不在，她只能一个人扛。':'';
     s.ended=true;s.fired.push('ending:guard');return ['尾声','士郎把护符推回少年手心，替他掩上地下室的门。言峰站在门边，点了头：“追兵进不了这扇门，我担保今夜。”这一夜，少年留在神父的庇护下，士郎守到追兵的脚步声散尽才离开。'+(childHere?'孩子一直攥着士郎的袖口，出门时回头看了一眼那扇门。':'')+saberCost+'留给明天的账：拧死器材室门的人、塞纸条的人还没有露面；仓库后窗从里面钉上的钉子、你父亲的旧账；学校楼板下还在涨的魔力；小雨说的“那时候”。'];
   }
   s.ended=true;s.fired.push('ending:guard');return ['尾声','士郎挡住入口。脚步声在墙外停了很久，终于散去。门后的人隔着门板说了声谢谢。这一夜以等待告终。'+(childHere?'孩子攥着士郎的袖口，直到脚步声散尽才松开。':'')];
 }),
 chapterBlock('门后应答',97,(s,c)=>c.hadAnswer&&s.place==='church'&&/门后的人|门后那位|你是谁|谁在追你/.test(c.text)&&/问|说|回答/.test(c.text),s=>{
   // 问门后的人，就由门后的人开口：他答一半，留一半，玩家据此决定开不开。
   if(!s.fired.includes('basement-voice')){
     s.fired.push('basement-voice');s.clues++;
     return ['旁白','门后静了两息，一个沙哑的声音贴着门板传来：“名字……现在不能说。追我的人认得名字。我只说一句：我的从者死了，我需要有人带我离开这条街。你开不开门，自己定。”'];
   }
   return ['旁白','门后的人没有再答。他的呼吸贴着门板，等你动手。'];
 }),
 // 开门必须是明确的动作指令：「躲开门缝」「门板」里的“开门”不算。
 chapterBlock('打开门',98,(s,c)=>c.count>=2&&c.hadAnswer&&/(?:我|我们)?(?:去|来|这就|现在|先)?(?:开门|打开门|推门|拉开门|把门打开|开门吧|开这扇门|把门拉开)/.test(c.text)&&!/躲开|避开|让开|闪开/.test(c.text)&&s.place==='church'&&!/不急着开|先不急着开|先不开|暂不开|不开门|别开|再决定|决定开不开/.test(c.text),(s,c)=>{
   const q=typeof schoolThread==='function'?schoolThread(s):null;
   const childHere=q&&q.withShirou;
   const metBefore=s.fired.includes('basement-met');
   // 第一次开门不是结局：玩家亲手拉开门，见到人、听他说话、接过护符，接下来带他走还是留下由玩家再拍板。
   if(!metBefore){
     s.fired.push('basement-met');s.clues++;
     // Archer 站位是他自己的判断，不是玩家没下过的指令：不写“按你说的”。
     const stance=s.present.includes('archer')?'Archer 站到你侧后方，面向门口。':'';
     const knock=s.doorTicks>=3?'正门外的叩门声又响了一遍，这次更重。':'';
     return ['旁白','你自己拉开门闩。'+stance+'门轴转动，地下室的灯照出一张苍白的脸——是个少年，手腕上只剩一道淡红的令咒残痕。他看见你空着的手，迟疑了一息，把一枚折断的令咒护符放进你手心：“我的从者死了……这是它留给我的最后一样东西。追我的人还在街上。”'+(childHere?'孩子从你身后探出头，小声说：“纸条上说的……就是他。”':'')+knock+'言峰在门边看着，没有拦。'];
   }
   s.ended=true;s.fired.push('ending:open');
   // 尾声收束本章的账：追兵的下场、孩子在哪、哪些线留给明天——玩家不用自己拼。
   const q2=typeof schoolThread==='function'?schoolThread(s):null;
   const childAccount=q2&&q2.handedToTeacher?(q2.childName||'小雨')+'在操场由森老师陪着，等家里人来。':q2&&q2.childWhere==='yard'?'孩子在操场，'+(q2.student==='saber'?'Saber':'老师')+'看着。':'';
   const saberCost=s.people.saber?.place==='warehouse'?'Saber 独自守了一夜仓库。她后来说，那东西天亮前又撞过一次门，被她钉了回去——你不在，她只能一个人扛。':'';
   const openThreads=['拧死器材室门的人、往门缝里塞纸条的人，还没有露面','仓库后窗从里面钉上的新钉子，和你父亲有关的那笔旧账','学校里还在涨的魔力，源头在教学楼楼板下面',(q2&&q2.childName||'小雨')+'说的“那时候”——他以前听过的、只有脚步声的逼近'];
   return ['尾声','你伸手扶住少年的手臂，他借力站了起来：“带我离开这条街。”'+(s.present.includes('archer')?'Archer 先出门探路，回身比了个手势：正门外的人退了，退进街对面的暗处——不是走了，是在等。':'正门外的人退了，退进街对面的暗处——不是走了，是在等。')+'你们从侧门出去，绕开正街。'+(childHere?'孩子攥着你的袖口，看看少年，又看看你，没有躲。':'')+childAccount+saberCost+'这一夜，你救出了一个孩子，又把一个失去从者的人带出了那扇门。'+openThreads.join('；')+'——这些留给明天。'];
 }),
 // 带他走：见过少年后明确说带走/离开，与再开门等价，都是把他带出那扇门的决定。
 chapterBlock('带他离开',97,(s,c)=>c.count>=2&&s.fired.includes('basement-met')&&s.place==='church'&&!s.ended&&
   /带(?:他|你)?(?:走|离开|出去)|扶他(?:起来|出去)|我们(?:走|离开|出去)|离开这里|跟我走/.test(c.text)&&!/不带|别走|先不|留下|留在/.test(c.text),(s,c)=>{
   s.ended=true;s.fired.push('ending:open');
   const q2=typeof schoolThread==='function'?schoolThread(s):null;
   const childHere=q2&&q2.withShirou;
   const childAccount=q2&&q2.handedToTeacher?(q2.childName||'小雨')+'在操场由森老师陪着，等家里人来。':q2&&q2.childWhere==='yard'?'孩子在操场，'+(q2.student==='saber'?'Saber':'老师')+'看着。':'';
   const saberCost=s.people.saber?.place==='warehouse'?'Saber 独自守了一夜仓库。她后来说，那东西天亮前又撞过一次门，被她钉了回去——你不在，她只能一个人扛。':'';
   const openThreads=['拧死器材室门的人、往门缝里塞纸条的人，还没有露面','仓库后窗从里面钉上的新钉子，和你父亲有关的那笔旧账','学校里还在涨的魔力，源头在教学楼楼板下面',(q2&&q2.childName||'小雨')+'说的“那时候”——他以前听过的、只有脚步声的逼近'];
   return ['尾声','你伸手扶住少年的手臂，他借力站了起来：“带我离开这条街。”'+(s.present.includes('archer')?'Archer 先出门探路，回身比了个手势：正门外的人退了，退进街对面的暗处——不是走了，是在等。':'正门外的人退了，退进街对面的暗处——不是走了，是在等。')+'你们从侧门出去，绕开正街。'+(childHere?'孩子攥着你的袖口，看看少年，又看看你，没有躲。':'')+childAccount+saberCost+'这一夜，你救出了一个孩子，又把一个失去从者的人带出了那扇门。'+openThreads.join('；')+'——这些留给明天。'];
 }),
 chapterBlock('契约代价',61,(s,c)=>c.ask&&!s.contract&&s.present.includes('saber')&&/契约.{0,12}(?:什么|代价|付出|承担|意味着|条件)|签了以后/.test(c.text),()=>['saber','契约以令咒为印：你可以用三划令咒命我行事，我的剑与魔力也随之系于你。代价是你被卷进这场战争——别的御主会把你当作敌人。我不会瞒你：签了，就回不到今晚之前的日子。']),
 chapterBlock('询问名字',60,(s,c)=>c.ask&&!s.contract&&s.present.includes('saber')&&/名字|叫什么|来历|名号/.test(c.text)&&!/门后|地下室/.test(c.text),(s,c)=>{
   // 玩家说「以后再说」就不再追问契约，把话头交回当下。
   if(/以后再说|之后再|先别|别耽误|先救人|等这事|回头再/.test(c.text))return ['saber','好。那就先办眼前的事，我的剑随时听你调遣。'];
   // 已并肩守过门就不再自我介绍：名字早说过，直接谈契约。
   if(s.log.some(b=>b.who==='saber'&&b.text.includes('叫我 Saber')))return ['saber','名字我说过了。现在的问题是契约——你愿意让我以从者的身份护你吗？'];
   return ['saber','你可以叫我 Saber。你愿意接受这份契约吗？'];
 }),
 chapterBlock('询问神父',56,(s,c)=>c.ask&&s.place==='church'&&!s.fired.includes('chapel-answer'),()=>['kotomine','听见钟声的人可以留下。你的同伴在哪里？']),
 chapterBlock('拒绝缔约',57,(s,c)=>c.intent==='hold'&&!s.contract&&s.present.includes('saber'),()=>['saber','我听清楚了。在你自己决定以前，我会守在这里。']),
 chapterBlock('等待回应',42,(s,c)=>!c.travel&&c.intent==='hold',()=>['旁白','没有人动身。你有时间重新考虑。']),
 chapterBlock('查看令咒',53,(s,c)=>c.intent==='probe'&&s.contract&&!knows(s,'shirou','seal'),s=>{
   learn(s,'shirou','seal');return ['旁白','你握紧右手。令咒仍在发热，契约的另一端没有断。'];
 }),
 chapterBlock('接收枪痕报告',52,(s,c)=>c.share&&s.present.includes('saber')&&knows(s,'shirou','scar')&&!knows(s,'saber','scar'),s=>{
   learn(s,'saber','scar');return ['saber','我记下了。下次见到那名枪兵，我会留意他的枪尖。'];
 }),
 // 垫拍按地点与已发生次数变化，不再整局复读同一句。
 chapterBlock('夜间动静',20,(s,c)=>c.count<2,(s,c)=>{
   const n=(s.log.filter(b=>b.route?.chosen==='夜间动静').length);
   if(doorDecision(s,c)){
     const steps=['你向地下室的门走近一步，烛火在身后矮了一截。','言峰的目光跟着你落在门闩上，没有出声。','门缝下那线微光晃了一下——门后的人也听见了你的脚步。'];
     return ['旁白',steps[n%steps.length]];
   }
   // 见过少年后决定已下：垫拍写动身前的准备，不再写“门还关着”。
   if(s.place==='church'&&s.fired.includes('basement-met')&&!s.ended){
     const steps=['少年扶着门框站稳，把护符攥回手心，又递向你：“拿着它，别弄丢。”','言峰侧身让开门口，低声说：“侧门通后巷。正街不能走。”','你扶住少年的手臂，他的重量比你以为的轻。'];
     return ['旁白',steps[n%steps.length]];
   }
   // 教会门前的对峙不原地循环：局势自己往前走，追兵从街上逼近到正门，逼出“现在必须选”。
   if(s.place==='church'&&c.hadAnswer&&!s.fired.includes('basement-met')&&!s.fired.includes('guard-held')){
     const t=(s.doorTicks=(s.doorTicks||0)+1);
     if(t===2){
       timedEvent(s,'churchStalk','church',[...s.present],'追兵在教堂外墙停住');
       return ['旁白','正门外传来脚步声。不止一个人，绕着教堂外墙走了半圈，在正门的台阶下停住。门后的喘息屏住了。言峰抬手熄灭了祭坛上最亮的那支烛。'];
     }
     if(t===3){
       timedEvent(s,'churchKnock','church',[...s.present],'有人叩响教堂正门');
       return ['kotomine','教堂正门被叩响，三下，不轻不重。言峰没有回头：“找他的问到了这里。卫宫士郎，晚祷的钟随时会响——门后的人等不起，我也拦不了他们太久。开门带他走，还是让他留在我的门后由我挡着，现在就得定。”'];
     }
     if(t>=4)return ['旁白','正门外的脚步开始沿台阶上来。门闩在门板里轻轻震了一下。'];
   }
   // 门外的东西还在时，垫拍写它的动静，不写“脚步声绕过街角”这种威胁已消失的句子。
   // 玩家已亲眼确认门外没人时，威胁不再顶门：他看到的算数。
   const threat=s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&!s.warehouseThreat?.checkedQuiet&&s.place==='warehouse';
   // 门口那一团已斩散：垫拍写空下来的正门，不得再写闷顶、暗影——散了就是没了。
   const cleared=s.warehouseThreat?.slain&&s.place==='warehouse';
   // 威胁被引走或玩家已亲眼确认门外没人：垫拍写安静下来的门口，不再写威胁还在。
   const quiet=(s.warehouseThreat?.followed||s.warehouseThreat?.checkedQuiet)&&s.place==='warehouse';
   const lines=threat?['门板外又是一下闷顶，门闩在卡槽里轻轻跳了一下。','门缝下那块暗影压在原处，没有退开。','刮擦声停了片刻，随后又响起来，比刚才更靠近门闩。']:
   cleared?['门槛上那道发黑的湿痕正在变淡。正门外的巷子空着，夜风灌进来。','门敞着，门外没有动静。湿痕淡得快看不出了。','巷口的碎木在风里轻响。正门的路空着，没有东西再贴上来。']:
   quiet?['檐下那块松脱的铁皮被风推了一下，撞在墙上，随即停住。门外没有别的东西。','你听了一会儿，门外只有风声。正门的路空着。','院墙根那只空水桶晃了晃，停了。四下安静下来。']:
   s.place==='church'?['祭坛的烛火矮了一截。门外没有脚步，但也没有风。','长椅的木料在夜里轻轻作响。地下室的门缝下，那线微光还在。','神父的影子投在门板上，比刚才更长。晚祷的时间又近了一分。']:
   ['远处的脚步声停了片刻，随后绕过了街角。','街灯下有什么东西一闪，再看时只剩空路。','夜风把院门吹得轻响了一下，随即停住。'];
   return ['旁白',lines[n%lines.length]];
 }),
 chapterBlock('观察现场',19,(s,c)=>c.count<2,(s,c)=>{
   if(doorDecision(s,c)){
     const steps=['你把手搭上冰凉的门闩，深吸了一口气。','你在门前站定，袖口被夜风掀起一角。','言峰退开半步，把门前的位置让给了你。'];
     const n=s.log.filter(b=>b.route?.chosen==='观察现场').length;
     return ['旁白',steps[n%steps.length]];
   }
   const q=typeof schoolThread==='function'?schoolThread(s):null;
   // 门已开过就不再写“紧闭的地下室门”：现场描述跟着已发生的事走。
   const met=s.fired.includes('basement-met');
   const phone=q&&q.student&&!q.phoneClosed&&!childAlong(s,q)?'手机屏幕亮着，通话还在计时。':'手机屏幕暗着。';
   const detail=s.place==='church'?(met?'地下室的门敞着，少年扶着门框站在灯下。烛台、长椅都在原处。':'烛台、长椅、紧闭的地下室门，都在原处。'):
   s.place==='warehouse'?(s.warehouseThreat?.slain?'正门敞着，门槛上的湿痕快淡尽了，门闩上的划痕还在。':'门闩上的划痕还在。')+phone:'你环顾四周，确认了身边的人。';
   return ['旁白',places[s.place]+'的灯还亮着。'+detail];
 }),
 chapterBlock('交还决定',1,()=>true,(s,c)=>{
   c.stop=true;
   // 移动回合统一用“你”：上一拍还在电话里说话，这一拍不能突然换成第三人称让玩家找不到自己。
   let cue='教会的门灯亮着。你要自己去、派 Saber 去，还是约她在那里会合？';
   if(s.fired.includes('basement-met')&&s.place==='church')cue=s.doorTicks>=3?'少年攥着护符看你，正门外的叩门声一下比一下重：带他从侧门走，还是把他留在神父的门后？':'少年就在门后，护符在你手心。带他离开这扇门，还是让他留在神父的庇护下？';
   // 玩家已说过不开门/守门：末拍不再原样问“开门还是守门”，写局面在升级，逼他下一步。
   else if(s.fired.includes('chapel-answer')&&s.place==='church')cue=s.doorTicks>=3?'追兵已叩响正门，言峰在等你拍板：开门带他走，还是让他留在神父的门后？':
     /不开|先不|别开|守住|守门|扣死|闩上/.test(c.text)?'门后的叩击又响了两下，比刚才急。你按着门闩没有动——门后的人屏着呼吸等你下一步。':'门后传来两下轻叩。你要开门，还是先守住入口？';
   // 孩子线进行中：任何地点都不凭空弹契约或教会门灯，末拍交给下方按救援进度改写。
   else if(!s.contract&&s.present.includes('saber')&&s.place==='warehouse'&&!(typeof schoolThread==='function'&&schoolThread(s).stage!=='resolved'))cue='Saber 伸出手。你可以答应契约，也可以先问清她的来历。';
   else if(s.place==='church'&&s.present.includes('saber'))cue=knows(s,'shirou','bell')?'神父的手还搭在门闩上。现在要问他第二声钟是什么意思吗？':'神父就在讲坛前。你可以拿纸条问他伤者的事，也可以先问钟声。';
   else if(s.place==='church'&&s.promise?.status==='open')cue='约定的门灯还亮着。是留在门前等她赴约，还是独自去问神父？';
   else if(s.place==='church'&&!s.present.includes('saber'))cue=(typeof schoolThread==='function'&&schoolThread(s).saberWindowWatch)?'Saber 留在卫宫宅盯着后窗，没有跟来。你可以直接问神父，也可以回去叫上她。':'Saber 留在'+places[s.people.saber.place]+'，没有跟来。你可以直接问神父，也可以回去叫上她。';
   else if(!s.present.includes('saber')&&!(typeof schoolThread==='function'&&schoolThread(s).student))cue='Saber 还在'+places[s.people.saber.place]+'守着。是继续这边的事，还是回去与她会合？';
   // 孩子还没救下：默认末拍也不推教会，指向眼前的救援（仓库的契约与门口威胁除外，下方按场景改写）。
   else if(typeof schoolThread==='function'&&schoolThread(s).stage!=='resolved'&&s.place!=='warehouse')cue='孩子还在电话那头等着。接下来怎么做，由你定。';
   if(typeof schoolCaption==='function'&&s.episode&&!s.ended){
     const q=schoolThread(s);
     if(!q.student&&s.place==='warehouse'&&!c.meet&&c.intent!=='bond'&&!c.travel)cue=schoolCaption(s);
     // 老师已找上楼梯口或孩子已托付：末拍指向撤离或教会，不再泛问。
     else if((q.stairResolved||q.handedToTeacher)&&s.place==='school_stairwell')cue=q.handedToTeacher?'孩子跟老师去了操场。纸条指向冬木教会，晚祷六时——现在动身，还是先做别的？':'值班老师在楼梯口等着。跟他带孩子撤到操场，还是先问他楼里搜寻的情况？';
   // 士郎已在器材室门外：末拍指向开门救人，不再泛问会合。已对过暗号就不再让玩家重敲一遍。
   // “暗号”就是敲门让孩子认出你，不是事先约好的口令：措辞说清楚，玩家不用猜。
   else if(!q.student&&s.place==='school_stairwell')cue=q.atDoor?(typeof wireRemoved==='function'&&wireRemoved(s)?'孩子听出了你的声音，门把上的铁丝已经取下，门只是没锁的门。推开门接他出来，还是再贴着门跟他说两句？':'孩子听出了你的声音，铁丝还剩半圈。拧开它开门接人，还是再贴着门跟他说两句？'):'你就在器材室门外，门从外面被铁丝拧死。敲几下门让他认出是你，还是先隔着门报个名字？';
   // 孩子还没救下时不推教会：纸条还没读到，末拍指向眼前的救援，不凭空弹契约或门灯。
   else if(!q.student&&!q.fetching&&s.place!=='warehouse')
     cue=q.stage==='searching'?'值班老师在楼里逐层找，孩子还困在器材室。去西楼梯接他，还是先做别的？':
     s.present.includes('saber')?'孩子还困在器材室，电话通着。去西楼梯接他，还是让 Saber 去？':'孩子还困在器材室，电话通着。去西楼梯接他，还是先打电话叫 Saber 过来？';
   else if(!q.student&&q.fetching&&!q.fetchDone)cue='Saber 在去接孩子的路上，电话别挂。你这边先做什么？';
   else if(!q.student&&s.place!=='warehouse')cue='孩子还在电话那头等着。接下来怎么做，由你定。';
     // 获救存疑：末拍指向核实孩子，不推教会。
     else if(q.student&&q.unverified)cue='孩子说出来了，却没见到老师，短信是陌生号码发的。他独自在操场。要先核实他的安全，还是先处理眼前的事？';
     // 孩子由谁照看按事实写：Saber 接到的就是 Saber 陪着，不凭空换成老师。
     else if(q.childWhere==='yard'&&!q.followUp)cue=q.student==='saber'?'孩子在操场，Saber 陪着，安全。他手里那张纸条还没人读过——去操场当面问，还是请 Saber 电话里念给你听？':'孩子在操场，老师陪着，安全。他手里那张纸条还没人读过——去操场当面问，还是请老师电话里念给你听？';
     // 纸条线索未查证时，末拍指向教会；线索已断则指向安置孩子，不再推已失败的选择。
     else if(q.student&&q.followUp&&!s.fired.includes('chapel-answer')&&s.place!=='church')
       cue=q.vespersMissed?'伤者被转移了，纸条这条线断了。'+(childAlong(s,q)?'孩子还在你身边，接下来怎么安置他？':'孩子有'+(q.student==='saber'?'Saber':'老师')+'照看。接下来做什么？'):
       q.policeArrived?'警察就在旁边等着。你把孩子交给他们，还是先问清什么？':
       q.policeCalled?'警察在路上，孩子攥着你的袖口。趁这段时间，你想问他什么，还是做什么？':
       q.childWhere==='yard'?'孩子安全了，'+(q.student==='saber'?'Saber':'老师')+'看着。纸条指向冬木教会，晚祷六时——现在动身，还是先做别的？':
       q.archerGuard?'孩子有 Archer 照看，你腾出手了。纸条指向冬木教会，晚祷六时——现在动身，还是先做别的？':'纸条指向冬木教会，晚祷六时。要去查证，还是先处理眼前的事？';
     // 期限可读：现在时刻、距六点余量随末拍报出，玩家不用自己猜时间。
     if(q.followUp&&!q.vespersMissed&&s.place!=='church'&&!s.ended&&typeof clockLabel==='function')
       cue+='（现在 '+clockLabel(s.worldTime)+'，距晚祷还有 '+Math.max(0,18*60-s.worldTime)+' 分钟。）';
   }
   return ['旁白',cue];
 })
];
function dialogueView(s,text){
 const here=roster(s),others=s.present.filter(id=>id!=='shirou');
 const id=others.find(id=>text.toLowerCase().includes(personName(s,id).toLowerCase())||
   (s.people[id].role==='teacher'&&text.includes('老师'))||(s.people[id].role==='passerby'&&text.includes('路人'))||(id==='kotomine'&&text.includes('神父')))||others.find(id=>id===s.face)||others[0]||null;
 const facts={bell:'亲眼见过或已被告知：第二声钟响时，神父合上地下室的门。',scar:'仓库门闩上有一道新划痕。',seal:'士郎手背上的令咒仍有感应。',window:'仓库后窗被三排新钉子钉死，有人不想让里面的人从那儿出去。'};
 const who=id||'shirou';
 const view={who:id,speaker:id?personName(s,id):'旁白',location:places[s.place],place:s.place,
   present:s.present.map(p=>personName(s,p)),state:here[who],knowledge:(s.knowledge?.[who]||[]).map(k=>facts[k]||k),
   background:'冬木教会的神父负责监督圣杯战争，可以向他询问规则。去不去由士郎决定。',
   contract:s.contract,promise:[s.promise?.from,s.promise?.to].includes(who)?s.promise:null,
   recent:s.log.filter(b=>b.place===s.place&&b.graph?.present?.includes(who)&&
     (b.who===who||b.who==='shirou')).slice(-5).map(b=>[personName(s,b.who),b.text])};
 // 建立的情景随视图下发：电话里的孩子、未解的异常、追来的威胁，在场人物都据此说话。
 if(typeof schoolCaption==='function'&&s.episode){view.sceneLead=schoolCaption(s);view.threads=threadSummary(s);}
 return view;
}
function conversation(old,text){
 const s=structuredClone(old),start=s.log.length,v=dialogueView(s,text);
 beat(s,'shirou',text);
 const q=typeof schoolThread==='function'?schoolThread(s):null;
 // 问时间不再要求必须有对话对象：独自看表也是事实查询，立刻拿到时刻和余量，不落闲聊垫拍。
 if(/几点|现在.{0,3}时间|离六点|还有多久|多久.{0,4}六点/.test(text)&&typeof clockLabel==='function'){
   const who=v.who||'旁白';
   let reply=q&&q.followUp&&!q.vespersMissed?(v.who?'“现在 '+clockLabel(s.worldTime)+'。纸条上的六点是 '+Math.max(0,18*60-s.worldTime)+' 分钟以后——拖不起。”':'现在是 '+clockLabel(s.worldTime)+'。纸条上的六点是 '+Math.max(0,18*60-s.worldTime)+' 分钟以后——拖不起。'):(v.who?'“现在 '+clockLabel(s.worldTime)+'。”':'现在是 '+clockLabel(s.worldTime)+'。');
   // 同句还问了别的（“他”是谁之类）：一句话交代其余的，不能只报个时间就把问题吞了。
   const rest=text.replace(/现在几点了?[，,]?|离六点还有多久[？?]?|现在.{0,3}时间|还有多久[？?]?/g,'');
   if(q&&q.followUp&&/[？?]/.test(rest)&&/他是谁|是谁|认识|说过什么|听出|喊人/.test(rest)){
     reply+=v.who?'他顿了顿：“你问的其余那些，孩子知道的都说了——纸条没写名字，他没见过人。再问也是这两句。”':'纸上没写名字，孩子也没见过人——再问也是这两句。';
   }
   beat(s,who,reply);beat(s,'旁白','话答完了，眼前的事还摆着。');
   s.diary.push({start,at:s.log.length-1,place:s.place,text,result:reply,event:'原地交谈'});
   return s;
 }
 // 问“纸上的他是谁”：这是纸条这条线的核心疑问，就地给出已知与未知，不掉进闲聊垫拍。
 // 言峰还没开口时只说纸上没写、得去教会问，不抢答“伤者”。
 if(q&&q.followUp&&/他是谁|是谁|认识|见过|家里人/.test(text)&&/他|那个人|纸上/.test(text)&&!/名字|叫什么/.test(text)){
   const who=v.who||'旁白';
   const answered=s.fired.includes('chapel-answer');
   const line=answered?'“言峰认下了：被带走的是个失去从者的伤者，就在他那扇门后。追他的人还在街上。”':
     (v.who?'“纸上没写他是谁，也没写他的情况。孩子只攥着这张纸，没见过人。要弄清楚，只能去教会问神父。”':'纸上没写他是谁，也没写他的情况。孩子只攥着这张纸，没见过人。要弄清楚，只能去教会问神父。');
   beat(s,who,line);beat(s,'旁白','话答完了，眼前的事还摆着。');
   s.diary.push({start,at:s.log.length-1,place:s.place,text,result:line,event:'原地交谈'});
   return s;
 }
 const reason=/教会|神父/.test(text);
 // 人已在教会时不再说“去见他”：就地指认，避免玩家怀疑自己的位置。
 const atChurch=s.place==='church'&&s.present.includes('kotomine');
 // 玩家说「以后再说/先别讲」时不背诵来历：一句带过，把话头交回当下。
 // 「先别」只在指向说话内容时才算推迟；「先别出声/开门」是对孩子的指令，不触发。
 const defer=/以后再说|之后再|别耽误|先救人|等这事|回头再|先别(?:讲|说|问|提)/.test(text);
 // 本地回应不再万能反问：按当下情景给一句有内容的接话。
   const situational=q&&!q.student?(s.place==='school_stairwell'?'“孩子就在门后。先敲几下门让他认出是你，再拧铁丝——别硬来，里面只有他一个。”':
     q.stage==='searching'?'“值班老师在楼里逐层找，孩子还困在器材室，电话通着。我建议现在就过去西楼梯，别等老师绕完一圈。”':
     '“电话还通着，孩子在学校那边等。我建议先弄清他在哪扇门后，再决定谁过去。”'):
   q&&q.fetching&&!q.fetchDone?(q.childWhere==='yard'?'“Saber 已经去操场接他了，孩子还在电话那头。我们这边把追来的东西盯住，别让它绕去操场。”':'“Saber 已经在去学校的路上了，孩子还在器材室里，电话别挂。我们这边把门口的事解决掉，就过去。”'):
   q&&q.fetchDone&&q.student==='saber'?'“孩子在 Saber 身边，安全。发假短信、从高处拍照的人还没露面——这条线不能就这么放下。”':
   q&&q.fakeSms&&!q.unverified?(typeof wireRemoved==='function'&&wireRemoved(s)?'“那条短信是发到你这儿的，孩子看不到。做局的人想让你以为事情了结。门把上的铁丝已经拆了，孩子还在门后不敢自己开——过去推开门接他，或者让 Saber 去。”':'“那条短信是发到你这儿的，孩子看不到。做局的人想让你以为事情了结。孩子还在门后，门从外面拧死着——他出不来，除非有人去拧。先过去，或者让 Saber 去。”'):
   q&&q.unverified&&s.place==='school_yard'?'“人就在灯杆底下。过去蹲下来，让他看清是你——先安他的心，短信的事见面再说。”':
   q&&q.unverified?'“孩子出来了，可没人核实他在哪、跟谁在一起。短信是陌生号码。先找到他、确认他安全，别的都往后放。”':
   q&&q.childWhere==='yard'&&!q.followUp?(q.student==='saber'?'“孩子在操场，Saber 陪着，安全。他手里那张纸条还没人看过——去操场当面问他，别在电话里绕。”':'“孩子在操场，老师陪着，安全。他手里那张纸条还没人看过——去操场当面问他，别在电话里绕。”'):
   q&&q.childWhere==='yard'&&q.followUp?'“孩子安全了，'+(q.student==='saber'?'Saber':'老师')+'看着。现在的问题是纸条：六点前赶到教会，还是先查别的？你定，我照办。”':
   q&&q.student&&!q.followUp?(childAlong(s,q)?'“孩子手里那张纸条还没人看过。让他念出来，也许就知道下一步去哪。”':'“孩子隔着电话说攥着张纸条。让他念给你听，也许就知道下一步去哪。”'):
   q&&q.vespersMissed?'“晚祷过了，人被带走了。这条线断了，但孩子还在。先想怎么安置他。”':
   q&&q.doorStalemate&&!q.doorBroken&&s.place==='warehouse'?(s.present.includes('saber')?(s.warehouseThreat?.slain?'“巷口这个是后来赶到的，比门口那团大。后窗钉死，只有正门。我开路，你贴着我冲过去——再等就被堵死。你定。”':'“它绕到正门路上了，没走。后窗钉死，只有正门。我开路，你贴着我冲过去——再等就被堵死。你定。”'):'它堵在正门出去的路上，没走。后窗钉死，只有正门。'+(q.followUp?'要赶六点，就得趁它没合围冲出去。':'要出去救孩子，就得趁它没合围冲出去。')):
   q&&q.student&&q.followUp?'“纸条指向教会，六点不等人。'+(childAlong(s,q)?'孩子跟着我们，到了再安置。':q.unverified?'但孩子还没核实安全，我不赞成把他一个人丢在操场。':q.childWhere==='yard'?'孩子有'+(q.student==='saber'?'Saber':'老师')+'照看，这边没有牵挂。':'')+'你点头，我就开路。”':null;
 // 独自一人的本地回应不再用系统口吻：以士郎当下真实的处境收束。
 const here=places[s.place];
 const aloneReply=q&&!q.student?(s.place==='school_stairwell'?'你贴着器材室的门板听了一会儿。门后孩子的呼吸声和听筒里的重叠在一起。老师还在楼上找。':s.warehouseThreat?.slain?'你贴着门板听了一会儿。门口那团东西已经散了，巷子空着，手机里孩子的呼吸声还在。你一个人守着这扇敞开的门。':'你贴着门板听了一会儿。门外那东西还在，手机里孩子的呼吸声还在。你一个人守着这扇门。'):
   q&&q.childWhere==='yard'?'你在'+here+'站定。孩子在操场，'+(q.student==='saber'?'Saber':'老师')+'陪着，安全。手里只有那张纸条和上面的地址。':
   q&&q.student?'你在'+here+'环顾四周。孩子的位置是确定的，能依靠的只有手里这部电话和纸条上的地址。':'你在原地停下脚步，理了理思绪。';
 const answer=!v.who?aloneReply:defer?'好，那就先办眼前的事。':reason&&!/先别管|先不去|不去教会|等会儿再说|回头再|先救人/.test(text)?(atChurch?'神父就在你面前。要问什么，直接开口。':
   q&&q.student&&q.followUp?'“纸条指向教会，这没错。但先想清楚：六点前赶不赶得到，孩子这边谁看着。想好了我们就动。”':
   q&&!q.student?'“教会的事我记着，但孩子还困在楼里，电话通着。先把他接出来，教会那边我去查也不迟。”':'教会的神父负责监督这场战争。去见他，是为了问清我们要遵守哪些规则。'):
 situational||'我听着。你最担心的是什么？';
 let reply=answer;
 // 时间提问在任何分支前接住：报当前时刻和距六点的余量，不让它掉进自我介绍。
 if(v.who&&/几点|现在.{0,3}时间|离六点|还有多久|多久.{0,4}六点/.test(text)&&typeof clockLabel==='function'){
   reply=q&&q.followUp&&!q.vespersMissed?'“现在 '+clockLabel(s.worldTime)+'。纸条上的六点是 '+Math.max(0,18*60-s.worldTime)+' 分钟以后——拖不起。”':'“现在 '+clockLabel(s.worldTime)+'。”';
 }
 // 自我介绍只在玩家真的问眼前这个人的名字时触发；问“纸上的他是谁”不算。
 else if(v.who&&/名字|叫什么|名号/.test(text)&&!/他是谁|那个人是谁|楼下|喊人/.test(text)){
   reply='你可以叫我'+v.speaker+'。';
 }
 if(v.who&&typeof schoolThread==='function'&&!schoolThread(s).student&&/怎么办|发生了什么|怎么回事|你的打算|怎么帮|为什么要救|你想做什么/.test(text)){
   reply=v.who==='saber'?'“一个孩子把最后一通电话打到了这里。我想先听出他在哪扇门后，再去接他。契约的事可以等。”':
     v.who==='rin'?'“西楼梯有扇门从外面反锁。先找到守楼的人，我去查魔力从哪里来。”':answer;
 }
 // 给 Archer 下盯梢指令：他照办，不再答非所问。
 if(v.who==='archer'&&q&&q.archerSpoke&&/盯|记下车牌|留意|看着那辆|别打草惊蛇/.test(text)){
   reply='“我盯着。车牌下半截被遮着，能记多少记多少。它一动，我告诉你。”';
 }
 // 记忆回放只对同伴生效：问孩子“记不记得”是救援对话，交给孩子的戏，不拿士郎旧话顶替。
 if(v.who&&v.who!=='child'&&typeof memoriesFor==='function'&&/记得|记不记得|还记不记得|我以前说过/.test(text)){
   const memory=memoriesFor(old,v.who,text).find(e=>e.kind==='speech'&&e.speaker==='shirou'&&
     !/[?？]|记得/.test(e.content)&&
     memoryScore(e,text)>0);
   reply=memory?'你当时亲口说过：“'+memory.content+'”':'我不记得你向我说过这件事。';
 }
 // 孩子的回应按状态走：在电话里/在身边是两种处境。孩子不在 people 名册里，按称呼和处境指认。
 // 话是冲别人喊的（问楼梯上的人、让凛看孩子）不算对孩子说：交给导演按本意回应。
 const childTalk=q&&q.student&&/小雨|孩子|小朋友/.test(text)&&childAlong(s,q)&&q.childWhere!=='office'&&
   !/谁在那|你是谁|把手电|凛你|帮我看着|老师/.test(text);
 if(childTalk){
   const nm=q.childName||'小雨';
   reply=/怕|哭|抱|没事|别怕|哥哥/.test(text)?'他把脸埋在你肩窝里，闷闷地说：“……别走。”':
     /名字|叫什么/.test(text)?'“'+nm+'。”他小声答，手指还攥着你的袖口。':
     '他仰头看着你，点了点头，没有松手。';
 }
 // 末拍写现场正在发生的事，不用“话头在你这边”这类空句催玩家交作业。
 // 威胁已被引走/斩散/玩家亲眼确认过门外没人时，不再写“门外的动静还在”——那会让玩家以为自己的观察没算数。
 const doorQuiet=s.warehouseThreat?.slain||s.warehouseThreat?.followed||s.warehouseThreat?.checkedQuiet;
 // 局面自己在催：有倒计时就报余量，有威胁就写它的动静，不总用“都在等你拿主意”这句模板。
 const pressing=q&&q.followUp&&!q.vespersMissed&&typeof clockLabel==='function'?'纸条上的六点不等人——现在 '+clockLabel(s.worldTime)+'，还剩 '+Math.max(0,18*60-s.worldTime)+' 分钟。':null;
 const tail=childTalk?'孩子攥着你的袖口，仰头等你拿主意。':v.who?(q&&q.student&&!q.phoneClosed&&!childAlong(s,q)&&q.childWhere!=='yard'?'听筒里孩子的呼吸声还在，他没有催你，只是等着。':
   q&&q.withShirou?'孩子攥着你的袖口，仰头等你拿主意。':pressing||'没有人再开口，都在等你拿主意。'):
   (q&&q.student&&!q.phoneClosed&&q.childWhere!=='yard'?'电话还通着。接下来怎么做，由你定。':doorQuiet?'四下安静下来。接下来怎么做，由你定。':pressing||'门外的动静还在。接下来怎么做，由你定。');
 // 回答挂在说话人名下，不挂旁白：玩家问的是凛，答话的就该是凛，旁白只写动作和收束。
 const replyWho=v.who||'旁白';
 const lines=[['旁白',childTalk?'你在孩子面前放轻了声音。':v.who?(v.speaker==='远坂凛'?'凛挑了下眉，等你把话说完。':v.speaker==='Archer'?(s.place==='warehouse'?'Archer 把视线从巷口收回来，落在你身上。':'Archer 收回望向暗处的目光，落在你身上。'):v.speaker+'停下手上的动作，听你把话说完。'):'你在原地停下脚步。'],[replyWho,reply],
 ['旁白',tail]];
 for(const [who,line] of lines)beat(s,who,line);
 s.diary.push({start,at:s.log.length-1,place:s.place,text,result:reply,event:'原地交谈'});
 return s;
}
function* chapterSteps(old,raw){
 const text=raw.trim();
 if(!text||text.length>500||old.ended)throw Error('当前无法执行这个行动。');
 const s=structuredClone(old),start=s.log.length;
 const c={text,stay:stationaryPeople(s,text),intent:interpret(text),travel:travelOrder(s,text),meet:/约定|约好|约在/.test(text),
   ask:/问|为什么|什么|谁|来历|钟声|纸条|伤者|带走|门后/.test(text),share:/告诉|转述|分享/.test(text),
   hadAnswer:s.fired.includes('chapel-answer'),count:0,stop:false};
 // 拿着纸条线索问门后的人，同样绕过纯提问拦截，交给纸条对质。
 const askNote=s.place==='church'&&typeof schoolThread==='function'&&schoolThread(s).followUp&&/纸条|伤者|带走|门后|地下室/.test(text)&&!/去教会/.test(text);
 const askPriest=askNote||(s.place==='church'&&s.contract&&s.present.includes('saber')&&knows(s,'shirou','bell')&&/钟|锁门|地下室/.test(text)&&!/去教会/.test(text));
 // 守门/让他留下是行动指令，即使句中带问句也不走纯提问拦截。
 const guardAct=/守门|守住|保护|掩护|留他|让他留|留在神父/.test(text)&&!/为什么|要不要|该不该/.test(text);
 // 见过少年后“带他走”是决定不是闲聊：同样绕过纯提问拦截，交给带他离开块。
 const leadAct=s.place==='church'&&s.fired.includes('basement-met')&&/带(?:他|你)?(?:走|离开|出去)|扶他(?:起来|出去)|我们(?:走|离开|出去)|离开这里|跟我走/.test(text)&&!/不带|别走|先不|留下|留在|为什么|要不要|该不该/.test(text);
 // 缔约表态是行动不是提问：句子里同时问别的事，也要让契约块接住；但“为什么要答应契约”本身是提问。
 const bondAct=!s.contract&&s.present.includes('saber')&&/缔约|缔结|签订|接受契约|契约.{0,4}(?:答应|接受|同意)|(?:答应|接受|同意).{0,4}契约|我跟你(?:缔|签)/.test(text)&&!/不缔|不签|拒绝|不接受|为什么|为何|要不要|该不该|代价|意味着/.test(text);
 // 委派 Saber 是行动指令：句子里同时安抚孩子、带问句，也不走纯提问拦截。
 const delegateAct=s.present.includes('saber')&&/(?:让|派|请|托付给|拜托)\s*(?:Saber|剑士)\s*(?:先)?(?:去|过去|出发|动身|接|找|看看|确认)|(?:Saber|剑士)[，, ]*(?:你)?(?:先)?(?:去|过去|出发|动身|接|找|看看|确认)/i.test(text)&&!/为什么|要不要|该不该|能不能|吗|[？?]/.test(text);
 // 让 Archer 留下陪孩子也是委派：同句说去教会，交给留守委派块，不被纯提问拦截吞掉。
 const archerGuardAct=typeof schoolThread==='function'&&schoolThread(s).withShirou&&s.present.includes('archer')&&
   /(?:让|请|能.{0,4}让|拜托).{0,8}Archer.{0,12}(?:留下|陪着?|照看|看着|守)/i.test(text)&&!/为什么|要不要|该不该/.test(text);
 // 玩家明确要求斩掉门外的东西：这是行动指令，句尾带问句（“能用剑劈开吗”）也不走纯提问拦截。
 const clearAct=s.place==='warehouse'&&s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&s.present.includes('saber')&&
   /(?:动手|斩|劈|砍|解决掉|清掉|除掉|开门吧|拉开门|拔开门|冲出去)/.test(text)&&!/别开|不开|先不|为什么|要不要|该不该/.test(text);
 if(clearAct)c.intent='aid';
 if(delegateAct||archerGuardAct)c.intent='aid';
 if(bondAct)c.intent='bond';
 if((asksWithoutActing(text)&&!askPriest&&!guardAct&&!bondAct&&!delegateAct&&!leadAct&&!clearAct)||(!c.travel&&!c.meet&&!c.share&&!askPriest&&!guardAct&&!bondAct&&!delegateAct&&!leadAct&&!clearAct&&
   c.intent==='talk'&&!/守门|开门|打开|推门|继续|等她|赴约|会合|等待|签订|缔结|接受契约|契约/.test(text))){
   // 孩子当面问过、还没得到回答的问题：引擎补上他的回应，不让它无声消失。
   const s2=conversation(old,text);
   const q2=typeof schoolThread==='function'?schoolThread(s2):null;
   if(q2&&q2.withShirou&&/认识|见过|是不是/.test(text)&&/门后|那个人|他/.test(text)&&!/老师/.test(text)){
     const nm=q2.childName||'小雨';
     beat(s2,'旁白',nm+'顺着你的目光看向那扇门，想了想，摇头：“不认识……我没见过他。只是纸上说的那个人。”他说完往你身后缩了缩。');
     s2.diary.at(-1).at=s2.log.length-1;
   }
   return s2;
 }
 if(c.meet)c.travel=null;
 // “走之前先看一眼器材室”：先执行看，这一回合不动身。看的内容按地点给，玩家的话有着落。
 if(c.travel?.lookFirst){
   const q=schoolThread(s);
   const inside=s.place==='school_stairwell'?(q.student?'器材室的门敞着，垫子掀在一边，书包带蹭出的灰印还在地上。孩子已经出来了，里面空了。':'你贴着门缝往里看：垫子掀着一角，书包带蹭出的灰印拖到门边。孩子缩在垫子后面，攥着一张纸，眼睛盯着门缝外的你。'):
     s.place==='warehouse'?'你回头看了一眼仓库：门闩上的划痕还在，后窗那排新钉子泛着冷光。屋里没有别的东西在动。':'你环顾四周，把眼前的地方又看了一遍，没有新的发现。';
   beat(s,'shirou',text);
   beat(s,'旁白',inside);
   beat(s,'旁白','看完了。接下来怎么做，由你定。');
   s.log.at(-1).route={chosen:'走前查看',before:graphView(s)};
   s.diary.push({start,at:s.log.length-1,place:s.place,text,result:inside,event:'走前查看'});
   return s;
 }
 // 只说“跟我走/现在就走”没给目的地时，按当下最紧要的事定去向，不反问玩家。
 // 要求祈使式的催促短语；“继续聊天”里的“继续”不算出发指令。
 if(!c.travel&&!c.meet&&c.intent==='go'&&/现在就走|马上走|立刻出发|这就走|快出发|先出门|跟我(?:一起)?走|我们走|出发吧|走吧|带我去|那就冲|冲出去|拉开门闩|开门出去|你开路|跟着你冲|跟你冲|我跟着你|我跟着|跟着你/.test(text)&&
    typeof schoolThread==='function'&&s.episode){
   const q=schoolThread(s);
   // 孩子没核实安全时，“冲出去”是去学校找他；已在校内就直接去操场。核实过了才按纸条去教会。
   const dest=!q.student?'school_gate':q.unverified?(schoolPlaces.has(s.place)?'school_yard':'school_gate'):(q.followUp&&!s.fired.includes('chapel-answer')?'church':null);
   if(dest&&dest!==s.place){
     // Saber 被派去接孩子时不在场：士郎独自出发，不再凭空把她拉回来。
     const ids=['shirou',...(s.present.includes('saber')&&!c.stay.saber?['saber']:[])];
     c.travel={ids,place:dest};
   }
 }
 // 明确说“我们/一起去某地”而 Saber 在场：她默认随行，除非玩家要她留下。
 // 「我在旁边帮你扶着门/我跟在你后面」也是同行：玩家把自己排进了她的行动里。
 if(c.travel&&s.present.includes('saber')&&!c.travel.ids.includes('saber')&&!c.stay.saber&&
    /我们|一起|带上|跟我|我在旁边|我跟你|跟在你|贴着你|我贴着|你开路|带路/.test(text))c.travel.ids.push('saber');
 // 同在校内查异常的凛和 Archer：士郎在校内走动，他们跟着走，不凭空留在原地或闪现。
 // Archer 已受委派留守照看孩子：他留在原地，不随士郎移动。
 if(c.travel&&typeof schoolPlaces!=='undefined'&&schoolPlaces.has(s.place)&&schoolPlaces.has(c.travel.place)){
   const qg=typeof schoolThread==='function'?schoolThread(s):null;
   for(const id of ['rin','archer'])if(s.present.includes(id)&&!c.travel.ids.includes(id)&&!(id==='archer'&&qg?.archerGuard))c.travel.ids.push(id);
 }
 // 去教会查证而凛和 Archer 在校内：他们查的就是这条线，默认同行，不凭空消失。
 // 凛已明确说过要留守盯读数（正文里出现“我留在这层/我盯着”）：她的决定算数，不默认跟去教会。
 if(c.travel&&c.travel.place==='church'&&typeof schoolPlaces!=='undefined'&&schoolPlaces.has(s.place)){
   const qg=typeof schoolThread==='function'?schoolThread(s):null;
   const rinStays=/我留在这层|我留在(?:这里|学校)|读数我盯着|我盯着读数|我留(?:下来|在这)/.test((s.log||[]).slice(-10).filter(b=>b.who==='rin').map(b=>b.text).join(''));
   for(const id of ['rin','archer'])if(s.present.includes(id)&&!c.travel.ids.includes(id)&&!c.stay[id]&&!(id==='archer'&&qg?.archerGuard)&&!(id==='rin'&&rinStays))c.travel.ids.push(id);
 }
 if(/缔结|签订|接受契约/.test(text)&&c.intent!=='hold'&&c.intent!=='talk')c.intent='bond';
 if(c.travel&&!s.present.includes('saber')&&c.travel.ids.includes('saber'))throw Error('Saber 不在现场，无法当面委派。');
 if(!c.travel&&!c.meet&&!c.ask&&!c.share&&c.intent==='talk'&&!leadAct&&!/门|继续|等她|赴约|会合|等待/.test(text))
   throw new UnmatchedChapterIntent('这句话的意图还不明确。可以说明要询问谁、调查什么，或让谁去哪里。');
 const used=new Set();
 beat(s,'shirou',text);
 for(;c.count<9&&!c.stop;c.count++){
   const pool=chapterBlocks.filter(b=>!used.has(b.id)&&b.when(s,c));
   const ranked=pool.sort((a,b)=>b.priority-a.priority);
   // 只有同时合格的见闻转述参与网络排序。
   let reportScores=null;
   if(reportIds.has(ranked[0].id)){
     const boundary=ranked.findIndex(b=>!reportIds.has(b.id));
     const choices=ranked.slice(0,boundary<0?ranked.length:boundary);
     if(choices.length>1){
       const scores=yield {before:graphView(s),text,candidates:choices.map(b=>b.id)};
       if(scores&&choices.every(b=>Number.isFinite(scores[b.id]))){
         choices.sort((a,b)=>scores[b.id]-scores[a.id]||b.priority-a.priority);
         ranked.splice(0,choices.length,...choices);
         reportScores=Object.fromEntries(choices.map(b=>[b.id,scores[b.id]]));
       }
     }
   }
   const block=ranked[0];used.add(block.id);
   const before=graphView(s),[who,line]=block.run(s,c);
   if(names[who])s.face=who;
   beat(s,who,line);
   s.log.at(-1).route={chosen:block.id,candidates:ranked.map(b=>[b.id,b.priority]),...(reportScores?{reportScores}:{}),before};
   if(s.ended)break;
 }
 s.diary.push({at:s.log.length-1,place:old.place,text,result:s.log.at(-1).text,event:[...used].join('、'),start});
 return s;
}

const reportIds=new Set(['剑士转述','士郎转述','接收枪痕报告']);

// 同步重放用于本地运行和编译手写章节语料。
function chapterTurn(old,text){
 const steps=chapterSteps(old,text);
 let step=steps.next();
 while(!step.done)step=steps.next();
 return step.value;
}
async function playChapterTurn(old,text,rank){
 if(!rank)return chapterTurn(old,text);
 const steps=chapterSteps(old,text);
 let step=steps.next();
 while(!step.done){
   let scores=null;
   try{scores=await rank(step.value)}catch{/* 服务离线时沿用章节优先级。 */}
   step=steps.next(scores);
 }
 return step.value;
}

// 旧版可能在最后一拍写入网络预测。用原始输入重放，防止错误传入后续回合。
// 只沿用状态一致的已渲染台词。纯对白不改变世界，可以沿用其原始拍数。
function replayChapterSave(saved){
 const old=saved.state;
 let rebuilt=chapterStart(),cursor=0,previousEnd=0;
 for(const entry of old.diary){
   if(entry.start!==previousEnd+1||old.log[entry.start]?.who!=='shirou'||
      old.log[entry.start].text!==entry.text||!old.log[entry.at])return null;
   const start=rebuilt.log.length;
   let next;
   try{next=chapterTurn(rebuilt,entry.text)}catch{return null}
   const fresh=next.diary.at(-1);
   if(fresh.event==='原地交谈'&&entry.event==='原地交谈'&&
      JSON.stringify(old.log[entry.start].graph)===JSON.stringify(next.log[start].graph)){
     next.log.length=start+1;
     for(const b of old.log.slice(entry.start+1,entry.at+1))beat(next,b.who,b.text);
     fresh.at=next.log.length-1;fresh.result=entry.result;
   }else if(entry.at-entry.start===fresh.at-start){
     for(let offset=1;offset<=entry.at-entry.start;offset++){
       const prev=old.log[entry.start+offset],b=next.log[start+offset];
       if(prev.route?.chosen===b.route?.chosen&&prev.who===b.who&&
          JSON.stringify(prev.graph)===JSON.stringify(b.graph))b.text=prev.text;
     }
     fresh.result=next.log.at(-1).text;
   }
   if(saved.cursor>=entry.start&&saved.cursor<=entry.at){
     cursor=saved.cursor===entry.at?fresh.at:Math.min(start+saved.cursor-entry.start,fresh.at);
   }
   previousEnd=entry.at;
   rebuilt=next;
 }
 return previousEnd===old.log.length-1?{...saved,state:rebuilt,cursor}:null;
}

function restoreChapterSave(saved){
 const s=saved.state;
 if(s.episode!=='church-meeting-v1'||s.chapterSaveVersion>=2)return saved;
 const replayed=replayChapterSave(saved);
 if(replayed)return replayed;
 // 早期不完整的存档保留原日志，按仍可验证的末拍和事件恢复。
 for(const entry of s.diary){
   const frame=s.log[entry.at],route=frame?.route;
   if(!route?.before||!['交还决定','打开门','守住门口'].includes(route.chosen))continue;
   const graph=structuredClone(route.before);
   graph.tick=frame.tick;
   if(route.chosen!=='交还决定'){
     graph.ended=true;
     const ending=route.chosen==='打开门'?'ending:open':'ending:guard';
     if(!graph.events.includes(ending))graph.events.push(ending);
   }
   frame.graph=graph;frame.place=graph.place;frame.chapter=graph.chapter;
 }
 const last=s.log.at(-1).graph;
 if(last?.people?.shirou){
   s.people=structuredClone(last.people);
   s.place=s.people.shirou.place;
   s.present=Object.keys(s.people).filter(who=>s.people[who].place===s.place);
   s.knowledge=structuredClone(last.knowledge||{});
   s.promise=structuredClone(last.promise??null);
   s.contract=!!last.contract;s.ended=!!last.ended;s.fired=[...last.events];
   s.clues=last.clues;s.chapter=last.chapter;
   if(!s.present.includes(s.face))s.face=s.present.find(who=>who!=='shirou')||'shirou';
   last.place=s.place;last.present=[...s.present];s.log.at(-1).place=s.place;
 }
 s.chapterSaveVersion=2;
 return saved;
}

class UnmatchedChapterIntent extends Error {}
