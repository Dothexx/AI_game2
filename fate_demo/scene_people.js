/* 场景定义可遇到谁；人物第一次出现才写入存档。 */
const encounterRoles={
 passerby:{id:'shopping_photographer',name:'商店街路人',place:'shopping_street',role:'passerby'},
 teacher:{id:'school_duty_teacher',name:'值班老师',place:'school_office',role:'teacher'}
};

function encounterIntent(s,text){
 if(/如果|假如|要是|听说|昨天|刚刚已经|不要|别让|不想|不打算/.test(text))return null;
 const teacher=/老师|教师|教员/.test(text);
 const passerby=/路人|行人|过路人|掌镜|帮忙的人|拍照的人/.test(text);
 if(teacher&&/记得|谁说|谁告诉|警告过/.test(text))return 'recall';
 if(teacher&&/告诉|提醒|警告|报告|示警|告知|通知|对.{0,12}说/.test(text)&&/危险|不安全|出事|险情/.test(text))return 'warn';
 if(/谢谢|感谢|道谢/.test(text)&&(passerby||s.photoSession))return 'thank';
 if(/摆好|准备好了|按下快门|现在拍|拍吧|可以拍了/.test(text)&&(s.photoSession||passerby))return 'take';
 if(/拍照|拍张照|拍一张|合照|合影|掌镜/.test(text)&&(passerby||/请|帮|找人|让人/.test(text)))return 'request';
 if(/找|寻找|找寻/.test(text)&&(teacher||passerby))return teacher?'findTeacher':'findPasserby';
 return null;
}
function encounterTurn(old,text,proposal=null){
 if(!text.trim()||text.length>500||old.ended||travelOrder(old,text))return null;
 let action=proposal||encounterIntent(old,text);
 const allowed=['warn','recall','thank','take','request','findTeacher','findPasserby'];
 if(!allowed.includes(action)){
   // 老师在场且玩家正经向他问事：也交给人物互动按内容接话，不落进泛用寒暄。
   // 话是对孩子说的（问孩子名字、安抚孩子）不算问老师：交回导演，让孩子自己开口。
   const q0=schoolThread(old),t=old.people.school_duty_teacher;
   if(q0&&t&&t.place===old.place&&/老师/.test(text)&&!/问孩子|跟孩子|对孩子|孩子：|问他|问他名字/.test(text)&&/您吗|是你吗|是不是你|记进|手册|联系|家里|班主任|名册|不见|失踪|没来|缺勤|神父|教会|六点|晚祷|纸条|下楼|撤到|操场/.test(text)&&!/如果|假如|听说|昨天|不想|不要/.test(text))action='findTeacher';
   else return null;
 }
 if(/如果|假如|听说|不要|不想|昨天/.test(text)&&!['warn','recall','thank','take','request','findTeacher','findPasserby'].includes(proposal))return null;
 const role=['warn','recall','findTeacher'].includes(action)?encounterRoles.teacher:encounterRoles.passerby;
 const s=structuredClone(old),start=s.log.length;
 beat(s,'shirou',text);
 function say(who,line,kind=null,fields={}){
   beat(s,who,line);
   if(kind)recordWorldEvent(s,kind,s.log.length-1,{...fields,witnesses:fields.witnesses||[...s.present]});
 }
 const person=s.people[role.id];
 if((person?.place??role.place)!==s.place){
   // 人不在场时不吞掉这句话：交回 null，让导演按玩家本意回应（比如对电话里的孩子说话）。
   return null;
 }else if(!person&&['thank','take','recall'].includes(action)){
   say('旁白','你还没有在这里遇到过这个人。');
 }else{
   if(!person){
     s.people[role.id]={name:role.name,role:role.role,place:s.place,status:'待命',emotion:'平静',
       motive:'等待',health:'正常',energy:'一般',affinity:0};
     s.present.push(role.id);
     say('旁白','你见到了'+role.name+'。','encounter',{person:role.id,label:role.name});
   }
   const id=role.id;
   if(action==='warn'){
     const privateTalk=/只告诉|耳语|悄悄|低声/.test(text);
     const witnesses=privateTalk?['shirou',id]:[...s.present];
     say('旁白','你向'+role.name+'说明了自己的担忧。','speech',{speaker:'shirou',listener:id,content:text,inputTick:start,witnesses});
     // 按士郎对这位老师说过几次危险来推进态度：初问核实、再问起疑、三问松口带路。
     const reports=(s.worldEvents||[]).filter(e=>e.kind==='speech'&&e.listener===id&&e.speaker==='shirou'&&/危险|不安全|出事|险情/.test(e.content)).length;
     if(reports<=1)say(id,'我听到了。你亲眼见到了什么？我需要先核实。');
     else if(reports===2)say(id,'你已经说了两遍。人在哪个位置？说准了，我才好判断怎么处理。');
     else{
       say(id,'好，我跟你去看。你们跟在后面，不许靠近我说危险的地方。');
       s.people[id].status='行动';s.people[id].motive='掩护';
     }
   }else if(action==='recall'){
     const warning=(s.worldEvents||[]).findLast(e=>e.kind==='speech'&&e.listener===id&&e.speaker==='shirou');
     say(id,warning?'你当时告诉我：“'+warning.content+'”我还在核实。':'我还没有听你说过这样的事。');
   }else if(action==='request'){
     say('旁白','你请'+role.name+'帮忙拍照。','photoRequest',{actor:'shirou',person:id});
     const companions=['saber','rin'].filter(who=>text.toLowerCase().includes(names[who].toLowerCase())||
       (who==='rin'&&text.includes('凛'))||(who==='saber'&&text.includes('剑士')));
     delete s.photoSession;
     if(/偷拍|趁.{0,10}不注意/.test(text)){
       say(id,'偷拍就算了。如果大家愿意合照，我可以帮忙。','photoDecline',{person:id});
     }else if(companions.some(who=>!s.present.includes(who))){
       say(id,'你说的同伴还不在这里，等人到齐再拍吧。','photoDecline',{person:id});
     }else{
       say(id,'可以。我用手机拍，你们站好后告诉我。','photoConsent',{person:id});
       const subjects=['shirou',...s.present.filter(who=>['saber','rin'].includes(who)&&
         (companions.includes(who)||/我们|合照|合影/.test(text)))];
       s.photoSession={person:id,place:s.place,subjects};
     }
   }else if(action==='take'){
     const session=s.photoSession;
     if(!session||session.person!==id||session.place!==s.place||!session.subjects.every(x=>s.present.includes(x))){
       say('旁白','还没有可以完成的拍照约定。');
     }else{
       const tick=s.log.length;
       say('旁白',role.name+'按下快门，把照片传给士郎。','photo',{
         photographer:id,subjects:session.subjects,item:'photo-'+tick,label:'街头照片',owner:'shirou'});
       delete s.photoSession;
     }
   }else if(action==='thank'){
     say(id,(s.worldEvents||[]).some(e=>e.kind==='photo'&&e.photographer===id)?'不用客气，照片收好。':'不客气。');
   }else if(action==='findTeacher'||action==='findPasserby'){
     // 已在场又正经问事：按内容接话，不再用见面寒暄吞掉玩家的问题。老师的答案都是他职权内能给的。
     const q=s.schoolStory??={...schoolThread(old)};
     if(role.role==='teacher'&&/您吗|是你吗|是你|是不是你|刚才.{0,10}(?:人|男人|问)/.test(text)){
       say(id,q.stairResolved?'“平台上停住的人是我。我逐层找人，听见这边有动静，先听清再靠近。这扇门是谁拧的，我也要弄明白——你们没拧，那就还有别人碰过它。”':'“我一直在楼道里逐层找人，没上过你们那层的平台。你看见的人不是我——他什么样，站在哪，说给我听。”');
     }else if(role.role==='teacher'&&/认识|是谁家|谁家|哪家的|家里人|家里|有人.{0,6}找|名字|几年级|哪个班|名册/.test(text)){
     // 老师对这孩子知道多少要正面回答：认识与否、来龙去脉，是他职权内的事实。说过的不再原句复读。
   if(q.rosterDone)say(id,'“名册对过了，家里也在联系。孩子这边我盯着。你手头的线索——纸条指向教会、晚祷六时——那才是等你的事，这边不用你分心。”');
   else{
     // 孩子还没报过名字：名册无从对起，不得先说“对过了”。
     if(q.childName){
       q.rosterDone=true;
       say(id,q.handedToTeacher?'“我认识，'+q.childName+'，四年级二班。他家里我已经联系上了，人在操场等我。你要去忙教会的事就去，这边我看着。”':
         '“'+q.childName+'，四年级二班，我对过名册了。家里正在联系。他攥着的那张纸我会记进手册报给校方——你先顾你要紧的事。”');
     }else{
       say(id,'“脸熟，是哪个班的还得对名册。他家里我这就联系。你们先跟我到操场，人到了安全地方，名字年级一样样问清楚。”');
     }
     }
   }else if(role.role==='teacher'&&/记进|手册|记下|记录|联系.{0,6}家|班主任|名册/.test(text)){
       if(!q.noteLogged){
         q.noteLogged=true;
         say(id,'“好，我把纸条上的话一字不落记进手册，‘神父’和‘六点’都在内。孩子的班主任和家里，我对名册逐个打。在那之前，这孩子不离开大人视线。”');
       }else say(id,'“记下了，同学，你别急。联络在走，孩子这边我看着。你还有别的事，就趁现在说。”');
     }else if(role.role==='teacher'&&/不见|失踪|没来|缺勤|联系不上|少了/.test(text)){
       say(id,'“缺勤名单在办公室，我手上没有，也没接到哪个班报失踪。要查谁没来，得对名册——我带你去办公室查，比在楼梯上猜快。”');
     }else if(role.role==='teacher'&&/神父|教会|六点|晚祷|纸条/.test(text)){
       say(id,'“纸条的事我听清了。一个校外的人借孩子递话，这不正常，我会报给校方。但今晚我只负责楼里的学生——教会那头，得你们自己去核实。”');
     }else if(role.role==='teacher'&&/下楼|撤|操场|离开这栋楼/.test(text)){
       // 玩家让孩子跟老师走：这就是当面托付，交给学校动作收口（孩子去操场、老师离场），不吞成一句寒暄。
       if(q.student&&q.withShirou&&!q.handedToTeacher&&/(?:他|小雨|孩子|你)?(?:先)?跟.{0,2}老师(?:去|走|待)|交给老师/.test(text))return null;
       say(id,'“对，跟我走。西楼梯下去就是操场侧门，孩子跟紧你。到了操场再清点人数。”');
     }else say(id,'你好，有什么事吗？');
   }else say(id,'你好，有什么事吗？');
 }
 s.diary.push({start,at:s.log.length-1,text,place:s.place,result:s.log.at(-1).text,event:'人物互动'});
 return s;
}
