'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clone = v => JSON.parse(JSON.stringify(v)), NL = String.fromCharCode(10);
let state=null, config=null, projects=[], templates=[], editVersion=0, savedVersion=0;
let saveTimer, toastTimer, saveChain=Promise.resolve(), busyCount=0;
const sectionNames={comparison:'前后对比',rhythm:'出勤节奏',progress:'动作与提升',gallery:'训练相册',reflection:'年度感想'};
const bases={unknown:'口径未确认 · 仅展示记录',per_hand:'已确认：单手重量',total:'已确认：总重量',added:'已确认：额外负重'};
async function api(path,method='GET',body){
  const options={method};if(body!==undefined){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body);}
  const response=await fetch(path,options),data=await response.json();if(!response.ok)throw new Error(data.error||'请求失败，请重试');return data;
}
function toast(message,error=false){clearTimeout(toastTimer);const el=$('#toast');el.textContent=message;el.classList.toggle('error',error);el.hidden=false;toastTimer=setTimeout(()=>el.hidden=true,error?10000:4200);}
function task(work){Promise.resolve().then(work).catch(e=>toast(e.message,true));}
async function busy(button,work,label){
  const previous=button?.innerHTML;busyCount++;if(button){button.disabled=true;if(label)button.textContent=label;}
  $('#project-picker').disabled=true;$('#back-home').disabled=true;
  try{return await work();}finally{busyCount--;if(button){button.disabled=false;button.innerHTML=previous;}$('#project-picker').disabled=busyCount>0;$('#back-home').disabled=busyCount>0;}
}
function route(suffix=''){return '/api/projects/'+state.project.id+(suffix?'/'+suffix:'');}
function mutate(change){if(!state)return;change();editVersion++;$('#save-status').textContent='正在保存…';clearTimeout(saveTimer);saveTimer=setTimeout(()=>task(()=>persist()),550);}
function refreshPreview(){
  const frame=$('#preview');let scroll=0;try{scroll=frame.contentWindow.scrollY;}catch{}
  frame.onload=()=>{try{frame.contentWindow.scrollTo(0,scroll);}catch{}};frame.src=route('preview')+'?v='+state.project.revision;
}
function persist(){
  const id=state?.project.id;const job=saveChain.then(async()=>{
    if(!state||state.project.id!==id||savedVersion===editVersion)return;const version=editVersion,snapshot=clone(config);
    try{const next=await api('/api/projects/'+id,'PUT',{revision:state.project.revision,config:snapshot});
      if(state.project.id!==id)return;state=next;savedVersion=version;$('#save-status').textContent=savedVersion===editVersion?'已自动保存':'正在保存…';
      if(savedVersion===editVersion){updateSummary();refreshPreview();}
    }catch(e){$('#save-status').textContent='保存失败 · 请重试';throw e;}
  });saveChain=job.catch(()=>{});return job;
}
async function flush(){clearTimeout(saveTimer);await saveChain;while(state&&savedVersion<editVersion)await persist();}
async function refreshProjects(){
  projects=await api('/api/projects');
  $('#project-list').innerHTML=projects.length?projects.map(p=>`<button class="project-card" data-project="${p.id}"><span class="project-year">${p.year}</span><strong>${esc(p.title)}</strong><small>${esc(p.source)}<br>上次编辑 ${esc(new Date(p.updated).toLocaleString('zh-CN'))}</small></button>`).join(''):'<p class="empty-state">还没有项目。导入一份训练记录，开始制作。</p>';
  $('#project-picker').innerHTML=projects.map(p=>`<option value="${p.id}">${p.year} · ${esc(p.title)}</option>`).join('');if(state)$('#project-picker').value=state.project.id;
}
async function openProject(id,imported){
  await flush();state=imported||await api('/api/projects/'+id);config=clone(state.project.config);editVersion=savedVersion=0;
  $('#welcome').hidden=true;$('#editor').hidden=false;history.replaceState(null,'','#'+state.project.id);
  await refreshProjects();renderEditor();refreshPreview();window.scrollTo(0,0);
}
function renderEditor(){
  $('#save-status').textContent='已自动保存';$('#year').value=config.year;$('#available-years').innerHTML=state.years.map(y=>`<option value="${y}"></option>`).join('');
  $$('[data-field]').forEach(el=>el.value=config[el.dataset.field]);
  $('#template').innerHTML=templates.map(t=>`<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('');$('#template').value=config.template_id;
  $('#sections').innerHTML=Object.entries(sectionNames).map(([key,label])=>`<label><input type="checkbox" data-section="${key}" ${config.sections[key]?'checked':''}>${label}</label>`).join('');
  $('#aliases').value=Object.entries(config.aliases).map(([a,b])=>a+' => '+b).join(NL);$('#raw-names').textContent=state.raw_names.join('、');
  renderHighlights();renderPhotos();updateSummary();
}
function updateSummary(){
  const v=state.view;$('#coverage').textContent=v.first?`记录覆盖 ${v.first} 至 ${v.last}。可选年份：${state.years.join('、')}。覆盖范围不代表全年完整。`:'此年份暂无训练记录，可继续添加照片和感想。';
  $('#stat-summary').innerHTML=[[v.session_count,'次训练'],[v.training_days,'个训练日'],[v.active_months,'个活跃月份'],[v.longest_weeks,'周连续训练']].map(([n,label])=>`<div><b>${n}</b><span>${label}</span></div>`).join('');
  for(const [field,key]of[['overview_text','overview'],['rhythm_text','rhythm'],['progress_text','progress']])$('#'+field).placeholder=v.texts[key];
  $('#draft-area').hidden=!config.ai_draft;
}
function option(value,label,current){return `<option value="${esc(value)}" ${value===current?'selected':''}>${esc(label)}</option>`;}
function renderHighlights(){
  $('#highlights').innerHTML=config.highlights.map((h,i)=>{
    const entries=[...state.catalog];if(!entries.some(e=>e.name===h.name))entries.unshift({name:h.name,count:0,units:[]});
    const s=state.view.strength.find((s,index)=>index===i&&s.name===h.name&&s.unit===h.unit);
    const records=s?s.records.map(r=>{const disabled=r.weight===null||r.uncertain||(r.basis!==h.basis&&r.basis!=='unknown');
      return `<div class="record-row"><input type="checkbox" aria-label="纳入 ${esc(r.date)} ${esc(r.name)}" data-record-highlight="${i}" data-record-id="${esc(r.id)}" ${r.excluded?'':'checked'} ${disabled?'disabled':''}><label>${esc(r.date)} · ${esc(r.weight??'无重量')} ${esc(h.unit)} × ${esc(r.reps)}<small>${esc(r.name)}${r.uncertain?' · 不确定记录':''}${r.note?' · '+esc(r.note):''}${disabled?' · 不符合所选条件':''}</small></label></div>`;}).join(''):'保存后显示记录';
    return `<div class="highlight-card"><div class="highlight-head"><b>FOCUS / ${String(i+1).padStart(2,'0')}</b><button class="quiet remove" data-remove-highlight="${i}">移除</button></div><label>动作<select data-highlight="${i}" data-property="name">${entries.map(e=>option(e.name,`${e.name} · ${e.count}课`,h.name)).join('')}</select></label><div class="two-fields"><label>曲线单位<select data-highlight="${i}" data-property="unit">${['kg','lb'].map(u=>option(u,u,h.unit)).join('')}</select></label><label>负重口径<select data-highlight="${i}" data-property="basis">${Object.entries(bases).map(([key,label])=>option(key,label,h.basis)).join('')}</select></label></div><p class="hint">确认同器械、同负重口径后再合并比较。含不确定标记或明确不同口径的记录不进入曲线。</p><details><summary>逐条查看与排除 · ${s?.count??0} 条有效记录</summary><div class="record-list">${records}</div></details></div>`;
  }).join('');$('#add-highlight').disabled=config.highlights.length>=3;
}
function photoAt(slot,index){return slot==='gallery'?config.photos.gallery[index]:config.photos[slot];}
function photoCard(slot,index,label){
  const p=photoAt(slot,index),attrs=`data-photo-slot="${slot}" data-photo-index="${index}"`;
  if(!p)return `<div class="photo-card"><div class="photo-head">${label}</div><label class="upload-button">＋ 选择${label}照片<input type="file" accept="image/jpeg,image/png,image/webp" ${attrs}></label></div>`;
  const ordering=slot==='gallery'?`<button data-move-photo="${index}" data-direction="-1" aria-label="照片上移" ${index===0?'disabled':''}>↑</button><button data-move-photo="${index}" data-direction="1" aria-label="照片下移" ${index===config.photos.gallery.length-1?'disabled':''}>↓</button>`:'';
  return `<div class="photo-card"><div class="photo-head"><span>${label}</span><div class="photo-actions">${ordering}<button data-remove-photo="${slot}" data-photo-index="${index}">移除</button></div></div><img src="${route('assets/'+p.asset_id)}" alt="${esc(label)}" style="height:auto;aspect-ratio:${slot==='gallery'?'4/3':'4/5'};object-position:${p.x}% ${p.y}%"><label>照片日期<input type="date" ${attrs} data-photo-field="date" value="${esc(p.date)}"></label><label>简短说明<textarea rows="2" maxlength="120" ${attrs} data-photo-field="caption">${esc(p.caption)}</textarea></label><div class="crop-control"><span>左右裁切</span><input type="range" min="0" max="100" ${attrs} data-photo-field="x" value="${p.x}" aria-label="${label}左右裁切"></div><div class="crop-control"><span>上下裁切</span><input type="range" min="0" max="100" ${attrs} data-photo-field="y" value="${p.y}" aria-label="${label}上下裁切"></div></div>`;
}
function renderPhotos(){
  $('#comparison-photos').innerHTML=photoCard('before',0,'起点 / BEFORE')+photoCard('after',0,'此刻 / AFTER');
  $('#gallery-photos').innerHTML=config.photos.gallery.map((p,i)=>photoCard('gallery',i,'训练瞬间 '+(i+1))).join('');
  $('#gallery-count').textContent=config.photos.gallery.length+' / 12';$('#gallery-upload').disabled=config.photos.gallery.length>=12;
}
async function fileData(file,limit){
  if(!file||file.size===0||file.size>limit*1024*1024)throw new Error(`文件为空或超过 ${limit} MB`);
  return await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(new Error('读取文件失败'));r.readAsDataURL(file);});
}
async function uploadPhoto(file,slot){
  const data=await fileData(file,20),image=new Image();image.src='data:'+file.type+';base64,'+data;
  try{await image.decode();}catch{throw new Error('照片无法读取，请选择有效的 JPEG、PNG 或 WebP 文件');}
  const p=await api(route('photos'),'POST',{data});mutate(()=>{if(slot==='gallery')config.photos.gallery.push(p);else config.photos[slot]=p;});
}
async function exportFile(kind,button){
  await busy(button,async()=>{await flush();const response=await fetch(route('export.'+kind));if(!response.ok){const data=await response.json();throw new Error(data.error||'导出失败');}
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=`fitness-${config.year}.${kind}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
    toast(kind==='pdf'?'PDF 已生成并下载':'离线网页已下载，照片和图表已内嵌');
  },kind==='pdf'?'正在生成 PDF…':'正在导出…');
}
document.addEventListener('input',event=>{
  const el=event.target;if(!state)return;if(el.dataset.field){mutate(()=>config[el.dataset.field]=el.value);if(el.dataset.field==='ai_draft')$('#draft-area').hidden=false;}
  if(el.dataset.photoField){const p=photoAt(el.dataset.photoSlot,+el.dataset.photoIndex),field=el.dataset.photoField;mutate(()=>p[field]=['x','y'].includes(field)?+el.value:el.value);if(['x','y'].includes(field))el.closest('.photo-card').querySelector('img').style.objectPosition=`${p.x}% ${p.y}%`;}
});
document.addEventListener('change',event=>task(async()=>{
  const el=event.target;
  if(el.id==='import-file'){if(!el.files[0])return;const data=await busy($('#import-workspace'),async()=>api('/api/projects/import','POST',{filename:el.files[0].name,data:await fileData(el.files[0],64)}),'正在导入…');el.value='';await openProject(data.project.id,data);return;}
  if(!state)return;
  if(el.id==='project-picker'){const id=el.value;try{await openProject(id);}catch(e){el.value=state.project.id;throw e;}return;}
  if(el.id==='year'){const y=Number(el.value);if(!Number.isInteger(y)||y<1900||y>9999)throw new Error('请输入有效年份');mutate(()=>config.year=y);await flush();renderHighlights();return;}
  if(el.id==='template')mutate(()=>config.template_id=el.value);
  if(el.dataset.section)mutate(()=>config.sections[el.dataset.section]=el.checked);
  if(el.dataset.highlight){const h=config.highlights[+el.dataset.highlight],key=el.dataset.property;mutate(()=>{h[key]=el.value;if(key==='name'){h.excluded_ids=[];h.unit=state.catalog.find(e=>e.name===h.name)?.units[0]||'kg';}});await flush();renderHighlights();}
  if(el.dataset.recordHighlight){const h=config.highlights[+el.dataset.recordHighlight],id=el.dataset.recordId;mutate(()=>{h.excluded_ids=h.excluded_ids.filter(x=>x!==id);if(!el.checked)h.excluded_ids.push(id);});}
  if(el.type==='file'&&(el.dataset.photoSlot||el.id==='gallery-upload')){const files=[...el.files];if(!files.length)return;const slot=el.id==='gallery-upload'?'gallery':el.dataset.photoSlot;
    if(slot==='gallery'&&config.photos.gallery.length+files.length>12)throw new Error('训练相册最多 12 张，请减少选择数量');
    await busy(null,async()=>{for(const file of files)await uploadPhoto(file,slot);await flush();renderPhotos();});
  }
}));
document.addEventListener('click',event=>task(async()=>{
  const el=event.target.closest('button');if(!el)return;
  if(el.dataset.project){await openProject(el.dataset.project);return;}
  if(el.dataset.tab){$$('[data-tab]').forEach(b=>b.classList.toggle('active',b===el));$$('[data-pane]').forEach(p=>p.hidden=p.dataset.pane!==el.dataset.tab);$('.panel-body').scrollTop=0;return;}
  if(el.id==='import-workspace'){const data=await busy(el,()=>api('/api/projects/import','POST',{source:'workspace'}),'正在导入…');await openProject(data.project.id,data);return;}
  if(el.id==='back-home'){await flush();state=config=null;$('#editor').hidden=true;$('#welcome').hidden=false;history.replaceState(null,'','/');await refreshProjects();return;}
  if(el.id==='ai-settings'){const s=await api('/api/ai-settings');$('#ai-base').value=s.base_url;$('#ai-model').value=s.model;$('#ai-key').value='';$('#key-status').textContent=s.has_key?'已配置密钥，留空会保留当前密钥。':'尚未配置密钥；兼容的本地模型可不填。';$('#ai-dialog').showModal();return;}
  if(el.id==='close-ai'){$('#ai-dialog').close();return;}
  if(el.id==='clear-key'){await api('/api/ai-settings','PUT',{base_url:$('#ai-base').value,model:$('#ai-model').value,api_key:''});$('#ai-key').value='';$('#key-status').textContent='密钥已清除。';return;}
  if(!state)return;
  if(el.id==='save-now'){await flush();toast('项目已保存');await refreshProjects();}
  if(el.id==='add-highlight'){if(config.highlights.length>=3)return;const item=state.catalog.find(e=>e.units.length&&!config.highlights.some(h=>h.name===e.name));if(!item)throw new Error('当前年份没有更多带重量的动作记录');mutate(()=>config.highlights.push({name:item.name,unit:item.units[0],basis:'unknown',excluded_ids:[]}));await flush();renderHighlights();}
  if(el.dataset.removeHighlight!==undefined){mutate(()=>config.highlights.splice(+el.dataset.removeHighlight,1));await flush();renderHighlights();}
  if(el.id==='apply-aliases'){const aliases={};for(const line of $('#aliases').value.split(NL).filter(l=>l.trim())){const parts=line.split('=>');if(parts.length!==2||parts.some(p=>!p.trim()))throw new Error('每行格式为：原名 => 统一名');const raw=parts[0].trim();if(!state.raw_names.includes(raw))throw new Error('未找到原始动作名：'+raw);aliases[raw]=parts[1].trim();}
    mutate(()=>{config.aliases=aliases;config.highlights.forEach(h=>h.name=aliases[h.name]||h.name);});await flush();renderHighlights();toast('动作名称合并已应用');}
  if(el.dataset.removePhoto){const slot=el.dataset.removePhoto,index=+el.dataset.photoIndex;mutate(()=>{if(slot==='gallery')config.photos.gallery.splice(index,1);else config.photos[slot]=null;});renderPhotos();}
  if(el.dataset.movePhoto!==undefined){const i=+el.dataset.movePhoto,j=i+Number(el.dataset.direction);if(j<0||j>=config.photos.gallery.length)return;mutate(()=>{const p=config.photos.gallery.splice(i,1)[0];config.photos.gallery.splice(j,0,p);});renderPhotos();}
  if(el.id==='export-html')await exportFile('html',el);
  if(el.id==='export-pdf')await exportFile('pdf',el);
  if(el.id==='open-preview'){await flush();window.open(route('preview'),'_blank','noopener');}
  if(el.id==='generate-ai')await busy(el,async()=>{await flush();const data=await api(route('ai-draft'),'POST',{});mutate(()=>config.ai_draft=data.draft);$('#ai_draft').value=data.draft;$('#draft-area').hidden=false;await flush();toast('草稿已保存，编辑后可采用为年度感想');},'正在起草…');
  if(el.id==='adopt-draft'){if(config.ai_draft.length>12000)throw new Error('感想最多 12,000 字，请先缩短草稿');mutate(()=>config.reflection=config.ai_draft);$('#reflection').value=config.reflection;await flush();toast('已采用为年度感想');}
}));
$('#ai-form').addEventListener('submit',event=>{event.preventDefault();task(()=>busy(event.submitter,async()=>{const data={base_url:$('#ai-base').value,model:$('#ai-model').value};if($('#ai-key').value)data.api_key=$('#ai-key').value;await api('/api/ai-settings','PUT',data);$('#ai-key').value='';$('#ai-dialog').close();toast('AI 设置已保存，本次服务关闭后会清除');}));});
window.addEventListener('beforeunload',event=>{if(state&&savedVersion<editVersion){event.preventDefault();event.returnValue='';}});
task(async()=>{const h=await api('/api/health');templates=await api('/api/templates');await refreshProjects();$('#import-workspace').disabled=!h.workspace;if(!h.workspace)$('#import-workspace').textContent='请上传训练数据文件';if(!h.chrome)$('#export-pdf').title='需要安装 Chrome 才能一键导出';const id=location.hash.slice(1);if(/^[a-f0-9]{32}$/.test(id))await openProject(id);});
