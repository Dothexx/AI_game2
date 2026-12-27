/* 学校支线。人物的来电、提议和校方的搜寻都有独立进度。 */
function schoolThread(s){
 return s.schoolStory||{stage:'call',response:null,student:null};
}
// 孩子是否实际在士郎身边：亲自救下的，或 Saber 接到后送回来的。电话那头的孩子不算在场。
function childAlong(s,q=schoolThread(s)){
 return !!(q.withShirou||(q.student==='saber'&&s.people.saber?.place===s.place&&s.place!=='warehouse'));
}
// 铁丝是否已被拆下：从最近的旁白和台词里找事实，拆过的门不再拧一遍。
function wireRemoved(s){
 return /铁丝.{0,12}(?:褪|拆|松|取|解开|拿开|取下)|拆.{0,4}铁丝/.test((s.log||[]).slice(-14).map(b=>b.text).join(''));
}
function schoolOptions(s){
 const q=schoolThread(s);
 if(s.searchParty?.phase==='knocking'&&s.place==='warehouse')return ['开门','暂不开门'];
 if(q.student){
   // 孩子已脱险：线索优先指向纸条上的教会，而不是继续泛问。
   if(!q.followUp)return ['问孩子纸条上写了什么',childAlong(s,q)?'留下陪他等家人':q.childWhere==='yard'?'去操场找孩子':'问孩子还有谁在楼里'];
   if(s.fired.includes('chapel-answer')&&s.place==='church')return ['打开门','守住门口'];
   // 晚祷已过、伤者被转移：不再推玩家去查证一条已断的线。
   if(q.vespersMissed)return ['问孩子还知道什么','先安置孩子'];
   // 已报警：等警察来交接是明路，不再重复推报警。
   if(q.policeArrived)return ['陪孩子走过去交接','先把器材室的事讲清楚'];
   if(q.policeCalled&&!q.policeArrived)return ['告诉接线员孩子的情况','留下陪孩子等警察'];
   if(s.place!=='church')return ['我和 Saber 去教会',s.contract?'查看令咒':'答应契约'];
   if(!s.contract&&s.present.includes('saber'))return ['询问 Saber 的来历','答应契约'];
   return ['问神父为什么锁门','查看令咒'];
 }
 if(q.stage==='call')return ['接电话，问他在哪里','我和 Saber 去学校'];
 if(q.stage==='located')return ['把位置报给值班老师',schoolPlaces.has(s.place)?'去西楼梯接人':s.present.includes('saber')?'交给你，Saber 去接人':'我去学校接人'];
 if(q.atDoor)return ['开门接他出来','再跟他说两句话'];
 return schoolPlaces.has(s.place)?['去西楼梯接人','去教师办公室']:['去学校接人','问问搜寻进展'];
}
function schoolActions(s){
 const q=schoolThread(s);
 if(q.student){
   const opts=[...(q.followUp?[]:['lead']),...(childAlong(s,q)&&schoolPlaces.has(s.place)?['stay']:[])];
   // 孩子独自在暗处（器材室或操场）、Saber 在场：派她去接是明路。士郎已在器材室门外时开门是他的动作，不派她出门。
   if(!q.phoneClosed&&!q.withShirou&&q.student!=='saber'&&s.present.includes('saber')&&!q.fetching&&s.place!=='school_stairwell')opts.push('fetchChild');
   // 报警与向接线员补充信息是正式动作：孩子在身边才谈得上报警交接。
   if(childAlong(s,q)){
     if(!q.policeCalled)opts.push('callPolice');
     else if(q.policeCalled&&!q.policeArrived)opts.push('policeInfo');
     else if(q.policeArrived&&!q.handedOver)opts.push('handover');
   // 老师就在身边：当面托付是安置孩子的明路。
   if(s.people.school_duty_teacher&&s.people.school_duty_teacher.place===s.place&&!q.handedToTeacher)opts.push('entrust');
   // 上楼测魔力读数是凛提过的方案：玩家点头照办就是正式动作，真的上去测，不跳过。
   if(q.followUp&&schoolPlaces.has(s.place)&&s.people.rin?.place===s.place&&!q.surveyDone)opts.push('survey');
   }
   // 孩子已托付、老师还在楼梯口：玩家转头问那扇门，老师当面答。
   if(q.handedToTeacher&&q.teacherAtLanding&&s.people.school_duty_teacher?.place===s.place)opts.push('askDoor');
   return opts;
 }
 if(q.stage==='call')return ['locate'];
 const options=['report'];
 if(q.stage==='located'&&s.present.includes('saber')&&!schoolPlaces.has(s.place))options.push('delegate');
 // 老师搜寻无果、孩子还困着：派 Saber 去接始终是明路，不因已进入 searching 而消失。
 if(q.stage==='searching'&&s.present.includes('saber')&&!schoolPlaces.has(s.place))options.push('delegate');
 if(schoolPlaces.has(s.place))options.push('rescue');
 if(q.stage==='searching')options.push('check');
 return options;
}
function schoolCaption(s){
 const q=schoolThread(s);
 if(q.fetching&&!q.fetchDone)return q.childWhere==='yard'?'孩子独自在操场，电话通着。Saber 已动身去接他。':'孩子还困在器材室，'+(wireRemoved(s)?'门把上的铁丝已被拆下，门没锁了。':'门从外面拧死着。')+'Saber 已动身去接他。';
 if(q.student){
   // 假短信刚来、孩子还没出来：这一拍的事实只有短信和照片，孩子仍在器材室，不得写成已脱险。
   if(q.fakeSms&&!q.unverified)return q.childWarned?'孩子还在器材室里。拧门的人回来过，他记着你的提醒没出声，对方走了。电话通着。陌生号码的假短信和高处拍的照片还没人解释。':'孩子还在器材室里，'+(wireRemoved(s)?'门把上的铁丝已被拆下，门没锁了，但他不敢自己开。':'门从外面拧死着，')+'电话通着。陌生号码给你的手机发来假短信和高处拍的照片——有人在做局，短信孩子看不到。';
   if(q.policeArrived&&!q.handedOver)return '警察到了校门。孩子还攥着你的袖口，等你陪他走完交接。';
   // 老师找上楼梯口：末拍指向撤离，玩家知道下一步是跟他走。
   if(q.stairResolved&&s.place==='school_stairwell')return '值班老师找上了楼梯口，提出带你们撤到操场。孩子攥着你的袖口等你点头。';
   if(q.handedToTeacher&&s.place==='school_stairwell')return q.teacherAtLanding?'孩子自己先下楼去了操场。值班老师还在楼梯口，你可以问他那扇门的来历，也可以直接动身去教会。':'孩子跟着老师下楼去了操场。你腾出手了——纸条上的六点还在等。';
   if(q.archerGuard)return '孩子由 Archer 留在学校照看，安全。你腾出手了——纸条上的六点还在等。';
   if(childAlong(s,q))return '获救的孩子跟在你身边。';
   if(q.childWhere==='yard'&&q.unverified)return '孩子被人放在操场边上，独自在暗处，电话通着。带他出来的人没露面。';
   if(q.childWhere==='yard'&&q.followUp)return '孩子在学校操场，'+(q.student==='saber'?'Saber':'老师')+'照看着。纸条指向教会，晚祷六时。';
   if(q.childWhere==='yard')return '孩子在学校操场，由'+(q.student==='saber'?'Saber':'值班老师')+'照看，安全。他手里攥着那张纸条。';
   if(q.handedToTeacher)return '孩子已托付给值班老师，在操场等他家里人来。你腾出手了。';
   if(q.phoneClosed)return q.student==='saber'?'孩子由 Saber 在'+(places[s.people.saber?.place]||'学校')+'照看。':'孩子已由老师照看，电话挂断了。';
   if(q.unverified)return '孩子被人拧开门带出器材室，放在操场边上，那人走了。他独自在暗处，电话通着——带他出来的是谁，还没核实。';
   if(q.student==='saber')return '孩子由 Saber 在'+(places[s.people.saber?.place]||'学校')+'照看，电话还通着。';
   // 孩子是否在身边按事实写：亲自救下的才跟着走，电话那头的孩子还在原地。
   return q.followUp?'纸条指向教会。'+(q.withShirou?'孩子攥着你的袖口，跟在你身侧。':'电话还通着，孩子在那头等你的消息。'):'孩子脱险了，还攥着一张从门缝塞给他的纸条。';
 }
 if(q.stage==='call')return '学校有人求助，电话还通着。';
 if(q.stage==='located')return '定位到了西楼梯。学生身边没有老师。';
 if(q.response==='saber')return 'Saber 正赶去接人，孩子还在电话那头。';
 return '值班老师已开始搜寻。你可以跟进，也可以做自己的事。';
}
function schoolBeat(s,who,text){
 if(s.people[who])s.face=who;
 beat(s,who,text);
}
function notifySearch(s,q,source){
 q.stage='searching';q.response=source;q.started=s.worldTime;
 schoolBeat(s,'旁白',source==='shirou'?'值班老师在电话里重复了一遍：“西楼梯，器材室这侧。我现在上去。”':'手机里传来广播声。值班老师听见了拍门声，正在逐层找人。');
}
// 玩家最近的话里问过伤情或关人者：救援后的补充问答以此触发，不凭空插话。
function schoolAskedHurt(s){
 return (s.log||[]).slice(-4).some(b=>b.who==='shirou'&&/受伤|哪里疼|有没有伤|谁.{0,4}(?:关|锁)|是谁把/.test(b.text));
}
function resolveStudent(s,q,who){
 q.student=who;q.stage='resolved';
 // 士郎亲自到场：对暗号已单独一回合，这里只写开门、见到人、锁门痕迹。
 // 开门只发生在原地：孩子跟到楼道口就不再挪，位移交给玩家的移动指令，位置事实不来回跳。
 // 铁丝若已被同伴拆下（导演拍里凛拆了铁丝），不再拧一遍：门只是没锁的门。
 const wireGone=wireRemoved(s);
 const openLine=wireGone?'你握住门把，把门推开。':'你拧开最后半圈铁丝，拉开侧门。';
 const line=who==='shirou'?openLine+'一个穿校服的孩子抱着书包蹲在垫子后面，看见是你才敢站起来。他跟着你退到楼梯口，攥着你的袖口不肯松手，不敢再看那扇门。':
 q.response==='saber'?'手机里响起 Saber 的声音：“到了。门上的铁丝我拧开了，孩子在我身边。”她把电话交给孩子：“让他自己跟你报平安。”':
 q.response==='shirou'?'听筒里传来老师的喘气声：“门从外面拧了铁丝。孩子隔着门问了我一句暗号，答对了才敢让我拧。现在人没事，我带他到操场。”孩子抢过话筒，说了声谢谢。':
 // 默认线：老师搜寻无果，门还拧死着，孩子仍困在里面。陌生号码发来假报平安短信——做局冲的是士郎。
 '手机亮起一条回信：“老师找到我了。”发信的号码不是孩子那部手机。紧接着，一张操场的照片传了过来——拍摄的角度，比老师站的位置高得多。听筒里，孩子的呼吸还在门后，门没有开过。';
 schoolBeat(s,'旁白',line);
 // 纸条的来路要在救援现场交代：它从门缝塞进来，孩子一直攥着，不是后来凭空出现。
 // 士郎亲自救的，孩子当面掏纸；电话那头的救援，孩子隔着听筒说有这张纸。
 if(who==='shirou'){
   schoolBeat(s,'旁白','孩子从书包侧袋里摸出一张折过的纸：“刚才有人从门缝塞进来的。我一直攥着，没敢看背面。”');
 }else if(who==='teacher'||who==='saber'){
   schoolBeat(s,'旁白','孩子在听筒那头说：“有人从门缝塞给我一张纸……我一直攥着，没敢看背面。”');
 }
 // 老师救下的孩子留在操场由老师照看：位置是确定的事实，所有人都该知道。
 // 士郎报过位置、老师当面拧开门的，是核实过的救援；无人转告、只有陌生短信的才是存疑。
 if(who==='teacher'&&q.response==='shirou'){
   q.childWhere='yard';q.phoneClosed=true;
   if(!s.people.school_duty_teacher)s.people.school_duty_teacher={name:'值班老师',role:'teacher',place:'school_yard',status:'待命',emotion:'平静',motive:'照料',health:'正常',energy:'一般',affinity:0};
   else s.people.school_duty_teacher.place='school_yard';
 }
 // Saber 接到的孩子由她照看，带到操场亮处：电话收束，位置确定。
 if(who==='saber'){q.childWhere='yard';q.phoneClosed=true;}
 // 当面托付后孩子自己先下楼去操场，老师留在楼梯口交代：只有老师真的动身（离开学校/去操场）时才更新位置。
 // 玩家还在楼梯口问话时，老师在场，问话有人接。
 if(q.handedToTeacher&&s.people.school_duty_teacher&&!q.teacherAtLanding)s.people.school_duty_teacher.place='school_yard';
 // 亲自救下的孩子跟着士郎：他是在场的人，不是电话那头的声音。
 if(who==='shirou'){q.withShirou=true;q.lockWire='器材室的门是从外面用铁丝拧死的，拧痕很新——有人不想让他出来。';}
 // 玩家救完人问“伤没伤”“谁关的你”：孩子当场答他知道的两件事，答不了的明说没看见。
 // 证词与 testimony 一致：他从被关起就没见过人，不是随剧情需要定记忆。
 if(who==='shirou'&&!q.rescueQa&&schoolAskedHurt(s)){
   q.rescueQa=true;
   schoolBeat(s,'旁白','你问他有没有受伤，他摇头，把袖子撸起来给你看：“没破皮……就是腿蹲麻了。”你又问是谁把他关进来的，他攥紧书包带：“我没看见。听见有人拧门上的铁丝，然后就是脚步声走了……我不敢出声。”');
 }
 // 默认获救线里发信人不明是设计好的异常：入库为可追的线索，而不是无人再提的闲笔。
 // 短信发到士郎手机上，孩子看不到：做局的人冲的是士郎，不是孩子。旁白只陈述，不替玩家出主意。
 if(who==='teacher'&&q.response!=='shirou'&&q.response!=='saber'){
   q.phoneClosed=false;
   q.anomaly='报平安的短信来自陌生号码，发到士郎手机上，照片拍摄角度高于操场地面。谁发的、从哪拍的，还没有答案。';
   q.fakeSms=true;q.fakeSmsAt=s.worldTime;
   schoolBeat(s,'旁白','手机还通着，孩子压低的呼吸声没有断。那条短信只有你看得见。');
 }
 timedEvent(s,'studentSafe',s.place,[...s.present],line);
}
function schoolAction(old,text,proposed=null){
 const q=schoolThread(old);
 // 「先别出声」「不要挂电话」是对电话里孩子的安抚，不是拒绝求助；只拦玩家自己不去不接的说法。
 if(/如果|假如|不接电话|不救|不去学校|暂不(?:接|去|救)|先别(?:去|管|救)/.test(text))return null;
 let action=proposed;
 if(/(?:接|拿起|拿过|听听|听一下).{0,6}(?:电话|手机|听筒)|问.{0,8}(?:在哪|位置|几楼)|别挂|能听见/.test(text)&&q.stage==='call')action='locate';
 // 「告诉老师/让老师找」既可能是士郎转告，也可能是让孩子喊老师：只有第一人称的拨打/转告才算 report。
 if(q.stage!=='call'&&/(?:报给|联系|通知|转告|打给|求助|转发|告诉|拨给).{0,15}(?:老师|校方|学校保安)/.test(text)&&!/危险|险情/.test(text)&&
    !/你.{0,8}(?:告诉|喊|大声)|让老师.{0,6}(?:找|过来|一层|逐层)|孩子.{0,6}(?:告诉|喊)/.test(text))action='report';
 // 去器材室是移动指令，交给 travelOrder 落到西楼梯；到了门外再敲门/开门才是 rescue。
 const atStair=old.place==='school_stairwell';
 if(q.stage!=='call'&&schoolPlaces.has(old.place)&&!q.student&&
    (atStair?/敲门|敲三下|开门|拧开|拆开|拧.{0,4}铁丝|拉开|推开|接他|接人|救出|把门|暗号/:/西楼梯|器材室|接人|找.{0,3}孩子|带路|救.{0,4}学生/).test(text)&&!/在哪|为什么|怎么走|吗|？/.test(text))action='rescue';
 if(q.stage==='searching'&&/进展|找到了吗|搜寻情况/.test(text))action='check';
 if(!proposed&&q.stage!=='call'&&!q.student&&old.place!=='school_stairwell'&&old.present.includes('saber')&&/你去|你决定|交给你|你先走|(?:让|托付给|拜托|帮我去|帮我接).{0,12}(?:剑士|Saber)|(?:剑士|Saber).{0,10}(?:去接|去救|去找|去学校|帮我去)/i.test(text))action='delegate';
 // 孩子独自在暗处（器材室或操场）：派 Saber 去接是正式委派，她真的动身，不留在原地说话。
 // 士郎自己已站在器材室门外：开门是他的动作，不派 Saber 出门去接眼前的人。
 if(!proposed&&q.student&&!q.phoneClosed&&!childAlong(old,q)&&old.place!=='school_stairwell'&&old.present.includes('saber')&&
    /(?:让|派|请|托付给|拜托).{0,12}(?:剑士|Saber)|(?:剑士|Saber)[，, ]*(?:你)?(?:先)?(?:去|过去|出发|动身|接|找|看看|确认)/i.test(text)&&!/为什么|要不要|该不该|能不能|不去|别去/.test(text))action='fetchChild';
 // 孩子不在身边（操场由老师照看）时隔着电话问不到纸条：交给导演回应“去操场当面问”。
 // 士郎已在器材室门外：开门接人是 rescue，不再被当成隔电话追问纸条。
 // 孩子在身边时递笔让他写/画也是读纸条：同样走 lead，不退回电话那头。
 if(q.student&&!q.followUp&&/问.{0,10}孩子|纸条|还有谁|谁锁的门|写的什么|写了什么|写下来|画下来|用写的|递给他|找支笔|找笔|拿笔|笔递/.test(text)&&
    (childAlong(old,q)||old.place!=='school_stairwell')&&(q.childWhere!=='yard'||old.place==='school_yard'||/老师|念|转告|转述|电话/.test(text)||childAlong(old,q)))action='lead';
 // 留下等家人是明确的选择，不是顺嘴安抚：「我陪着你等警察」不算。
 // 「让 Archer 留下陪着他，我们去教会」是委派不是自己留下：话里有明确的出发安排就不触发 stay。
 if(q.student&&schoolPlaces.has(old.place)&&/留下陪|陪着?他等(?:家人|家里|父母|爸妈)|等他家人|等.{0,5}家人来|陪着?你?.{0,6}直到.{0,8}(?:家里人|家人|家里).{0,4}(?:来接|来)/.test(text)&&!/警察|报警|接线员/.test(text)&&
    !/(?:我们|我)(?:去|先去|这就去|马上去|赶去)|(?:让|请|能.{0,4}让).{0,8}(?:Archer|剑士|Saber|凛|老师).{0,10}(?:留下|陪着?|照看|看着)/i.test(text))action='stay';
 // 对电话里孩子的指令不得被吞成士郎自己的动作：
 // 「告诉老师你在几层」是让孩子喊老师，不是士郎拨值班电话；「你拍门喊老师」不是士郎去拧门。
 // 只有第一人称的拨打/转告（我打给老师、把位置报给老师）才算 report/rescue。
 if((action==='report'||action==='rescue')&&!proposed&&/你(?:要是能出声就|就|继续|再)?(?:拍门|喊|告诉|大声)|你.{0,6}(?:告诉|喊).{0,4}老师/.test(text)&&!/(?:我|我们)(?:现在|这就|马上)?(?:打|拨|打给|联系|报给|去拧|去开|过去)/.test(text))action=null;
 // 报警是安置孩子的明路：拨报警电话、向接线员补充信息都有正式回应。
 if(q.student&&!q.policeCalled&&/(?:报警|打(?:给)?110|拨110|报(?:个)?警)/.test(text))action='callPolice';
 if(q.student&&q.policeCalled&&!q.policeArrived&&/(?:接线员|警察|姓名|名字|年级|照实|不提|纸条的事)/.test(text)&&/告诉|说|报|讲|回答|问/.test(text))action='policeInfo';
 // 警察已到：把孩子交给他们是明确的收束动作，本章在此结束。
 if(q.student&&q.policeArrived&&!q.handedOver&&/(?:交接|交给(?:他们|警察)|陪(?:他|孩子)(?:走|过去)|送(?:他|孩子)(?:过去|上车)|跟警察走)/.test(text)&&!/不|别|先不/.test(text))action='handover';
 // 把孩子托付给老师：老师在场就当面接过，位置与通话状态随之收口；这是正式动作，不是物品转移。
 // 老师有姓氏（森老师）时同样成立：“你先跟森老师去操场”就是当面托付。
 if(q.student&&q.withShirou&&!q.handedToTeacher&&old.people.school_duty_teacher&&old.people.school_duty_teacher.place===old.place&&
    /交给|托付|拜托|跟着?.{0,2}老师|跟.{0,2}老师待|先跟.{0,2}老师|老师.{0,8}(?:照看|照顾|看着|陪|领|带)|(?:麻烦|请|让).{0,10}老师/.test(text)&&!/不交|别交|先不|不想交/.test(text))action='entrust';
 // 上楼测读数：玩家同意凛的方案（上去测几分钟）就照办，测完的结果入库，不被“之后去教会”吞成直接动身。
 if(!proposed&&q.followUp&&schoolPlaces.has(old.place)&&old.people.rin?.place===old.place&&!q.surveyDone&&
    /上去测|上楼测|上去.{0,4}测|测[一二两三]分钟|边走边测|测一圈|按你说的.{0,6}测/.test(text))action='survey';
 // 孩子托付后玩家转头问老师那扇门：老师还在楼梯口，当面答他知道的（铁丝、报校方、没亲眼见过拧门的人）。
 // 这是问话不是行动，答完老师才动身去操场追孩子。只答一次，再问由导演接。
 if(!proposed&&q.handedToTeacher&&q.teacherAtLanding&&old.people.school_duty_teacher?.place===old.place&&
    /老师|您/.test(text)&&/门|铁丝|拧|怎么回事|见过|什么情况/.test(text)&&/问|怎么回事|见过|吗|？|\?/.test(text))action='askDoor';
 const allowed=schoolActions(old);
 if(!allowed.includes(action))return null;
 const s=structuredClone(old),story=s.schoolStory??={...q},start=s.log.length;
 beat(s,'shirou',text);
 if(action==='lead'){
   story.followUp=true;
 // 证词入库：门没开，孩子没看见人；“神父带他走了”是塞纸条的人写在纸条上的话，不是目击。
 story.testimony=['门没有开过，孩子没有看见任何人，只听见脚步声','纸条是从门缝塞进来的，背面写着：冬木教会，晚祷六时；“神父带他走了”是纸条上的话，不是孩子亲眼所见'];
 // 老师在操场照看孩子时替他把纸条内容念给士郎听：不用隔着电话绕。
 // 孩子独自在操场、没有老师陪着（unverified）：直接隔着电话让孩子念，不凭空拨通老师的号码。
 // 孩子由 Saber 照看：她就在孩子身边，由她接电话念，不写成老师凭空出现。
 if(story.childWhere==='yard'&&!story.unverified&&story.student==='saber'&&s.place!=='school_yard'){
   schoolBeat(s,'旁白','你拨通 Saber 的号码，请她看看孩子攥着的那张纸。电话那头纸页展开的声响过后，她念给你听：“冬木教会，晚祷六时。神父带他走了。”她顿了顿，“背面就这些。孩子说，纸上叫他别出声。”');
 }else if(story.childWhere==='yard'&&!story.unverified&&s.place!=='school_yard'){
   schoolBeat(s,'旁白','你拨通值班老师的号码，请他看看孩子攥着的那张纸。电话那头纸页展开的声响过后，老师念给你听：“冬木教会，晚祷六时。神父带他走了。”他顿了顿，“背面就这些。孩子说，纸上叫他别出声。”');
 }else if(story.childWhere==='yard'&&!story.unverified&&s.place==='school_yard'){
   // 当面读纸：谁在孩子身边就由谁递纸，Saber 照看时不凭空换成老师。
   if(story.student==='saber'&&s.people.saber?.place==='school_yard'){
     schoolBeat(s,'saber','Saber 从孩子手里接过那张纸，展开，念给你听：“冬木教会，晚祷六时。神父带他走了。”她把纸递还给孩子，“背面就这些。正面是他自己画的操场。”');
   }else{
     schoolBeat(s,'school_duty_teacher','老师从孩子手里接过那张纸，展开，念给你听：“冬木教会，晚祷六时。神父带他走了。”他把纸递还给孩子，“背面就这些。正面是他自己画的操场。”');
   }
   schoolBeat(s,'旁白','孩子攥回纸条，抬头看你：“纸上说……叫我别出声。”');
 }else if(!childAlong(s,story)){
   // 孩子在电话那头：翻纸、念字都隔着听筒发生，不写成他站在面前递纸。
   if(/正面/.test(text)&&/背面/.test(text)){
     schoolBeat(s,'旁白','听筒里传来纸页翻动的窸窣声。孩子先小声说：“正面是我画的操场……”顿了顿，又翻过去，念出背面的字：“冬木教会，晚祷六时。神父带他走了。”他的声音发紧，“纸上还说，叫我别出声。”');
   }else if(/正面|先别.*背面|先看正面/.test(text)){
     schoolBeat(s,'旁白','听筒里传来纸页翻动的声音。孩子小声说：“正面是我自己画的操场，滑梯和秋千……背面是别人写的，我没敢看。”');
   }else{
     schoolBeat(s,'旁白','孩子隔着电话把纸翻过来，一字一字念给你听：“冬木教会，晚祷六时。神父带他走了。”他停了停，“纸上还说，叫我别出声。”');
   }
 }else if(/正面/.test(text)&&/背面/.test(text)){
   schoolBeat(s,'旁白','孩子把纸翻到正面：上面是他自己画的操场，歪歪扭扭的滑梯和秋千。“这是我画的……”他顿了顿，自己把纸翻了过去。背面是陌生的笔迹：冬木教会，晚祷六时。“纸上说，神父带他走了。叫我别出声。”');
   // 凛只补她看得出的东西，不替玩家下结论：“伤者”纸上没写，她不得凭空引入。
   if(s.people.rin?.place===s.place)schoolBeat(s,'rin','“‘神父带他走了’——这个‘他’不是你。”凛凑近看了一眼那行字，“写信的人让一个孩子别出声，又把另一个人的去向写给教会看。这纸是送信的，不是写给孩子的。‘他’是谁，纸上没写——我也想知道。”');
 }else if(/正面|先别.*背面|先看正面/.test(text)){
   schoolBeat(s,'旁白','孩子把纸翻到正面：上面是他自己画的操场，歪歪扭扭的滑梯和秋千。“这是我画的……背面是别人写的，我没敢看。”');
 }else{
   // 玩家说“给我看看”：纸在士郎手里，由玩家亲眼读，不借孩子的嘴转述。
   if(/给我看|给我吧|我看看|接过来|拿过来/.test(text)){
     schoolBeat(s,'旁白','孩子把纸递给你。正面是他自己画的操场，歪歪扭扭的滑梯和秋千。你翻到背面，是陌生的笔迹，一共两行：“冬木教会，晚祷六时。神父带他走了。”末尾还有一句小字：“别出声。”孩子攥着书包带看你：“我……我没敢看背面。上面写了什么？”');
   }else if(/写下来|画下来|用写的|递给他|找支笔|找笔|拿笔|笔递/.test(text)){
     // 玩家递笔让孩子写/画：孩子在身边，他照着做，不退回电话那头念纸。
     const nm=story.childName||'小雨';
     schoolBeat(s,'旁白',nm+'接过笔，把纸翻到正面，趴在书包上歪歪扭扭地写。他先写下“冬木教会，晚祷六时”，又写“神父带他走了”，最后补了一行小字：“别出声。”写完他把纸推到你面前，抬头看你，没出声。');
   }else{
     schoolBeat(s,'旁白','孩子读出纸条背面的字：冬木教会，晚祷六时。“纸上说，神父带他走了。叫我别出声。”');
   }
   // 凛只补她看得出的东西，不替玩家下结论：“伤者”纸上没写，她不得凭空引入。
   if(s.people.rin?.place===s.place)schoolBeat(s,'rin','“‘神父带他走了’——这个‘他’不是你。”凛指着那行字，“写信的人让一个孩子别出声，又把另一个人的去向写给教会看。这纸是送信的，不是写给孩子的。‘他’是谁，纸上没写——我也想知道。”');
 }
   timedEvent(s,'churchTestimony',s.place,[...s.present],'孩子转述伤者被带往教会');
 }
 if(action==='entrust'){
   // 当面交接：老师接过孩子，孩子先跟老师下楼去操场。老师本人还在楼梯口交代一句，玩家转头就能问他。
   story.handedToTeacher=true;story.withShirou=false;story.childWhere='yard';story.phoneClosed=true;
   story.teacherAtLanding=true;
   s.people.school_duty_teacher.place=old.place;
   // 孩子先下了楼，老师还在原地：在场名单保留老师，玩家下一句问话有人接。
   s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
   const cname=story.childName||'孩子';
   schoolBeat(s,'旁白','老师蹲下来，与孩子平视：“走，跟老师去操场，我给你家里打电话。”'+cname+'看了看你，见你点头，才慢慢松开攥着你袖口的手，把书包抱紧，自己往楼下走。走了两步，他回头看你一眼。老师直起身，没有立刻跟下去。');
   schoolBeat(s,'school_duty_teacher','“这边交给我。你去忙你的——三楼器材室那扇门，拧成那样不是学生闹着玩的，我会报给校方，你别一个人去碰它。”');
   timedEvent(s,'childEntrusted',s.place,[...s.present],'孩子当面托付给值班老师，自己先下楼去操场，老师留在楼梯口交代');
 }
 if(action==='askDoor'){
   // 老师还在楼梯口：当面答他知道的——铁丝是从外面拧的、没见过拧门的人、会报校方。答完才动身去操场追孩子。
   story.teacherAtLanding=false;story.doorAsked=true;
   schoolBeat(s,'school_duty_teacher','“我上来时门就是这样了，铁丝从外面拧死的，拧痕很新。我没见过拧门的人——逐层喊人喊到这层，才听见里面有人。”他看了眼那扇门，“我会报给校方，让他们查监控。你别一个人去碰它，里面的人出来了就好。”');
   schoolBeat(s,'旁白','他说完，朝楼下望了一眼——孩子已经走到操场边了。他冲你点点头，转身快步下了楼。楼梯口只剩你和那扇敞着的门。');
   s.people.school_duty_teacher.place='school_yard';
   s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
   timedEvent(s,'teacherDoorAnswer',s.place,[...s.present],'老师答了器材室门的来历，随后下楼去操场照看孩子');
 }
 if(action==='survey'){
   // 玩家点头照办的方案要真的执行：上楼、逐层读数、限时收手，结果入库。
   // “测完去教会”的后半程紧接着演：同回合真的动身抵达，玩家的整句决定都算数。
   story.surveyDone=true;
   const mins=(text.match(/测([一二两三1-9])分钟/)||[])[1];
   const budget=mins?({'一':1,'二':2,'两':2,'三':3}[mins]||Number(mins)||3):3;
   s.worldTime+=budget;
   schoolBeat(s,'旁白','你们上一层，凛举着手机沿走廊慢慢走。读数在楼梯口跳了一格，往上又高了一格——到三楼拐角，数字忽然回落。她停住，把屏幕转向你：“抽取的源头不在教室，在楼板下面。三楼这一段像被什么东西隔着，探针穿不透。”');
   schoolBeat(s,'rin','“'+budget+'分钟到了，就测到这里。再耗下去教会那边赶不上。源头在楼底下——这跟那孩子说的脚步声、跟器材室选在这栋楼，恐怕不是巧合。我记下了读数分布，源头的事今晚之后我来查。现在，去教会。”');
   timedEvent(s,'magicSurvey',s.place,[...s.present],'凛限时测完楼上读数：源头在楼板下方，探针穿不透');
   if(/(?:然后|再|测完|到点|之后|不管).{0,14}(?:去|赶|动身|出发).{0,4}(?:教会|教堂)|(?:直接|马上|立刻)(?:就)?去教会/.test(text)){
     const ids=['shirou',...['rin','archer'].filter(id=>s.present.includes(id))];
     relocate(s,ids,'church');
     s.worldTime+=4;
     schoolBeat(s,'旁白','你们从西楼梯下来，穿过空操场出了侧门。夜里的街道空得很，抄近路小跑了两三分钟——冬木教会的彩窗透着烛光，门廊下站着一个人影。');
     timedEvent(s,'surveyToChurch','church',ids,'测完读数后按约定赶到教会');
   }
 }
 if(action==='handover'){
   story.handedOver=true;s.ended=true;
   schoolBeat(s,'旁白','你牵着他走到校门。你把器材室的门被人从外面拧死的事照实讲了，警察记下来，说会派人查看。另一名警察蹲下来与孩子平视：“先跟我们回所里，帮你联系家里人，好不好？”孩子回头看你要答案。你点了头，他才松开你的袖口。');
   schoolBeat(s,'旁白','上车前，他把那张皱巴巴的纸条按进你手心：“背面……你自己看。”车门关上，巡逻车驶出了校门。');
   const missed=s.worldTime>=18*60&&!s.fired.includes('chapel-answer');
   if(missed&&story.rinToChurch){
     schoolBeat(s,'旁白','手机响了，是凛，背景里有晚祷散场的钟声：“我们来迟了。地下室的门开着，人已经转移。纸条这条线断了——但盯梢的车还在校门外那条路上，我记下了车牌。”');
   }else if(missed){
     schoolBeat(s,'旁白','手机震了一下。陌生号码发来一张照片：教堂地下室的门开着，里面空了。配着一行字：“晚祷结束了。他走了。”');
   }
   schoolBeat(s,'尾声','这一夜，你守住了一个孩子，把他交到能护住他的人手里。教会那扇门后的事'+(missed?'错过了，但盯梢的车牌攥在手里':'还没有答案')+'。本章结束。');
 }
 if(action==='stay'){
   s.ended=true;
   const missed=s.worldTime>=18*60&&!s.fired.includes('chapel-answer');
   const cname=story.childName||'孩子';
   // 结局兑现现场事实：老师就在身边时不再写他“找了过来”；玩家读过背面就不再演“你自己看”。
   const teacherHere=!!s.people.school_duty_teacher&&s.people.school_duty_teacher.place===s.place;
   // 老师已站在身边：留下是陪孩子走去办公室交接，不是原地干等；地点随之更新。六点过了就写代价，不写“还来得及”。
   const late=s.worldTime>=18*60;
   if(teacherHere&&late){
     // 迟到的代价当面发生：老师在场也听得到手机震动，线索中断有目击者。
     s.schoolStory.vespersMissed=true;story.vespersMissed=true;
     timedEvent(s,'vespersMissed',s.place,[...s.present],'晚祷已过，伤者被转移，纸条线索中断');
   }
     const escort=teacherHere?(late?'你点头留下，陪'+cname+'跟老师下楼。到了办公室，老师对着名册拨通了他家里的电话。手机在这时震了一下——陌生号码发来一张照片：教堂地下室的门开着，里面空了。配着一行字：“晚祷结束了。他走了。”':
     '你点头留下，陪'+cname+'跟老师下楼。到了办公室，老师对着名册拨通了他家里的电话，你把经过讲清楚，看他被大人围住，才松开袖口。'):
     q.childWhere==='yard'?'你走到操场，'+cname+'正坐在升旗台边。你在他旁边蹲下来：“我陪你等家里人来。”他点点头，攥着你袖口的手松了些。值班老师去办公室对名册打电话，你把经过讲了一遍，看他被大人围住，才退开半步。':
     '你留下陪他等。值班老师循着广播找了过来，你把经过讲清楚，看他跟着老师往校门口走。';
   if(teacherHere&&!story.handedToTeacher){relocate(s,['shirou'],'school_office');s.people.school_duty_teacher.place='school_office';}
   else if(!teacherHere&&story.childWhere==='yard'&&s.place!=='school_yard')relocate(s,['shirou'],'school_yard');
   // 托付过的孩子已在老师手里：留下是陪到家里人来，不再演一遍交接。
   const handover=story.handedToTeacher?'你陪'+cname+'在办公室等。老师对着名册拨通了他家里的电话，你听他把经过讲清楚，看他被大人围住，才松开一直攥着你袖口的手。':
     story.policeArrived?'警车停在校门口。你陪他走过去，把他的名字和年级又说了一遍，看警察蹲下来与他平视，才松开袖口。':
     story.policeCalled?'你陪他等到巡逻车进校门，把经过照实讲了，看他被扶上车才松手。':escort;
   // 孩子已经交出去或读过背面，就不再演“按进你手心”：纸条的去向以事实为准。
   const noteBeat=story.handedToTeacher?(story.followUp?'':'他走了两步，回头看你，把那张皱巴巴的纸条按进你手心：“背面……你自己看。”'):
     (story.followUp?'他攥着那张皱巴巴的纸条，回头看你：“六点的事……拜托了。”':'他走了两步，回头看你，把那张皱巴巴的纸条按进你手心：“背面……你自己看。”');
   schoolBeat(s,'旁白',handover+noteBeat);
   // 六点之约不能无声蒸发：留下是玩家的选择，代价或托付要在尾声里写明。
   const deadline=story.followUp?(missed?(teacherHere?'':'你们赶到教会时晚祷已经散了。地下室的门开着，里面空了。')+(story.rinToChurch?'凛在门口等你，脸色不好看：“人转移了。我们迟了一步。”':teacherHere?'那条“晚祷结束了”的短信，老师也看见了。他皱着眉记下号码，说会一并报警方。':'陌生号码发来最后一张照片，配着一行字：“晚祷结束了。他走了。”')+'这一夜，你守住了一个孩子，错过了一扇门。':
     '离晚祷还有 '+Math.max(0,18*60-s.worldTime)+' 分钟。'+cname+'交到了大人手里——冬木教会那扇门后的事，还来得及去查。这一夜守住了一个孩子；接下来的路，你自己选。'):
     '教会那头的线索还没人读过，留给了明天。';
   schoolBeat(s,'尾声','这一夜，你守着一个孩子等到他被安全接走。'+deadline+'本章结束。');
 }
 if(action==='callPolice'){
   story.policeCalled=true;story.policeAt=s.worldTime+8;
   schoolBeat(s,'旁白','你拨了报警电话，报上学校的位置：西楼梯器材室有个孩子被人从外面锁住，人已经救出来了，现在在操场。接线员记下地址，说巡逻车十分钟内到，请你留在原地，并问孩子的姓名和年级。');
   schoolBeat(s,'旁白','孩子听见“警察”两个字，肩膀缩了一下，往你身后靠了半步，小声问：“他们来了，会把我带去别的地方吗？”');
   timedEvent(s,'policeCalled',s.place,[...s.present],'士郎报警，巡逻车赶往学校');
 }
 if(action==='policeInfo'){
   // 玩家把孩子的信息报给接线员：孩子报过的名字优先用，没报过才当场问。
   if(!story.childName){
     const m=text.match(/(?:叫|名字是)\s*([\u4e00-\u9fa5]{1,4})/);
     story.childName=m&&!/什么|名字|哪/.test(m[1])?m[1]:'小雨';story.childGrade=story.childGrade||'四年级';
     schoolBeat(s,'旁白','你蹲下来问他。孩子盯着你的鞋尖看了一会儿，小声说：“我叫'+story.childName+'……'+story.childGrade+'。”你把名字和年级报给接线员。那头键盘响了几声：“记下了。车已经在路上，请陪他留在原地。”');
   }else{
     schoolBeat(s,'旁白','接线员核对了一遍登记的信息：“'+story.childName+'，'+(story.childGrade||'')+'，对吧？车已经在路上，请陪他留在原地。”');
   }
   if(/照实|拧|铁丝/.test(text))schoolBeat(s,'旁白','你把器材室的门被人从外面拧死的事照实讲了。接线员停了一拍：“这个情况我们记录在案，会派人查看那扇门。”');
   if(/不提|先不说|纸条/.test(text))schoolBeat(s,'旁白','纸条的事你没有提。它还在你手里，教会那头的六点越来越近。');
   timedEvent(s,'policeInfo',s.place,[...s.present],'接线员记下孩子姓名，巡逻车在路上');
 }
 if(action==='delegate'){
   // 门外的东西还在：Saber 改主意要有理由——孩子等不起，她引开它，而不是凭空推翻“门不能开”。
   // 门已开过就不再“拔开门闩”：门口那一团已斩散时，出门写它不在原处，不复活同一个威胁。
   // 老师是否已到门口按事实写：已到就不再借口“老师还没找到他”。
   const teacherNear=story.teacherHere||story.stage==='searching'&&story.response==='shirou';
   if(s.warehouseThreat?.active&&!s.warehouseThreat.slain){
     schoolBeat(s,'saber',teacherNear?'“老师到了门口，可门从外面拧死着，他一时拧不开，孩子在那头等不起。这扇门我本不想开——但它堵的是你出去的路，我把它引开，你守着门别动。”她拔开门闩，侧身闪出去。门外的东西扑了个空，撞在门框上，随即循着她的气味追向街口。':'“孩子在那头等不起，老师还没找到他。这扇门我本不想开——但它堵的是你出去的路，我把它引开，你守着门别动。”她拔开门闩，侧身闪出去。门外的东西扑了个空，撞在门框上，随即循着她的气味追向街口。');
     s.warehouseThreat.active=false;s.warehouseThreat.followed=true;s.warehouseThreat.target='saber';
   }else{
     schoolBeat(s,'saber',s.warehouseThreat?.slain?'“我去接他。你留着电话，别让他以为我们挂了。”门口那团东西已散，她跨过门槛上的湿痕出了门。':'“我去接他。你留着电话，别让他以为我们挂了。”她等到孩子又敲了一声才转身出门。');
     if(s.warehouseThreat?.active)s.warehouseThreat.active=false;
   }
   relocate(s,['saber'],'night_town');s.people.saber.status='行动';
   story.stage='searching';story.response='saber';story.started=s.worldTime;
   // 委派去接就是 fetchChild 的计时收口：她真的动身，到点接到孩子，不被老师的搜寻计时抢走。
   story.fetching=true;story.fetchAt=s.worldTime;story.fetchEta=schoolPlaces.has(s.place)?2:6;
   // 孩子被锁在器材室里，不会自己下楼梯：他贴着门听外面的动静，等老师或 Saber 来。
   schoolBeat(s,'旁白','街口的脚步声渐远。孩子听见你还在线，把手机贴得更紧，压着嗓子问：“姐姐走了……老师还没到。我贴着门听，外面有脚步声就告诉你。”');
 }
 if(action==='fetchChild'){
   // 孩子独自在暗处（器材室或操场）：Saber 真的动身去接，位置随之更新，不留在原地说话。
   story.fetching=true;story.fetchAt=s.worldTime;
   if(s.warehouseThreat?.active&&!s.warehouseThreat.slain){
     schoolBeat(s,'saber','“孩子等不起。这扇门我本不想开——但它堵的是你出去的路，我把它引开，你守着门别动。”她拔开门闩，侧身闪出去。门外的东西扑了个空，撞在门框上，随即循着她的气味追向街口。');
     s.warehouseThreat.active=false;s.warehouseThreat.followed=true;s.warehouseThreat.target='saber';
   }else{
     // 孩子还在器材室：问清的是门的位置，不是操场的灯。
     schoolBeat(s,'saber',story.childWhere==='yard'?'“我去接他。你留着电话，别让他以为我们挂了。”她向孩子问清灯的样子，转身出了门。':'“我去接他。你留着电话，别让他以为我们挂了。”她隔着听筒问清了器材室的位置，转身出了门。');
     if(s.warehouseThreat?.active)s.warehouseThreat.active=false;
   }
   // 从卫宫宅到学校有真实路程：两分钟到不了，找到孩子的时间按出发地定。
   story.fetchEta=schoolPlaces.has(s.place)?2:6;
   relocate(s,['saber'],schoolPlaces.has(s.place)?(story.childWhere==='yard'?'school_yard':'school_stairwell'):'night_town');s.people.saber.status='行动';
   schoolBeat(s,'旁白','脚步声渐远。孩子听见你还在线，呼吸声轻了一点：“姐姐……真的会来吗？”');
   timedEvent(s,'saberFetch',s.place,[...s.present],'Saber 动身去接独自被困的孩子');
 }
 if(action==='locate')locateStudent(s,story);
 if(action==='report'){
   if(story.stage==='searching')schoolBeat(s,'旁白','你拨通学校的值班电话，把位置报了过去。老师压低声音：“我在楼梯上。有消息马上回你。”');
   else notifySearch(s,story,'shirou');
 }
 if(action==='rescue'){
   // 还没到器材室门外：这句话当作带路，先真的走过去，不在校门口隔空救人。
   if(s.place!=='school_stairwell'){
     relocate(s,['shirou',...s.present.filter(id=>['rin','archer'].includes(id))],'school_stairwell');
     schoolBeat(s,'旁白','你循着电话里的敲击声穿过教学楼，在西楼梯最里侧找到那扇门——门上钉着“器材室”的牌子。'+(s.present.includes('rin')?'凛和 Archer 跟了上来。':'')+(story.response==='teacher'||story.stage==='searching'?'楼道另一头传来值班老师的脚步声，他也在往这边找。':''));
   }else if(s.people.rin?.place==='school_gate'&&s.people.archer?.place==='school_gate'){
     // 士郎先一步到了门外：查异常的凛和 Archer 循声跟上来，同伴的出现有交代。
     relocate(s,['rin','archer'],'school_stairwell');
     schoolBeat(s,'旁白','身后传来脚步声——凛和 Archer 从校门方向上来了。“楼里的魔力残余在这附近最浓。”凛压低声音，“就是这扇门？”');
   }
   // 第一步只到门外对暗号：门还锁着，孩子隔着门确认是你。开门接人是玩家的下一步。
   // 玩家已隔着门对过话、孩子认出了声音（导演拍里敲过门、报过名）：暗号已成立，直接续到开门。
   // 只认导演/交谈拍里出现的暗号回应；引擎自己上一拍的敲门记录不算（那是 atDoor 的职责）。
   const knockDone=(old.log||[]).slice(-12).some(b=>b.who==='旁白'&&!b.route&&/回敲|认出了你的节奏|听出了你的声音/.test(b.text));
   if(!story.atDoor&&!knockDone){
     story.atDoor=true;
     // 玩家说过不敲门、或已隔门报名对过话：不再替他敲一遍，暗号以声音相认。
     // “别再敲了”是对电话里孩子的叮嘱，不是玩家自己不敲；只认玩家自己的动作声明。
     const noKnock=/(?:我)?(?:先|就|这回)?不敲门|我(?:先|就)?不敲|隔着门|贴着门|隔门|我是卫宫/.test(text)||
       (old.log||[]).some(b=>b.who==='shirou'&&/我先不敲门|我不敲|我是卫宫|是我，卫宫|隔着门|贴着门/.test(b.text));
     if(noKnock){
       schoolBeat(s,'旁白','你没有敲门，贴着门板低声报了名字。门里静了一息，孩子的声音带着哭腔贴上门缝：“是刚才电话里的哥哥……门拧不开。”你摸到门鼻上缠死的铁丝，拧痕很新，是从外面拧的。');
     }else{
       // 玩家自己报了敲几下就照做：暗号是玩家定的，不是系统替他约的。
       const knock=(text.match(/敲([两二三四1-9])下/)||[])[1];
       const n=knock?({'两':2,'二':2,'三':3,'四':4}[knock]||Number(knock)||3):3;
       const cn={2:'两',3:'三',4:'四'}[n]||String(n);
       schoolBeat(s,'旁白','你在门外敲了'+cn+'下。门里静了一息，回敲'+cn+'下——电话那头的孩子认出了你的节奏。门缝里透出他的声音，带着哭腔：“是你吗？门……门拧不开。”你摸到门鼻上缠死的铁丝，拧痕很新，是从外面拧的。');
     }
     // 报名字、摸铁丝上一拍已写过就不再复读：这一拍只写拧的动作和门里的回应。铁丝已被拆下时不再拧。
     if(!story.voiced&&!wireRemoved(s)){
       schoolBeat(s,'旁白','你一边拧铁丝一边贴着门板说：“是我。再等一下，马上开。”孩子隔着门应了一声，呼吸声就贴在门缝后面。');
       story.voiced=true;
     }
     timedEvent(s,'doorKnock',s.place,[...s.present],'器材室门外对上暗号，铁丝拧开一半');
   }else{
     // 暗号已对上就不再重敲一遍：孩子认得你的声音。铁丝是否还在按现场事实写，不重拆一遍。
     story.atDoor=true;
     schoolBeat(s,'旁白',wireRemoved(s)?'门里的孩子听出了你的声音：“是刚才那个哥哥……我退开了，你开吧。”门把上的铁丝已经取下，门只是一扇没锁的门。':'门里的孩子听出了你的声音：“是刚才那个哥哥……我退开了，你开吧。”你摸到门鼻上剩下的半圈铁丝。');
     resolveStudent(s,story,'shirou');
     // 玩家同句问了孩子“有没有看见是谁弄的铁丝”：他答他知道的，不无声消失。
     if(/有没有看见|看见是谁|谁弄的|谁拧的|看到.{0,6}人/.test(text)){
       const nm=story.childName||'小雨';
       schoolBeat(s,'旁白',nm+'攥着你的袖口，想了想，摇头：“我没看见……我只听见铁丝响，然后就没有声音了。我不敢从门缝往外看。”他说完往你身后缩了缩。');
     }
   }
 }
 if(action==='check')schoolBeat(s,'旁白',story.response==='saber'?'听筒里传来 Saber 急促的脚步声：“我在路上。”':'老师在电话那头停下脚步：“听见里面有人了。你把电话留着。”');
 s.diary.push({start,at:s.log.length-1,text,place:s.place,result:s.log.at(-1).text,event:'西楼梯求援'});
 return s;
}
function locateStudent(s,q){
 q.stage='located';q.located=s.worldTime;
 schoolBeat(s,'旁白','“西楼梯。门上写着器材室。”电话那头的孩子屏住呼吸，又敲了三下。“你听到了吗？”');
}
function continueSchoolScene(s,old){
 if(s.ended)return;
 // 结界目击是玩家亲眼所见的一拍：学校线的推进不顶掉它，日记保留结界正文。
 const barrierSeen=s.sawBarrier&&!old.sawBarrier&&schoolPlaces.has(s.place)?s.log.at(-1):null;
 // 在场名单先按当前位置收口：上一拍有人被移出场景（如老师带孩子去操场）时，快照不能滞后。
 s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
 const q=s.schoolStory??={...schoolThread(old)};
 const entry=s.diary.at(-1);
 if(entry.event==='世界动态'&&s.searchParty.phase==='knocking')return;
 if(entry.event==='西楼梯求援'&&q.stage!=='searching'&&!q.atDoor&&!q.student)return;
 const end=s.log.length;
 if(q.stage==='call'){
   if(!old.schoolStory&&!old.log[0]?.text.includes('拍门声')){
     schoolBeat(s,'旁白','手机突然响了。学校里有个孩子被关在楼梯间，正在挨个拨打通讯录里的号码。');
   }
   if(s.present.includes('saber')){
     schoolBeat(s,'saber','Saber 按住剑鞘上嗡鸣的铜扣，凑近听筒。“还能听见我们吗？用手摸一摸，门边有没有牌子？”');
   }
   locateStudent(s,q);
 }else if(q.stage==='located'&&s.worldTime-q.located>=4){
   notifySearch(s,q,'teacher');
 }else if(q.stage==='searching'&&s.worldTime-q.started>=6){
   // Saber 已受委派去接孩子：救援由 fetchChild 的计时收口，老师不再抢先把孩子救走。
   if(q.fetching){/* 等 Saber 到点接人，见下方 fetchDone 计时 */}
   // 士郎已站在器材室门外：老师不能隔着玩家把孩子救走。老师上楼来到玩家身边，开门权在玩家。
   else if(s.place==='school_stairwell'&&q.response!=='saber'&&!q.atDoor){
     q.teacherHere=true;
     if(!s.people.school_duty_teacher)s.people.school_duty_teacher={name:'值班老师',role:'teacher',place:s.place,status:'行动',emotion:'警惕',motive:'援助',health:'正常',energy:'一般',affinity:0};
     else s.people.school_duty_teacher.place=s.place;
     if(!s.present.includes('school_duty_teacher'))s.present.push('school_duty_teacher');
     schoolBeat(s,'school_duty_teacher','“从外面拧死的？”他打着手电照见门鼻上的铁丝，脸色沉下来，压低声音：“先别硬拧。问清里面是不是只有他一个。你敲，我听着。”');
     timedEvent(s,'teacherArrived',s.place,[...s.present],'值班老师赶到器材室门外，与士郎会合');
   }else{
     // Saber 去接：她到校拧开门接到孩子，位置直接收口到操场，不在校门口悬一拍。
     if(q.response==='saber'){relocate(s,['saber'],'school_yard');s.people.saber.status='观察'}
     resolveStudent(s,q,q.response==='saber'?'saber':'teacher');
   }
 }else if(q.student&&q.followUp&&s.place==='church'&&s.present.includes('saber')&&!s.contract&&!q.churchOffered){
   // 到了教会、线索在手，Saber 主动提出契约：此刻需要她的剑，而不是在仓库里凭空问。
   q.churchOffered=true;
   schoolBeat(s,'saber','Saber 在教堂门前站定，压低声音：“门后若有失去从者的人，就会有盯着他的敌人。士郎，此刻我需要能出手的名分——你愿意与我缔结契约吗？”');
 }
 // 带着未断的电话抵达教会：收束由玩家的动作呈现，旁白不替士郎说话。
 // 陌生短信的警告在前：老师的声音接电话时，Saber 先核实，不默认来者可信。
 // 亲自救下的孩子在身边，不走电话交接：他跟着进了教会，由玩家决定怎么安置。
 if(q.student&&s.place==='church'&&old.place!=='church'&&!q.phoneClosed&&!q.unverified&&q.student!=='saber'){
   if(q.withShirou){
     q.phoneClosed=true;
     schoolBeat(s,'旁白','孩子攥着你的袖口跟进教堂，在长椅边停下，不肯坐。他看看神父，又看看地下室的门，往你身后缩了半步。');
     timedEvent(s,'childArrived',s.place,[...s.present],'获救的孩子跟着士郎进了教会');
   }else{
     q.phoneClosed=true;
     if(q.anomaly&&s.present.includes('saber')){
       schoolBeat(s,'saber','Saber 按住你拿手机的手，对听筒说：“报出孩子告诉过你的暗号。敲了几下？”那头静了两息，传来三下轻叩。她松开手：“是他。老师也在。”');
     }
     schoolBeat(s,'旁白','教堂门前，孩子在那头小声问：“到了吗？”老师的声音接了过来：“人交给我，你去忙。”电话挂断了。');
     timedEvent(s,'phoneClosed',s.place,[...s.present],'孩子在教会门前被托付给值班老师，电话挂断');
   }
 }
 // Saber 接到的孩子由她在学校照看：士郎到教会时她来电报平安。
 // 打电话是玩家的动作，引擎不替他拨：这通电话由 Saber 打过来，玩家只需接。
 if(q.student==='saber'&&s.place==='church'&&old.place!=='church'&&!q.saberCheckin){
   q.saberCheckin=true;
   schoolBeat(s,'旁白','手机响了，是 Saber。她在那头说：“孩子在我身边，'+(places[s.people.saber.place]||'学校')+'。你先办那边的事，这里我守着。”孩子在旁边小声说了句“谢谢哥哥”。');
   timedEvent(s,'childWithSaber',s.place,[...s.present],'孩子由 Saber 照看，士郎独自进教会');
 }
 // 获救存疑时抵达教会：电话不挂，孩子独自在操场，疑点留给玩家核实。
 if(q.student&&q.unverified&&s.place==='church'&&old.place!=='church'&&!q.unverifiedAtChurch){
   q.unverifiedAtChurch=true;
   schoolBeat(s,'旁白','教堂门前，你拨通孩子的号码。他接了，声音发颤：“我还在操场边上……我没看见老师。你什么时候来？”');
   if(s.present.includes('saber'))schoolBeat(s,'saber','Saber 按住你的手：“短信是陌生号码，孩子没见到老师。这通电话不能挂，也不能把他交给没核实的人。”');
   timedEvent(s,'childUnverified',s.place,[...s.present],'孩子独自在操场，老师未核实，电话保持通话');
 }
 // 孩子独自困在操场、士郎已到校内：Saber 主动请命去接，决定权在玩家，她不再原地出题。
 if(q.student&&q.unverified&&!q.fetching&&q.student!=='saber'&&schoolPlaces.has(s.place)&&s.present.includes('saber')&&!q.fetchOffered){
   q.fetchOffered=true;
   schoolBeat(s,'saber','Saber 按住剑鞘，侧身朝向操场：“他一个人在暗处，隔着电话问不出位置。我去接他——你留在这里，电话别挂。你点头，我就走。”');
   timedEvent(s,'fetchOffer',s.place,[...s.present],'Saber 主动提出去操场接孩子');
 }
 // 假短信之后隔两分钟，门那边有动静：门从外面被铁丝拧死，孩子推不开——转折是拧门的人回来，不是孩子凭空脱困。
 // 玩家提醒过别信：孩子没应声没拍门，拧门的人没得到回应走了；没提醒过：孩子拍了门，被人从外面拧开带走，去向存疑。
 // 士郎已站在器材室门外：拧门的人就在他眼前，不再隔着听筒演一遍“有人拧门”；门由玩家来开。
 // 同伴已把铁丝拆下：门没锁了，做局的人拧不动铁丝，这条转折不再触发。
 if(q.fakeSms&&!q.unverified&&!q.childWarned&&!q.fetchDone&&!q.fetching&&s.place!=='school_stairwell'&&!wireRemoved(s)&&s.worldTime-q.fakeSmsAt>=2){
   // 本回合的输入也算数：玩家刚说“别信”，孩子这一拍就记着，不等下一回合。
   const warned=/别信|别开门|别出去|别出声|别应|假的|不是老师|冒充/.test(entry.text||'')||(old.log||[]).some(b=>b.who==='shirou'&&/别信|别开门|别出去|别出声|别应|假的|不是老师|冒充/.test(b.text));
   if(warned){
     q.childWarned=true;
     schoolBeat(s,'旁白','听筒里传来铁丝被拧动的声音，一下，又一下——有人在外面拧门上的铁丝。孩子压着嗓子，气声几乎听不见：“有人拧门……我记着你说的，没出声，也没拍门。”拧动停了。脚步声在门外站了一会儿，走远了。');
     timedEvent(s,'childHeld',s.place,[...s.present],'拧门的人回来过，孩子记着士郎的提醒没有出声，对方走了');
   }else{
     q.unverified=true;q.childWhere='yard';
     schoolBeat(s,'旁白','听筒里传来铁丝被拧开的声响，接着是门轴转动。孩子的声音发颤：“门开了……有人拉我出去——”脚步声，衣料摩擦，然后他的声音又贴着话筒回来，压得极低：“他把我放在操场边上就走了……我没看见老师。你在哪儿？”');
     timedEvent(s,'childCameOut',s.place,[...s.present],'拧门的人回来把孩子带出器材室，去向不明，获救存疑');
   }
 }
 // Saber 去接孩子：按出发地算路程（校内两分钟，从卫宫宅出发六分钟），到点她真的找到他。
 // 救援发生在玩家听筒里：先演她拧铁丝、孩子开门的那几秒，再报平安——关键转折不跳过。
 if(q.fetching&&!q.fetchDone&&s.worldTime-q.fetchAt>=(q.fetchEta||2)){
   q.fetchDone=true;q.student='saber';q.phoneClosed=true;q.unverified=false;q.fakeSms=false;
   s.people.saber.place='school_yard';s.people.saber.status='观察';
   // 称呼跟着孩子已知的称呼走：他一路叫士郎“哥哥”，Saber 对他而言是“姐姐”。
   // 接到孩子的地点按他当时的处境写：操场灯杆下，或器材室门外。
   if(q.childWhere==='yard'){
     schoolBeat(s,'旁白','手机响了，是 Saber：“找到他了。灯杆底下，缩成一团。孩子在我身边，操场这边我守着。你先办那边的事。”电话那头传来孩子小声的一句“谢谢姐姐”，随后挂断了。');
   }else{
     // 孩子还困在器材室：玩家在线听着她拧铁丝、门开、孩子出来，这几秒不省略。
     schoolBeat(s,'旁白','听筒里传来 Saber 的声音，压得很低：“我到器材室门外了。孩子，往后退一点。”接着是铁丝被拧动的声音，一下，又一下——你数着，半圈，一圈。门轴转动，孩子的哭声一下子涌进听筒：“姐姐——”');
     schoolBeat(s,'saber','“门开了，孩子在我身边。”Saber 的声音稳下来，“我带他到操场亮处。你先办那边的事。”电话那头传来孩子小声的一句“谢谢姐姐”，随后挂断了。');
   }
   timedEvent(s,'childFetched','school_yard',['saber'],'Saber 找到孩子，孩子由她照看');
 }
 // 孩子的名字是具体事实：他在电话里报过的名字（如“我叫凑，三年级”）从正文里收进来，之后所有文本用同一个名字。
 if(!q.childName){
   for(const b of (s.log||[]).slice(-24)){
     const m=/我叫\s*([\u4e00-\u9fa5]{1,4})[，,、。…\s]*(?:(一|二|三|四|五|六)年级)?/.exec(b.text||'');
     if(m&&b.who!=='shirou'&&!/什么|名字吗|哪/.test(m[1])){
       q.childName=m[1];
       if(m[2])q.childGrade=m[2]+'年级';
       break;
     }
   }
 }
 // 本回合的输入也算数：玩家刚问“你叫什么名字”，孩子这一拍就答，不等下一回合。
 if(q.withShirou&&!q.childName&&(/叫什么|名字|几年级|哪个班/.test(entry.text||'')||(old.log||[]).slice(-3).some(b=>b.who==='shirou'&&/叫什么|名字|几年级|哪个班/.test(b.text)))){
   q.childName='小雨';q.childGrade='四年级';
   // 本回合导演已让孩子报过名字（正文里出现“小雨”）就不再重演一遍：名字只说一次。
   const already=(s.log||[]).slice(end).some(b=>/小雨/.test(b.text));
   if(!already){
     schoolBeat(s,'旁白','孩子攥着你的袖口，小声说：“我叫小雨……四年级二班。”他说完抬头看你，像是怕你记不住，又重复了一遍名字。');
     timedEvent(s,'childNamed',s.place,[...s.present],'孩子说出名字：小雨，四年级二班');
   }
 }
 // 孩子亲口埋的钩子只演一次：他提过“那时候”，之后 threadSummary 才允许角色引用这句话。
 if(q.withShirou&&q.childName&&!q.pastHook&&q.followUp&&s.place==='school_stairwell'){
   q.pastHook=true;
   schoolBeat(s,'旁白',(q.childName||'小雨')+'忽然低声说了一句：“跟那时候一样……先听见脚步声，没有人说话。”你问他那时候是什么时候，他摇头，把脸埋进你的袖子，不肯再说。');
   timedEvent(s,'childPastHook',s.place,[...s.present],'孩子提起“那时候”：以前也听过只有脚步声的逼近');
 }
 // 楼梯脚步是设计好的推进器：导演可以渲染逼近，但不得永远停在“又响了一下”。
 // 玩家每回合都在楼梯口：两回合内脚步逼到半层，第三回合值班老师露面，对峙必须有变化。
 if(s.place==='school_stairwell'&&q.withShirou&&!q.stairResolved){
   q.stairTurns=(q.stairTurns||0)+1;
   if(q.stairTurns===2){
     schoolBeat(s,'旁白','楼梯拐角的影子晃了一下——有人上到了半层平台，停住。手电的光圈压得很低，看不清脸。孩子把脸埋进你的袖子里。');
     timedEvent(s,'stairNear',s.place,[...s.present],'楼梯下的人逼近到半层');
   }else if(q.stairTurns>=3){
     q.stairResolved=true;
     // 导演若已让楼梯下的人露过面并报明身份，这里不再重演一遍“上来的是老师”：只补他此刻的新动作。
     // 查 s.log：本回合导演刚写的自报身份也算数，不只查上一回合。
     const shown=(s.log||[]).slice(-14).some(b=>(b.who==='旁白'||b.who==='school_duty_teacher')&&/值班.{0,2}老师|值班牌|工作牌|校职员/.test(b.text));
     // 导演若已把他写成谨慎、压光、不肯先报身份的人，露面必须是同一个人自己解释这份谨慎，
     // 不能上一拍还是可疑人影、下一拍变成松口气的熟脸——两段描写拼不成一个人。
     const wary=(s.log||[]).slice(-10).some(b=>(b.who==='旁白')&&/光圈压得很低|没有抬起来|不肯报|手很稳|看不清脸/.test(b.text));
     if(!s.people.school_duty_teacher)s.people.school_duty_teacher={name:'值班老师',role:'teacher',place:s.place,status:'行动',emotion:'警惕',motive:'援助',health:'正常',energy:'一般',affinity:0};
     else s.people.school_duty_teacher.place=s.place;
     if(!s.present.includes('school_duty_teacher'))s.present.push('school_duty_teacher');
     if(!shown&&wary){
       schoolBeat(s,'旁白','拐角下的人终于走上平台。他把手电别在胸前的口袋里，让光照着自己的脸——深色制服，挂着学校的值班牌。“值班老师，姓森。逐层喊人喊到这层，听见上面有人说话，才停了脚步。”他看了一眼被拧开的门鼻，眉头拧紧，“我先确认你们不是拧门的人。这楼里今天出了不该出的事，我不能不防。”');
     }else if(!shown)schoolBeat(s,'旁白','手电的光从楼梯拐角扫上来。上来的是值班老师，他逐层喊人喊到了这里。看清你们，他明显松了口气，随即压低声音：“孩子找到了就好。跟我走，楼道不能待，我带你们下楼。”');
     schoolBeat(s,'school_duty_teacher','“这扇门是谁拧的，我会报给校方。现在先离开这栋楼——广播里通知了，滞留学生一律撤到操场。”');
     timedEvent(s,'stairResolved',s.place,[...s.present],'值班老师循声找上楼梯口，带众人撤离');
   }
 }
 // 晚祷时限有后果：六点前赶到与迟到看到的是不同的局面。
 // 钟是警告信号不是晚祷开始：抵达时钟已响过，正文不再说“赶在钟响之前”。
 if(q.student&&q.followUp&&s.place==='church'&&old.place!=='church'&&!q.vespersNoted){
   q.vespersNoted=true;q.late=s.worldTime>=18*60;
   if(q.late){
     schoolBeat(s,'旁白','晚祷已经开始。教堂的门虚掩着，烛火燃了一半——你迟到了，神父等过你。');
     timedEvent(s,'vespersLate',s.place,[...s.present],'士郎迟到，晚祷已开始');
   }else{
     schoolBeat(s,'旁白','离晚祷还有'+(18*60-s.worldTime)+'分钟。教堂里烛火刚点上，神父还在等。警告的钟声已经响过，但晚祷还没开始。');
     timedEvent(s,'vespersOnTime',s.place,[...s.present],'士郎赶在晚祷前抵达');
   }
 }
 // 晚祷到点必须有可见的事发生：玩家已在教会、还没问出答案时，钟声响起、仪式开始，
 // 言峰要去祭坛前，逼玩家在仪式前拍板——倒计时不是永远悬着的数字。
 if(q.student&&q.followUp&&s.place==='church'&&s.worldTime>=18*60&&!s.fired.includes('chapel-answer')&&!q.vespersRang){
   q.vespersRang=true;
   schoolBeat(s,'旁白','钟楼的钟响了——不是两声警告，是绵长的一串。晚祷开始了。教堂深处传来椅凳挪动和压低的诵声，烛火被穿堂的风压得一矮。');
   schoolBeat(s,'kotomine','言峰看了一眼祭坛的方向，声音沉下来：“晚祷开始了，我得过去。门后的人等不到下一炷香——开不开门，你现在就得定。带他走，还是让他留在我的门后。”');
   timedEvent(s,'vespersRang',s.place,[...s.present],'晚祷钟响，仪式开始，言峰催促玩家拍板');
 }
 // 追出仓库的东西在玩家离开后第三回合现身：Saber 拦下它，威胁以可见的方式收场。
 if(s.warehouseThreat?.followed&&!s.warehouseThreat.dealt){
   s.warehouseThreat.leftAt??=s.worldTime;
   // 追 Saber 的东西由她在学校那边拦下：士郎不在场也能收到消息，威胁有可见收场。
   // 孩子是否已在她身边按事实写：她还在路上时不得先说“孩子在我身边”。
   if(s.worldTime-s.warehouseThreat.leftAt>=6&&s.warehouseThreat.target==='saber'&&s.people.saber.place!=='warehouse'){
     s.warehouseThreat.dealt=true;
     const childSafe=q.student==='saber'||q.fetchDone;
     schoolBeat(s,'旁白','手机里传来一声闷响，接着是 Saber 的声音，隔着听筒也听得清：“追我的东西拦下了。'+(childSafe?'孩子在我身边，安全。':'我还在去学校的路上，孩子那边你盯着电话。')+'你那边怎么样？”');
     timedEvent(s,'threatStopped',s.people.saber.place,['saber'],'Saber 在学校那边拦下追她的东西');
   }else if(s.worldTime-s.warehouseThreat.leftAt>=6&&s.people.saber?.place==='warehouse'&&!s.present.includes('saber')){
     // 士郎独自离开、Saber 留守：她守住了门，来电报平安。仓库线不能无声消失。
     s.warehouseThreat.dealt=true;
     // 撞门那一下玩家出门时已亲耳听过：来电只报处置结果，不重播“它撞进来了”。
     schoolBeat(s,'旁白',s.warehouseThreat.breachSeen?'手机响了，是 Saber：“你出门时那一下，是它撞开了门。我把它钉回了院墙根，一时半刻起不来。仓库我守着，你专心那边的事。”':'手机响了，是 Saber：“它撞进来了。我把它钉回了院墙根，一时半刻起不来。仓库我守着，你专心那边的事。”');
     timedEvent(s,'threatStopped','warehouse',['saber'],'Saber 在仓库拦下撞门的东西，来电报平安');
     // 它为什么撞这扇门、后窗谁钉的：Saber 收拾现场时给出她的判断，开局的伏笔有回响。
     s.warehouseThreat.nailsNoted=true;
     schoolBeat(s,'saber','电话那头她顿了顿，又补了一句：“后窗的钉子是从里面钉的，钉帽很新。这屋里先前住过谁，或者谁不想让屋里的东西出去——士郎，你父亲的事，恐怕不止一件。”');
     timedEvent(s,'nailsNoted','warehouse',['saber'],'Saber 发现后窗钉子从里面钉上，指向仓库先前关过东西');
   }else if(s.worldTime-s.warehouseThreat.leftAt>=6&&s.present.includes('saber')){
     s.warehouseThreat.dealt=true;
     schoolBeat(s,'saber','巷口的影子扑了出来。Saber 一步横到你身前，剑背把它砸回墙根：“走。它一时半刻爬不起来。”');
     timedEvent(s,'threatStopped',s.place,[...s.present],'Saber 拦下追来的东西');
   }
 }
 // 决定不去教会也有代价：六点过后伤者被转移，纸条线索以失败收束，而不是永远悬着。
 if(q.student&&q.followUp&&!s.fired.includes('chapel-answer')&&s.place!=='church'&&s.worldTime>=18*60&&!q.vespersMissed){
   q.vespersMissed=true;
   schoolBeat(s,'旁白','手机震了一下。陌生号码发来最后一张照片：教堂地下室的门开着，里面空了。配着一行字：“晚祷结束了。他走了。”之后再没有消息。');
   timedEvent(s,'vespersMissed',s.place,[...s.present],'晚祷已过，伤者被转移，纸条线索中断');
 }
 // 门口僵局有人打破：玩家在仓库犹豫超过四回合，局势升级。
 // 门口那一团已被斩散就不再演“它绕到巷子另一头”——升级是巷口传来新动静（后来赶到的另一团），不是同一团复活。
 if(s.place==='warehouse'&&q.student&&q.followUp&&!s.fired.includes('chapel-answer')&&!q.doorStalemate&&!q.doorBroken&&s.warehouseThreat?.active&&!s.warehouseThreat?.slain&&!s.warehouseThreat?.checkedQuiet){
   q.doorTurns=(q.doorTurns||0)+1;
   if(q.doorTurns>=4){
   q.doorStalemate=true;
   const deadline=q.followUp?'要赶六点，就得从它身边冲过去':'要出去救他，就得从它身边冲过去';
   schoolBeat(s,'旁白','门外的刮擦停了。门缝下的影子退开，窸窣声朝巷子另一头去了——它不再等。');
   if(s.present.includes('saber')){
     schoolBeat(s,'saber','Saber 按住门闩，回头看你：“它绕到巷子另一头了，正对着正门出去的路。后窗钉死了，没有别的出路。士郎，'+deadline+'——我开路，你贴着我走。再等，它合围，我们就被堵死在屋里。你定。”');
   }else{
     schoolBeat(s,'旁白','它绕到了正门出去的路上。后窗钉死，没有别的出路。'+deadline+'；再等，就被堵死在屋里。');
   }
     timedEvent(s,'doorStalemate',s.place,[...s.present],'门外的东西绕到正门路上，出路只剩冲出去');
   }
 }
 // 门口已清但玩家仍不动身：巷口传来新的动静——是后来赶到的另一团，与斩散的那团无关。威胁升级不重复。
 if(s.place==='warehouse'&&q.student&&q.followUp&&s.warehouseThreat?.slain&&!q.doorStalemate&&!s.fired.includes('chapel-answer')&&s.worldTime-(s.warehouseThreat.slainAt||0)>=6){
   q.doorStalemate=true;
   schoolBeat(s,'旁白','巷口那头传来木板被踩断的一声脆响。又一团黑影从暗处挤出来，比门口那团更大，贴着地面拖出一道湿痕，停在正门出去的路上。');
   if(s.present.includes('saber')){
     schoolBeat(s,'saber','“门口那团已经散了，这个是后来赶到的——它们不止一只。”Saber 的剑尖转向巷口，“后窗钉死，出路只有正门。我开路，你贴着我冲过去。再等，它把路封死。你定。”');
   }
   timedEvent(s,'doorStalemate',s.place,[...s.present],'巷口又来一团更大的黑影堵住正门路，与已斩散的那团无关');
 }
 // 警察按报警时说的时间抵达：世界自己推进，不等玩家再输入一次“等警察”。
 if(q.policeCalled&&!q.policeArrived&&s.worldTime>=(q.policeAt??Infinity)&&schoolPlaces.has(s.place)){
   q.policeArrived=true;
   schoolBeat(s,'旁白','校门方向传来轮胎压过砂砾的声音。一辆巡逻车停下了，两名警察朝操场走过来，其中一个朝你抬了抬手：“是你报的警？孩子在这儿吗？”');
   if(childAlong(s,q))schoolBeat(s,'旁白','孩子往你身后躲了半步，又停住——他想起你说过的话，没有跑。');
   timedEvent(s,'policeArrived',s.place,[...s.present],'巡逻车抵达学校，警察来接孩子');
 }
 // Archer 一直望着校门外：他看到的东西要在某一刻说出来，望风不能是永远的空镜头。
 if(s.place==='school_gate'&&q.student&&q.followUp&&s.people.archer?.place===s.place&&!q.archerSpoke&&(q.policeCalled||s.worldTime>=17*60+50)){
   q.archerSpoke=true;
   schoolBeat(s,'archer','Archer 忽然开口，声音不高：“街对面停了辆没熄火的黑色轿车。从你们出校门起就在，车里的人没下来过。”他顿了顿，“不是警察的车。要不要留意，你们定。”');
   timedEvent(s,'archerWatch',s.place,[...s.present],'Archer 发现校门外停着来历不明的车');
 }
 // 凛有立场就行动：警察已在路上、孩子有人陪，她自己提出替士郎去赴六点的约。
 if(s.place==='school_gate'&&q.student&&q.followUp&&q.policeCalled&&!q.rinToChurch&&!s.fired.includes('chapel-answer')&&s.present.includes('rin')&&s.worldTime<18*60&&!q.rinOffered){
   q.rinOffered=true;
   schoolBeat(s,'rin','凛看了一眼手表，忽然说：“警察来了他就有人管了。这样，我去教会——六点的约总得有人赴，纸条上的人不能白等。你留下陪他，交接完给我打电话。Archer，走了。”');
   timedEvent(s,'rinOffer',s.place,[...s.present],'凛提出替士郎去教会赴约');
 }
 // 玩家同意或时限逼近：她说到做到，真的动身，位置随之更新。
 if(q.rinOffered&&!q.rinToChurch&&s.present.includes('rin')&&(s.worldTime>=18*60-8||/你先去|你去吧|拜托你|交给你|替我去|就这么办|麻烦你|能不能先去|先去赴约/.test(entry.text||''))){
   q.rinToChurch=true;
   relocate(s,['rin','archer'],'church');s.people.rin.status=s.people.archer.status='行动';
   schoolBeat(s,'rin','凛把外套一拢：“好，教会见。有消息我打给你。”Archer 无声地跟上，两个人的身影很快消失在坡道那头。');
   timedEvent(s,'rinDeparted',s.place,['shirou'],'凛和 Archer 动身去教会赴约');
 }
 // 玩家当面托付孩子是明确动作：老师接过，不再等下一句更标准的措辞。
 // 导演回合里说了“交给老师/跟老师待”而 schoolAction 没接住时，这里兜住语义——不是加兜底，是动作只此一处收口。
 if(q.withShirou&&!q.handedToTeacher&&s.people.school_duty_teacher?.place===s.place&&
    /交给老师|交给你了?.{0,4}老师|托付给老师|先跟.{0,2}老师|跟着?.{0,2}老师待|手.{0,6}交给老师|把.{0,4}(?:他|小雨|孩子).{0,6}交(?:给|到).{0,6}老师/.test(entry.text||'')){
   q.handedToTeacher=true;q.withShirou=false;q.childWhere='yard';q.phoneClosed=true;
   q.teacherAtLanding=true;
   s.people.school_duty_teacher.place=s.place;
   s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
   const cname=q.childName||'孩子';
   schoolBeat(s,'旁白','老师蹲下来，与孩子平视：“走，跟老师去操场，我给你家里打电话。”'+cname+'看了看你，见你点头，才慢慢松开攥着你袖口的手，把书包抱紧，自己往楼下走。走了两步，他回头看你一眼。老师直起身，没有立刻跟下去。');
   schoolBeat(s,'school_duty_teacher','“这边交给我。你去忙你的——三楼器材室那扇门，拧成那样不是学生闹着玩的，我会报给校方，你别一个人去碰它。”');
   timedEvent(s,'childEntrusted',s.place,[...s.present],'孩子当面托付给值班老师，自己先下楼去操场，老师留在楼梯口交代');
 }
 if(s.log.length!==end){
   entry.at=s.log.length-1;
   // 原地交谈的 result 保留人物对玩家问题的回答。
   if(entry.event!=='原地交谈')entry.result=s.log.at(-1).text;
 }
 // 玩家从门缝亲眼确认过门外没有东西（导演已演出只有铁皮、水桶、空院子）：这个观察算数，
 // 记入威胁状态，之后的旁白和提示不得再写“门外的动静还在”——否则玩家会以为自己的查看没发生。
 if(s.place==='warehouse'&&s.warehouseThreat&&!s.warehouseThreat.checkedQuiet&&
    (s.log||[]).slice(end).some(b=>b.who==='旁白'&&/没有任何东西在动|门外现在没有别人|没有东西在盯着|只有铁皮|铁皮和一只空水桶/.test(b.text))){
   s.warehouseThreat.checkedQuiet=true;
 }
 // 结界目击这一拍优先：学校线的后续照常推进，但玩家看到的最后一句仍是结界正文。
 if(barrierSeen){entry.at=barrierSeen.tick;entry.result=barrierSeen.text;}
 // 本回合有人换了地方或新人物入场：在场名单按最终位置收口，末拍快照与状态一致。
 s.present=Object.keys(s.people).filter(id=>s.people[id].place===s.place);
 if(s.present.length&&!s.present.includes(s.face))s.face=s.present.find(id=>id!=='shirou')||s.face;
 if(JSON.stringify(s.log.at(-1).graph.people)!==JSON.stringify(s.people)||
    JSON.stringify(s.log.at(-1).graph.present)!==JSON.stringify(s.present))s.log.at(-1).graph=graphView(s);
}
