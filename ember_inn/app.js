const $=id=>document.getElementById(id);
let state,selected,dossier,tab='柜台',busy=false,pulse=null,chosen=false;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const chip=(t,label)=>'<button data-command="'+esc(t)+'">'+esc(label??t)+'</button>';
const chips=ts=>'<div class="chips">'+ts.map(t=>chip(t)).join('')+'</div>';
const tile=(k,v)=>'<div class="tile"><b>'+esc(k)+'</b><div>'+esc(v)+'</div></div>';
const row=(k,v)=>'<div class="row"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>';
const portrait=p=>'<img alt="'+esc(p.role)+'立绘" src="/art/face'+Number(p.face)+'.webp">';
// 唯一收件人判定：记事本里翻阅的在店客人就是说话对象，显示与发送都走这里，避免两处不一致
function currentTarget(){
 const file=tab==='记事本'&&dossier?state.people.find(x=>x.id===dossier):null;
 if(file&&file.status==='在店')return file.id;
 return selected;
}
function draw(statusExtra){
 const s=state;if(!s)return;
 const here=s.people.filter(p=>p.status==='在店');
 // 账本、日期、标签页、回执每次都渲染；店里没人也不整页停刷
 $('day').textContent='霜月 · 第 '+s.day+' 日';
 $('openingLine').textContent=s.exposure?'昨夜的见闻已经传开。有人好奇你真正的来历。':'你是村里的酒馆掌柜兼公会长。至今，没有客人见识过你的真正实力。';
 const season=Math.floor((s.day-1)/10)+1;
 $('ledger').innerHTML='<div class="sum">'+s.gold+' <small>银</small></div>'
  +tile('本季目标','第 '+(season*10)+' 日季账缴房租 '+(40+10*(season-1)+(s.debt||0))+' 银'+(s.debt?'（含欠账 '+s.debt+'）':'')+'；第 30 日结算结局。'+(s.day===30?'今日打烊后出结局。':''))
  +row('今日剩余行动',(s.actionLimit-s.actionsUsed)+' / '+s.actionLimit+'（查询打烊免费）')+row('今日已接待',s.shown.length+' / 3（含打听）')+row('今日公示位',s.published+' / 2')+row('驮队今日收购',(s.soldToday||0)+' / 10')+row('实力暴露',s.exposure+(s.exposure?' · 当事人要价提高，三日无人闹事，每次出手计 2 分':''))+row('柜台风波',s.event?'待处理':s.peaceUntil>s.day?'震慑中，至第 '+(s.peaceUntil-1)+' 日':'平静')+'<h3>库房</h3>'+Object.entries({...s.stock,...s.assets}).map(([k,v])=>row(k,v)).join('');
 const witness=s.log.filter(l=>l[1]==='大厅见闻' && l[0]===s.day).at(-1);
 $('hallNews').textContent=witness?'大厅动态 · '+witness[2]:'';
 $('hallNews').title=witness?witness[2]:'';
 $('receipt').textContent=s.lastReceipt||'';
 $('status').textContent=(s.castMode||'')+' · '+(s.dialogMode||'营业中')+' · 已存档'+(statusExtra?' · '+statusExtra:'');
 document.querySelectorAll('[data-tab]').forEach(b=>{const on=b.dataset.tab===tab;b.classList.toggle('active',on);b.setAttribute('aria-selected',on?'true':'false')});
 // 选中对象失效时不静默换人：提示离开柜台，等玩家重新点名
 let p=here.find(x=>x.id===selected);
 if(!p){
  if(chosen&&selected){$('status').textContent+=' · 原客人已离开柜台，请重新点名';}
  p=here[0];if(p&&!chosen){selected=p.id;chosen=true;}else if(!p){selected=null;}
 }
 const known=s.people.filter(x=>x.staff||x.memory?.length||x.socialMemory?.length||x.trust!==0||x.bond!=='初识'||x.status==='失踪'||x.status==='罹难'||x.objective?.steps?.length);
 const file=tab==='记事本'&&dossier?s.people.find(x=>x.id===dossier):null;
 const q=file||p;
 $('counterGuest').src='/art/face'+(q?q.face:0)+'.webp';
 const trustMark=x=>x.bond!=='初识'?x.bond:(x.trust>0?'信赖+'+x.trust:(x.trust<0?'信赖'+x.trust:''));
 $('people').innerHTML=here.length?here.map(x=>'<button class="guest '+(x.id===selected&&tab!=='记事本'?'active':'')+'" data-person="'+esc(x.id)+'">'+portrait(x)+'<div>'+esc(x.name)+(trustMark(x)?'<i class="bond">'+esc(trustMark(x))+'</i>':'')+'<span>'+esc(x.role)+(x.hurtUntil>s.day?' · 负伤':'')+'</span></div></button>').join(''):'<p class="empty">店里暂无客人。打烊结算后会有新旅客到店。</p>';
 $('profile').innerHTML=q?portrait(q)+'<div><small>'+esc(q.role)+' · '+esc(q.temper||'')+'</small><h2>'+esc(q.name)+'</h2><p>'+esc(q.goal)+'</p><span class="sub">'+esc(q.status)+' · '+esc(q.bond)+' · 信赖 '+q.trust+' · Lv.'+q.level+' · '+esc(q.gear)+(q.status==='在店'?' · 今日耐心 '+q.patience:'')+' · '+(q.status==='在店'?(q.until?'停留至第 '+(q.until-1)+' 日':'长期留驻'):q.status==='出勤'?'执行委托中':q.status==='失踪'?'音讯全无':q.status==='罹难'?'已列入讣闻':'已离村')+'</span></div>':'<div><h2>柜台空闲</h2><p>暂无在店客人，可翻阅记事本或查看日志。</p></div>';
 let out='';
 if(tab==='柜台'){
  if(!p){out=tile('柜台','店里暂无客人。可点「打烊结算」进入次日，或翻阅记事本。');}
  else{
   if(s.event)out+=tile('柜台风波',s.event.text)+chips(['居中调解','亲自出手震住双方']);
   out+=tile(p.name+' · 最近交谈',p.memory.at(-1)?.[1]||('话题：'+p.topic+'。'))
     +'<div class="chips">'+chip('你为什么这么在意'+p.topic+'？','你为什么这么在意'+(p.topic.length>12?p.topic.slice(0,12)+'…':p.topic)+'？')+(p.bond==='初识'?chip('结为朋友'):'')+'</div>';
   if(p.mark)out+=tile('你注意到',p.mark);
   out+=chips(['打听桌边传闻','私下打听桌边传闻',...(p.visitor==='stranger'?['低声询问来历']:[])]);
   if(p.socialMemory?.length)out+=tile('桌边近况',p.socialMemory.at(-1));
   out+=chips(['请你喝杯麦酒','请你喝碗菌汤',...(s.assets['蜜烤菌菇']?['送你一份蜜烤菌菇']:[]),...(s.assets['香料炖汤']?['送你一份香料炖汤']:[])]);
   if(p.objective?.steps?.length)out+=tile('个人事务',p.objective.steps.map(step=>(step.done?'已办 · ':step.mode==='external'?'需外援 · ':step.mode==='inventory'?'需库存 · ':'待办 · ')+step.task).join('；'));
   if(p.detail)out+=tile('人物手记',p.detail);
   if(p.goods)out+=tile('随身待售',p.goods+' · 开价 '+p.ask+' 银（驮队回收 6 银；买下是照顾生意，信赖+1）')+chips(['出'+p.ask+'银买'+p.goods]);
   if(['朋友','师徒','爱人'].includes(p.bond)&&s.intel?.length)out+=tile('交情差事','交情到了，可以托'+p.name+'替你跑一趟情报地点，不占公示位，每日一次。')
     +'<div class="chips">'+s.intel.slice(0,3).map(r=>chip('托'+p.name+'跑一趟'+r.place,'托'+p.name+'跑一趟'+r.place)).join('')+'</div>';
  }
 }else if(tab==='经营'){
  const quotes=Object.entries(s.suppliers).map(([name,price])=>[name,price+' 银','—']);
  for(const [name,price] of Object.entries(s.wholesale)){
   const parts=s.recipes[name];
   const cost=parts?parts.map(raw=>raw+' '+s.suppliers[raw]).join(' + ')+' = '+parts.reduce((n,raw)=>n+s.suppliers[raw],0)+' 银':'—';
   quotes.push([name,cost,price+' 银']);
  }
  out+='<div class="tile"><b>铜锤的供货与收购单</b><table class="quotes"><thead><tr><th>货品</th><th>进价或原料成本</th><th>驮队收购</th></tr></thead><tbody>'
    +quotes.map(cells=>'<tr>'+cells.map(cell=>'<td>'+esc(cell)+'</td>').join('')+'</tr>').join('')+'</tbody></table><div>招牌菜批发每份比原料成本少 1 银，适合打烊前清仓。留到打烊可按菜单价零售，卖不完的当晚倒掉。驮队每日限收 10 份。</div></div>' +chips(['采购5份麦芽','采购3份菌菇','采购3份干粮','采购1份蹄铁','采购2份蜂蜜','采购2份香料','采购2份盐']);
  out+=tile('今日菜单','麦酒 '+s.prices['麦酒']+' 银 · 菌汤 '+s.prices['菌汤']+' 银。打烊时按价格与客流结算。')+chips(['麦酒定价6银','菌汤定价8银']);
  const recipes=s.recipes;
  // 招牌菜价签明码：没定过价的按默认价卖，玩家不用猜"今晚这份卖几银"
  out+=tile('招牌菜','双原料现做，打烊时按成品出售，也是请客送礼的好选择。'+Object.entries(recipes).map(([dish,raws])=>dish+'（'+raws.join('+')+'）价签 '+(s.prices[dish]??s.defaultDishPrice)+' 银'+(s.prices[dish]?'':'（默认）')+(s.assets[dish]?' 已备 '+s.assets[dish]+' 份':'')).join('；'))
    +chips(['做2份蜜烤菌菇','做2份香料炖汤','做2份盐渍干粮','蜜烤菌菇定价13银','香料炖汤定价14银','盐渍干粮定价10银']);
  const sellable=Object.entries(s.assets).filter(([k,v])=>v>0&&k!=='麦酒'&&k!=='菌汤');
  if(sellable.length)out+=tile('库房出手','驮队按批发价收招牌菜与物件（与菜单价无关），每日限 10 份；招牌菜批发低于原料成本，是清仓出口，想赚钱留到打烊零售。酒汤只留给打烊时的客人。')
    +'<div class="chips">'+sellable.map(([k,v])=>chip('卖出1份'+k,'卖出1份'+(k.length>14?k.slice(0,14)+'…':k)+'（存'+v+'）')).join('')+'</div>';
 }else if(tab==='公会'){
  out+=chips(['查看新情报','承接公会来函']);
  for(const e of s.notebook||[])out+=tile(e.place+' · '+e.status,e.text+'。口述人：'+e.heard.join('、')+'；独立来源 '+e.sources.length+'。'+(e.finding||''))+(e.status==='待查'?chips(['查证传闻 '+e.id]):'');
  for(const r of s.intel)out+=tile(r.place,r.text)+chips(['悬赏12银，去'+r.place+r.task]);
  for(const j of s.jobs.slice().reverse()){
    const team=(j.party||[j.worker]).map(id=>s.people.find(x=>x.id===id)?.name).filter(Boolean).join('、');
    const term=j.state==='出勤'?'预计第 '+j.due+' 日回村 · 截止第 '+(j.deadline||j.due)+' 日':j.state==='招募中'||j.state==='已约定'?'截止第 '+(j.deadline||j.due)+' 日':'';
    out+=tile(j.state+' · '+j.reward+' 银',j.task+' '+team+(term?' · '+term:'')+' '+(j.result||''));
    if(j.state==='招募中'&&!j.party&&s.jobs.filter(k=>k.place===j.place&&['招募中','已约定'].includes(k.state)).length===1&&p&&!p.staff&&!p.visitor)
      out+='<div class="chips"><button data-command="邀请'+esc(p.name)+'接取'+esc(j.task)+'">邀请 '+esc(p.name)+' 接取此单</button></div>';
  }
 }else if(tab==='记事本'){
  const groups=[['在店',known.filter(x=>x.status==='在店')],['出勤',known.filter(x=>x.status==='出勤')],['失踪',known.filter(x=>x.status==='失踪')],['离村',known.filter(x=>x.status==='离村')],['讣闻',known.filter(x=>x.status==='罹难')]];
  for(const [label,list] of groups){
    if(!list.length)continue;
    out+='<h3 class="bookGroup">'+esc(label)+' · '+list.length+'</h3><div class="chips">'
      +list.map(x=>'<button class="'+(file&&x.id===file.id?'active':'')+'" data-dossier="'+esc(x.id)+'">'+esc(x.name)+(x.bond!=='初识'?'（'+esc(x.bond)+'）':'')+'</button>').join('')+'</div>';
  }
  if(file){
    out+=tile('档案',file.role+' · '+file.temper+' · '+file.bond+' · 信赖 '+file.trust+' · Lv.'+file.level+'。来意：'+file.goal);
    if(file.detail)out+=tile('人物手记',file.detail);
    if(file.objective?.steps?.length)out+=tile('个人事务',file.objective.steps.map(step=>(step.done?'已办 · ':step.mode==='external'?'需外援 · ':step.mode==='inventory'?'需库存 · ':'待办 · ')+step.task).join('；'));
    const missions=s.jobs.filter(j=>(j.party||[j.worker]).includes(file.id));
    if(missions.length)out+=tile('公会记录',missions.map(j=>j.task+' · '+j.state+(j.result?' · '+j.result:'')).join('；'));
    if(file.memory?.length)out+=tile('交谈摘录',file.memory.slice(-3).map(m=>m[1]).join(' / '));
    if(file.socialMemory?.length)out+=tile('桌边近况',file.socialMemory.at(-1));
    if(file.status!=='在店')out+=chips(['打听近况']);
    else out+='<div class="chips"><button data-person="'+esc(file.id)+'">回到柜台与他交谈</button></div>';
  }else out+=tile('掌柜记事本','打过交道的人都记在这里。点名字翻阅档案；出勤、离村或失踪的人不能隔空喊话，但可以向书记打听近况。');
  if(s.archive?.length)out+=tile('公会旧档 · '+s.archive.length+' 人',s.archive.slice(-12).map(x=>x.name+'（'+x.role+'，第 '+(x.gone||'?')+' 日离村'+(x.bond!=='初识'?'，'+x.bond:'')+'）').join('、')+(s.archive.length>12?' 等':''));
 }else{
  out+=tile('上手',guide());
  if(s.forecast)out+=tile('日程预告',s.forecast);
  if(s.ending)out+=tile('驿站结局',s.ending)+'<div class="chips"><button id="restart">重新开始一局</button></div>';
  if(s.day>1&&!s.ending)out+='<div class="chips"><button id="undo">回到昨天（撤销上次打烊）</button></div>';
  out+=s.log.slice().reverse().map(l=>tile('第 '+l[0]+' 日 · '+l[1],l[2])).join('');
 }
 $('content').innerHTML=out;
 // 收件人显示与发送统一走 currentTarget；窄屏靠 placeholder 也能看清致谁
 const tgt=currentTarget();const tp=tgt?s.people.find(x=>x.id===tgt):null;
 const fileLabel=tab==='记事本'&&file;
 $('to').textContent=fileLabel?'记事本 · '+file.name:(tp?'致 '+tp.name:'柜台');
 $('command').placeholder=s.ending?'这一局已结算。到日志页点「重新开始一局」…':fileLabel&&file.status!=='在店'?'此人不在店，可点「打听近况」，或回柜台找在店的人…':'说句话，或写下经营指令…';
 $('submit').disabled=!tp||busy||!!s.ending;
 $('command').disabled=busy||!!s.ending;
 $('closeDay').disabled=busy||!!s.ending;
}
let timer=null;
async function turn(text,person){
 if(busy||!text.trim()||!state)return;
 // 反馈与禁用提到等待轮询之前，点下去立刻有响应；模型可能要十几秒，给计时让玩家知道在等
 busy=true;$('submit').disabled=true;$('closeDay').disabled=true;$('command').disabled=true;
 const t0=Date.now();$('status').textContent='正在处理柜台事务… 0 秒';
 timer=setInterval(()=>{$('status').textContent='正在处理柜台事务… '+Math.round((Date.now()-t0)/1000)+' 秒（模型对话约需 10~20 秒）'},1000);
 if(pulse)await pulse;
 const prevDay=state.day;
 let feedback;
 try{
  const r=await fetch('/api/turn',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:text.trim(),person:person||currentTarget(),rev:state.rev})});
  if(r.status===409){state=await (await fetch('/api/state')).json();feedback='店里情况有变，已刷新，请再递一次';return;}
  let data;try{data=await r.json()}catch{throw Error('服务器出错（HTTP '+r.status+'），请稍后再试')}
  if(!r.ok)throw Error(data.error||'请求失败');
  state=data;$('command').value='';
  if(state.day>prevDay)tab='日志';
  feedback='已办理';
 }catch(e){feedback=e.message}finally{clearInterval(timer);timer=null;busy=false;draw(feedback)}
}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b||!state)return;
 // 纯视图切换不受 busy 拦截，等待服务端时也能翻页点名
 if(b.dataset.person){selected=b.dataset.person;chosen=true;dossier=null;tab='柜台';draw();return}
 if(b.dataset.dossier){dossier=b.dataset.dossier;tab='记事本';draw();return}
 if(b.dataset.tab){tab=b.dataset.tab;draw();return}
 if(busy)return;
 if(b.id==='restart'){restart();return}
 if(b.id==='undo'){undo();return}
 if(b.dataset.command){
  const file=tab==='记事本'&&dossier?state.people.find(x=>x.id===dossier):null;
  const forFile=file&&file.status!=='在店'&&['打听近况','查看新情报'].includes(b.dataset.command);
  turn(b.dataset.command,forFile?file.id:undefined);
 }
});
$('entry').onsubmit=e=>{e.preventDefault();if(!state)return;turn($('command').value)};
// 打烊不可逆：原生 dialog 自带焦点限制与 Esc 关闭
const dlg=$('confirm');
$('closeDay').onclick=()=>{if(busy||!state)return;$('confirmDay').textContent=state.day;dlg.showModal();$('confirmNo').focus()};
$('confirmNo').onclick=()=>dlg.close();
$('confirmYes').onclick=()=>{dlg.close();turn('打烊结算')};
// 回到昨天：读取最近一份早于今天的日快照，撤销上次打烊
async function undo(){
 if(busy)return;
 if(!confirm('回到昨天？今天的全部操作与结算都会作废。'))return;
 busy=true;
 try{
  const r=await fetch('/api/undo',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  const data=await r.json();
  if(r.ok){state=data;selected=null;chosen=false;dossier=null;tab='柜台';draw('已回到昨天')}
  else $('status').textContent=data.error||'回退失败';
 }catch{$('status').textContent='回退失败，请检查本地服务'}finally{busy=false}
}
// 结局之后可以重开一局：服务端重建开局存档，前端回到柜台
async function restart(){
 if(busy)return;busy=true;
 try{
  const r=await fetch('/api/restart',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(r.ok){state=await r.json();selected=null;chosen=false;dossier=null;tab='柜台';draw('新的一局')}
  else $('status').textContent='重开失败，请稍后再试';
 }catch{$('status').textContent='重开失败，请检查本地服务'}finally{busy=false}
}
// 上手提示常驻日志页顶部，不会被第一条回执顶掉
const guide=()=>'上手：点左侧名册选客人，在下方递话。每日有 ' +state.actionLimit+ ' 次行动，多件事逐项计数，查询和打烊免费。每天接待 3 组客人（含村民和蒙面客，同一人续谈不另占接待名额）、公示 2 件、驮队收购 10 份。打听与送礼都涨信赖；蒙面客信赖到 2 才肯透露身份。经营页备货定价，公会页派单查证；招牌菜卖不完当晚倒掉。每 10 日缴房租，第 30 日结算结局。误点打烊可在日志页「回到昨天」。';
fetch('/api/state').then(r=>r.json()).then(d=>{state=d;draw()}).catch(()=>{$('status').textContent='无法读取驿站存档，请检查本地服务后刷新页面。'});

setInterval(async()=>{
 if(busy||pulse||!state||document.hidden)return;
 if(!state.helpScene && Date.now()<(state.nextEncounter||0)*1000)return;
 pulse=(async()=>{try{
  const r=await fetch('/api/pulse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({rev:state.rev})});
  if(r.ok){const updated=await r.json();if(updated.rev!==state.rev){state=updated;draw()}}
  else if(r.status===409){state=await (await fetch('/api/state')).json();draw()}
 }catch{ /* A later pulse can retry. */ }})();
 await pulse;pulse=null;
},9000);
