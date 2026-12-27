/* 事件只存一次；物品、余额和人物记忆都可以按阅读到的拍数重建。 */
const shopGoods=[
 {key:'lamp',name:'油灯',price:30,stock:2},
 {key:'notebook',name:'笔记本',price:12,stock:3}
];
function recordWorldEvent(s,kind,tick,fields){
 const event={id:kind+'-'+tick,kind,tick,place:s.log[tick].place,...fields};
 const ledger=s.worldEvents??=[];
 if(!ledger.some(e=>e.id===event.id))ledger.push(event);
 return event;
}
function inventoryAt(s,tick=Infinity){
 let money=100;
 const items=[],stock=Object.fromEntries(shopGoods.map(g=>[g.key,g.stock]));
 for(const e of s.worldEvents||[]){
   if(e.tick>tick)continue;
   if(e.kind==='purchase'){
     money-=e.price;stock[e.product]--;
     items.push({id:e.item,name:e.label,product:e.product,owner:e.buyer,holder:e.buyer,place:null,lit:false});
   }else if(e.kind==='photo'){
     items.push({id:e.item,product:'photo',name:e.label,owner:e.owner,holder:e.owner,place:null,photographer:e.photographer,subjects:e.subjects});
   }else if(e.kind==='discover'){
     items.push({id:e.item,product:e.product,name:e.label,owner:e.owner,holder:null,place:e.place,value:e.value});
   }else if(e.kind==='transfer'){
     const item=items.find(x=>x.id===e.item);
     if(item)Object.assign(item,{owner:e.owner,holder:e.holder,place:e.holder?null:e.place});
   }else if(e.kind==='light'){
     const item=items.find(x=>x.id===e.item);
     if(item)item.lit=true;
   }
 }
 const graph=Number.isFinite(tick)?s.log[Math.min(tick,s.log.length-1)]?.graph:s;
 for(const item of items)if(item.holder)item.place=graph?.people?.[item.holder]?.place??null;
 return {money,items:items.filter(x=>x.holder==='shirou'),worldItems:items,stock};
}
const memoryTopics=[['身世','家人','父亲','养父','收养','小时候','童年'],['买','购买','成交','商店','付钱','付款']];
function memoryScore(e,text){
 const content=e.content||e.label||'';
 const pairs=new Set();
 for(let i=1;i<text.length;i++)pairs.add(text.slice(i-1,i+1));
 let score=[...pairs].filter(k=>content.includes(k)).length;
 for(const words of memoryTopics){
   if(words.some(w=>text.includes(w))&&words.some(w=>content.includes(w)))score+=2;
 }
 return score;
}
function memoriesFor(s,who,text,tick=Infinity){
 return [...(s.worldEvents||[]),...(s.timeline||[])].filter(e=>e.tick<=tick&&e.witnesses?.includes(who))
   .map(event=>({event,score:memoryScore(event,text)}))
   .sort((a,b)=>b.score-a.score||b.event.tick-a.event.tick).slice(0,6).map(x=>x.event);
}
function recordSpeech(s,start){
 const entry=s.diary.at(-1),spoken=['支线交谈','原地交谈'].includes(entry.event);
 for(let i=start;i<s.log.length;i++){
   const b=s.log[i];
   if(!Object.hasOwn(s.people,b.who)||(b.kind&&b.kind!=='dialogue'))continue;
   if(i===start&&!spoken&&!/告诉|对.{0,12}说|自我介绍|收养|我的身世/.test(b.text))continue;
   if(i===start&&(/^(?:我想|我要|我去|请|让|派)/.test(b.text)&&!/[说讲诉]/.test(b.text)))continue;
   if(b.graph.present.length<2)continue;
   let witnesses=[...b.graph.present];
   if(/悄悄|耳语|低声对|只告诉/.test(b.text)){
     const target=witnesses.find(id=>id!==b.who&&b.text.toLowerCase().includes(personName(s,id).toLowerCase()));
     witnesses=target?[b.who,target]:[b.who];
   }
   recordWorldEvent(s,'speech',i,{speaker:b.who,content:b.text,witnesses});
 }
}
function tradeTurn(old,raw,proposal=null){
 const text=raw.trim(),offer=old.shopOffer;
 if(!text||text.length>500||old.ended||isReportedAction(text)&&!/多少钱|售价|价格/.test(text))return null;
 const goods=shopGoods.find(g=>proposal?g.key===proposal:text.includes(g.name));
 if(old.place!=='shopping_street'&&travelOrder(old,text))return null;
 const confirm=/^(?:好的[，, ]*)?(?:成交|确认购买|付款|付钱|就买它)[。！! ]*$/.test(text);
 const cancel=/^(?:取消|不买了|算了)[。！! ]*$/.test(text);
 const light=/^(?:我(?:要|想)?)?(?:点亮|点燃|点着).*(?:灯)/.test(text);
 const buying=goods&&(proposal||/买|售价|多少钱|价格/.test(text))&&!/不买|没买|如果|假如/.test(text);
 const browse=old.place==='shopping_street'&&/^(?:逛商店|查看商品|看看商品|有什么卖的)[？?。]?$/.test(text);
 if(!buying&&!browse&&!light&&!(offer&&(confirm||cancel)))return null;
 const s=structuredClone(old),start=s.log.length,inv=inventoryAt(s);
 beat(s,'shirou',text);
 let line,change=null;
 if(light){
   const lamp=inv.items.findLast(x=>x.product==='lamp'&&!x.lit);
   line=lamp?'你点亮了油灯。':inv.items.some(x=>x.product==='lamp')?'你的油灯已经亮着。':'你还没有油灯。';
   if(lamp)change={kind:'light',item:lamp.id,label:lamp.name};
 }else if(s.place!=='shopping_street'){
   line='这里没有商店。商店街的柜台可以办理交易。';delete s.shopOffer;
 }else if(cancel){delete s.shopOffer;line='你放弃了这次交易。';
 }else if(browse){line='柜台上标着价格：'+shopGoods.map(g=>g.name+' '+g.price+' 元（余 '+inv.stock[g.key]+'）').join('、')+'。';
 }else{
   const g=confirm?shopGoods.find(g=>g.key===offer.product):goods;
   if(!g||inv.stock[g.key]<=0||inv.money<g.price){
     line=!g?'这份报价已失效。':inv.stock[g.key]<=0?'这件商品已经售罄。':'你的余额不足。';delete s.shopOffer;
   }else if(confirm){
     change={kind:'purchase',seller:'street_shop',buyer:'shirou',product:g.key,label:g.name,
       price:g.price,item:g.key+'-'+s.log.length};
     line='你付了 '+g.price+' 元，收下'+g.name+'。余额 '+(inv.money-g.price)+' 元。';delete s.shopOffer;
   }else{
     s.shopOffer={product:g.key};line=g.name+'售价 '+g.price+' 元。回复「成交」付款，或「取消」。';
   }
 }
 beat(s,'旁白',line);
 if(change){const {kind,...fields}=change;recordWorldEvent(s,kind,s.log.length-1,{...fields,witnesses:[...s.present]})}
 s.diary.push({start,at:s.log.length-1,text,place:s.place,result:line,event:'物品'});
 return s;
}

