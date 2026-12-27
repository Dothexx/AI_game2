const screen=document.querySelector('main');
function menu(open){
 $('launch').hidden=!open;screen.inert=open;
 $('resume').disabled=!localStorage.getItem(key);
 if(!open)draw();
}
$('home').onclick=()=>{if(!busy)menu(true)};
$('resume').onclick=()=>menu(false);
$('newgame').onclick=()=>{
 if(localStorage.getItem(key)&&!confirm('开始新故事将替换自动进度。手动存档会保留。继续吗？'))return;
 state=chapterStart();cursor=0;save();menu(false);
};
function openPanel(title){
 $('content').replaceChildren();$('title').textContent=title;
 if(!$('panel').open)$('panel').showModal();
 return $('content');
}
$('slots').onclick=function list(){
 const root=openPanel('管理存档');
 for(let i=1;i<=5;i++){
   const slot='fuyuki.slot.'+i;let data=null;
   try{data=JSON.parse(localStorage.getItem(slot))}catch{}
   const row=add(root,'section','','slot');
   add(row,'div','存档 '+i+'　'+(data?places[data.state.log[data.cursor].place]+' · 第 '+(data.cursor+1)+' 拍 · '+new Date(data.savedAt).toLocaleString():'空位'));
   const write=add(row,'button',data?'覆盖':'保存当前进度');write.disabled=!localStorage.getItem(key);
   write.onclick=()=>{if(data&&!confirm('覆盖这个存档？'))return;try{localStorage.setItem(slot,JSON.stringify({state,cursor,savedAt:Date.now()}));list()}catch{alert('浏览器存储空间不足。')}};
   if(!data)continue;
   add(row,'button','读取').onclick=()=>{if(!confirm('读取此档并替换自动进度？'))return;({state,cursor}=restoreChapterSave(data));save();$('panel').close();menu(false)};
   add(row,'button','删除').onclick=()=>{if(confirm('删除这个手动存档？')){localStorage.removeItem(slot);list()}};
 }
};
$('settings').onclick=async()=>{
 const root=openPanel('文本生成设置'),label=add(root,'label','文本模型 ID　'),field=add(label,'input','');
 field.value=localStorage.getItem('fuyuki.model')||'';field.maxLength=160;field.placeholder='使用服务默认模型';
 const note=add(root,'p','可填写当前服务支持的模型 ID，留空使用默认模型。');
 add(root,'button','保存设置').onclick=()=>{localStorage.setItem('fuyuki.model',field.value.trim());$('panel').close()};
 try{const info=await (await fetch('/capabilities')).json();if(info.defaultModel)note.textContent+=' 当前默认：'+info.defaultModel}catch{}
};
menu(true);