const sceneFinds={
 rin_house:{id:'rin-drawer-gem',product:'gem',name:'红宝石',owner:'rin',where:'书桌抽屉'},
 night_town:{id:'street-purse',product:'purse',name:'零钱袋',owner:null,value:80,where:'路灯旁'}
};
const transferNames={pickup:'拾取',drop:'放下',give:'赠送',steal:'偷取'};

function isReportedAction(text){
 return /我不|请勿|别捡|别拿|别偷|别送|听说|听闻|说过|我说过|告诉|转述|我说|我对.{1,12}说|我刚(?:刚)?|我曾经|昨天|之前|刚才|曾经|我已经|如果|假如|能不能|能否|可以.{0,12}吗|[?？]|并没|没有|不想|不要|别把|不(?:去)?(?:偷|捡|拣|拾|拿|送|丢|扔)/.test(text);
}
function itemIntent(text,place){
 if(isReportedAction(text)||/^(?:我(?:们)?|请)?(?:去|前往|回到)/.test(text))return null;
 // 电话/听筒是通话道具不是世界物品：拿起电话说话、挂电话都不走物品判定。
 if(/电话|听筒|手机/.test(text)&&!/捡起电话|偷.*手机|把手机(?:交给|递给|送给)/.test(text))return null;
 // 开门、推门、拆铁丝是剧情动作，不是物品转移：交给学校线/导演处理。
 if(/开门|推开|拉开门|门把|拧.{0,4}铁丝|拆.{0,4}铁丝|把门/.test(text))return null;
 if(/搜寻|搜索|搜查|翻找|检查|查看|翻开|打开/.test(text)&&
    (/抽屉|地面|路边|街道|街头|房间|书桌|钱袋|宝石/.test(text)||
     (sceneFinds[place]&&/^(?:我)?(?:搜寻|搜索|搜查|翻找)(?:这里|周围)?[。！]?$/.test(text))))return 'search';
 if(/偷(?:取|走|一|这|那|块|颗|宝|钱)|偷拿|窃取/.test(text))return 'steal';
 if(/捡|拣|拾取|拾起|拿起/.test(text))return 'pickup';
 if(/丢弃|丢掉|丢下|丢在|扔掉|扔在|扔下|放下|放在地上|放到地上/.test(text))return 'drop';
 if(/赠送|赠予|送给|交给|递给|还给/.test(text)){
   // 把孩子托付给大人不是物品转移：交给学校线处理，物品判定不吞这句话。
   if(/孩子|小孩|学生|他|她/.test(text)&&/老师|警察|校方|家人/.test(text))return null;
   return 'give';
 }
 return null;
}
function itemMatches(item,text){
 if(text.includes(item.id)||text.includes(item.name))return true;
 if(item.product==='purse')return /钱|元|现金/.test(text);
 if(item.product==='gem')return /宝石/.test(text);
 return item.product==='lamp'&&text.includes('灯');
}
function itemRecipient(s,text){
 const recipient=text.split(/送给|赠送给?|赠予|交给|递给|还给/).at(-1).trim();
 const scenePerson=s.present.find(id=>s.people[id]?.role&&
   (recipient.startsWith(personName(s,id))||
    (s.people[id].role==='teacher'&&recipient.startsWith('老师'))||
    (s.people[id].role==='passerby'&&recipient.startsWith('路人'))));
 if(scenePerson)return scenePerson;
 const target=text.match(/(?:送给|赠送给?|赠予|交给|递给|还给)\s*(Saber|剑士|远坂凛|凛|言峰绮礼|神父|Lancer|枪兵)/i);
 if(!target)return null;
 return {saber:'saber',剑士:'saber',远坂凛:'rin',凛:'rin',言峰绮礼:'kotomine',神父:'kotomine',lancer:'lancer',枪兵:'lancer'}[target[1].toLowerCase()];
}
function availableItems(s){
 return inventoryAt(s).worldItems.filter(x=>x.holder==='shirou'||(!x.holder&&x.place===s.place));
}
function resolveTransfer(s,action,item,target){
 if(!Object.hasOwn(transferNames,action))return {line:'无法执行这种物品转移。'};
 if(!item)return {line:'这里没有符合描述、可以操作的物品。'};
 let holder=item.holder,owner=item.owner;
 if(action==='pickup'||action==='steal'){
   if(holder||item.place!==s.place)return {line:'你无法从这里拿到它。'};
   if(action==='steal'&&(!owner||owner==='shirou'))return {line:'这件物品可以直接拾取。'};
   if(action==='pickup'&&owner&&owner!=='shirou')return {line:'这是'+personName(s,owner)+'的物品。要拿走它，需要明确选择偷取。'};
   holder='shirou';owner??='shirou';
 }else{
   if(holder!=='shirou')return {line:'这件物品不在你手中。'};
   if(action==='give'&&(!target||target==='shirou'||!s.present.includes(target)))return {line:'请指定一位在场的收件人。'};
   if(action==='give'&&owner!=='shirou'&&target!==owner)return {line:'你可以把它归还原主，但不能把别人的所有物赠给第三人。'};
   holder=action==='give'?target:null;
   if(action==='give')owner=target;
 }
 const witnesses=action==='steal'?s.present.filter(who=>who==='shirou'||s.people[who].status==='观察'):s.present.slice();
 const line=action==='give'?'你把'+item.name+'交给了'+personName(s,target)+'。':'你'+transferNames[action]+'了'+item.name+'。';
 return {line:line+(item.value?'袋内有 '+item.value+' 元。':''),
   change:{kind:'transfer',action,item:item.id,label:item.name,actor:'shirou',owner,holder,witnesses}};
}
function worldItemTurn(old,text,proposal=null){
 if(!text.trim()||text.length>500||old.ended)return null;
 const action=proposal?.action||itemIntent(text,old.place);
 if(!action||isReportedAction(text))return null;
 if(!proposal&&action==='give'&&/录音|线索|位置|消息|求救信号/.test(text)&&!availableItems(old).some(item=>itemMatches(item,text)))return null;
 const s=structuredClone(old),start=s.log.length;
 beat(s,'shirou',text);
 let line,change;
 if(action==='search'){
   const scene=sceneFinds[s.place];
   const wrongSite=(/抽屉|书桌/.test(text)&&s.place!=='rin_house')||
     (/路灯|街道|路边/.test(text)&&s.place!=='night_town');
   const find=wrongSite?null:scene;
   const known=availableItems(s).filter(x=>!x.holder);
   if(find&&!inventoryAt(s).worldItems.some(x=>x.id===find.id)){
     line='你在'+find.where+'发现了'+find.name+'。';
     change={kind:'discover',item:find.id,product:find.product,label:find.name,owner:find.owner,value:find.value,witnesses:[...s.present]};
   }else line=known.length?'这里可以看到'+known.map(x=>x.name).join('、')+'。':'搜寻结束，没有发现新的物品。';
 }else{
   const matches=availableItems(s).filter(x=>proposal?x.id===proposal.item:itemMatches(x,text))
     .filter(x=>['drop','give'].includes(action)?x.holder==='shirou':!x.holder);
   const specific=matches.find(x=>text.includes(x.id));
   if(specific)({line,change}=resolveTransfer(s,action,specific,proposal?.target||itemRecipient(s,text)));
   else if(matches.length>1)line='请指定物品编号：'+matches.map(x=>x.name+' '+x.id).join('、');
   else ({line,change}=resolveTransfer(s,action,matches[0],proposal?.target||itemRecipient(s,text)));
 }
 beat(s,'旁白',line);
 if(change){const {kind,...fields}=change;recordWorldEvent(s,kind,s.log.length-1,fields)}
 s.diary.push({start,at:s.log.length-1,text,place:s.place,result:line,event:'物品'});
 return s;
}
