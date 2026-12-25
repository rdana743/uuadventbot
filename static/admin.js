const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];let key=sessionStorage.getItem('panel-session')||'',summary=null,gifts=[],cfg={};
const toast=m=>{let e=$('#admin-toast');e.textContent=m;e.classList.add('show');clearTimeout(window.at);window.at=setTimeout(()=>e.classList.remove('show'),2800)};
async function api(path, method='GET', data, download=false) {
  const url = new URL(path.replace(/^\//,''), document.baseURI);
  const options = {
    method,
    headers: {'Content-Type':'application/json', Authorization:key ? 'Bearer '+key : ''},
    ...(data ? {body:JSON.stringify(data)} : {})
  };
  const attempts = method === 'GET' ? 2 : 1;
  for (let attempt=1; attempt<=attempts; attempt++) {
    const controller = new AbortController();
    const timer = method === 'GET' && setTimeout(()=>controller.abort(), attempt===1 ? 8000 : 20000);
    try {
      const response = await fetch(url, {...options, signal:controller.signal});
      if (response.status===401 && key && path!=='/api/admin/login') {
        key='';
        sessionStorage.removeItem('panel-session');
        location.reload();
      }
      if (attempt<attempts && [502,503,504].includes(response.status)) continue;
      if (download && response.ok) return response;
      const result = await response.json();
      if (!response.ok) throw Error(result.error||'Ошибка запроса');
      return result;
    } catch (error) {
      if (error.name!=='AbortError' && !(error instanceof TypeError)) throw error;
      if (attempt===attempts) throw Error(method==='GET' ? 'Не удалось загрузить данные. Проверьте соединение.' : 'Связь прервалась. Проверьте результат перед повтором.');
    } finally {
      clearTimeout(timer);
    }
  }
}
function showPanel(account){
  $('#signed-as').textContent=account.name+' · '+(account.owner?'Владелец':'Сотрудник');
  $('#access-nav').hidden=!account.owner;
  $('#login-view').classList.add('hidden');
  $('#dashboard').classList.remove('hidden');
  setTab('overview');
}
async function signIn(name,password){
  const result=await api('/api/admin/login','POST',{name,password});
  key=result.token;
  sessionStorage.setItem('panel-session',key);
  $('#admin-key').value='';
  showPanel(result.account);
}
$('#login-form').onsubmit=async e=>{
  e.preventDefault();
  try{await signIn($('#account-login').value,$('#admin-key').value)}catch(err){toast(err.message)}
};
$('#logout').onclick=async()=>{
  try{await api('/api/admin/logout','POST',{});sessionStorage.removeItem('panel-session');location.reload()}
  catch(err){toast(err.message)}
};
function setTab(tab, giftDay){api('/api/admin/navigation','POST',{section:tab}).catch(e=>toast(e.message));$$('.admin-nav button').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));$$('.crm-sidebar button').forEach(x=>x.classList.toggle('selected',x.dataset.tab===tab));$$('.tab-panel').forEach(x=>x.classList.add('hidden'));$('#tab-'+(tab==='teens'?'gifts':tab)).classList.remove('hidden');document.querySelectorAll('.admin-nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.tab===tab?'page':'false'));window.scrollTo(0,0);if(tab==='access')loadAccess();if(tab==='overview')loadAll();if(tab==='settings')loadSettings();if(tab==='analytics')loadAnalytics();if(tab==='reviews')loadReviews();if(tab==='mailings'){loadSources();loadAll()}if(tab==='audience')loadUsers();if(tab==='gifts'||tab==='teens'){giftScope=tab==='teens'?'?branch=uteens':'';coverRevision++;$('#add-teen-day').hidden=!giftScope;$('#tab-gifts h2').textContent=giftScope?'Окошки Uteens':'Окошки и подарки';loadGifts(giftDay||1)}}
$$('.admin-nav button,.crm-sidebar button').forEach(b=>b.onclick=()=>setTab(b.dataset.tab));$('#new-mailing').onclick=()=>setTab('mailings');
async function loadAll(){try{summary=await api('/api/admin/summary?view=dashboard');renderSummary();renderHistory();}catch(e){toast(e.message)}}
function renderSummary(){
  renderOverview(summary.overview);
  $('#bot-status').textContent=summary.telegram_configured?'Telegram Bot API подключён':'Токен не настроен: рассылки сохранятся как черновики';
  renderHistory();
}
function renderOverview({first,early,next_day,next_date,queue}) {
  const available = !!first?.active;
  $('#ops-title').textContent = available ? first.title : 'Первое окошко скрыто';
  $('#ops-task').textContent = available ? (first.task_mode==='direct'?'Подарок без задания':first.body) : '';
  $('.ops-preview img').src=first?.image_url||'art/01.webp';
  $('#ops-prize').hidden = !available || !first.reward;
  $('#ops-prize strong').textContent = available ? first.reward : '';
  const schedule = [];
  if (next_date) {
    const date = new Date(next_date+'T00:00:00+03:00').toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'long'});
    schedule.push('Окошко '+next_day+' откроется '+date+' в 00:00 МСК.');
  }
  $('#ops-schedule').textContent = schedule.join(' ');
  $('#ops-edit').disabled = !first;
  $('#ops-count').textContent = queue.pending;
  $('#ops-oldest').textContent = !queue.pending ? 'Все работы проверены' : queue.oldest
    ? 'Самая ранняя работа — '+new Date(queue.oldest).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'})+' МСК'
    : 'Время поступления ранних работ не записывалось.';
}
$('#ops-edit').onclick = () => setTab('gifts',1);
$('#ops-review').onclick = () => setTab('reviews');
function campaignText(campaign){
  return formattedText(campaign.body||'',JSON.parse(campaign.entities||'[]'));
}
function campaignSegment(c){
  const filters=JSON.parse(c.filters||'{}');
  return [{all:'Все участники',active:'Активные за 7 дней',claimed:'Получили подарок',not_claimed:'Без подарков'}[c.audience],
    {teen:'Подростки',higher:'Высшее образование',adult:'Взрослые'}[filters.track],filters.direction].filter(Boolean).map(escape).join(' · ');
}
function renderHistory(){if(!summary)return;$('#campaign-history').innerHTML=summary.campaigns.length?summary.campaigns.map(c=>`<article><b>${escape(c.title)}</b><p>${campaignText(c)}</p><small>${(JSON.parse(c.filenames||'[]')).map(escape).join(' · ')}</small><small>${new Date(c.created_at).toLocaleString('ru-RU')} · ${c.sources?JSON.parse(c.sources).map(v=>escape(v||'Без метки')).join(', '):'Все источники'} · ${campaignSegment(c)} · ${statusLabel(c.status)} · ${c.sent} отправлено${c.failed?` · ${c.failed} ошибок`:''}</small>${c.status==='scheduled'?`<p>${new Date(c.scheduled_at*1000).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'})} МСК</p><button type="button" data-edit="${c.id}">Изменить</button> <button type="button" data-cancel="${c.id}">Отменить</button>`:''}</article>`).join(''):'<p class="empty">Рассылок пока не было</p>'}
const statusLabel=s=>({scheduled:'запланирована',cancelled:'отменена',preview:'черновик · токен не задан',sent:'завершена',partial:'частично отправлена',sending:'отправляется'}[s]||s);
let giftScope='',giftLoad=0;
$('#add-teen-day').onclick=async()=>{try{const {day}=await api('/api/admin/teen-day','POST',{});if(giftScope)await loadGifts(day)}catch(error){toast(error.message)}};
async function loadGifts(giftDay){const version=++giftLoad;
  giftForm.hidden=true;$('#gift-list').replaceChildren();
  try{let d=await api('/api/admin/gifts'+giftScope);if(version!==giftLoad)return;gifts=d.gifts;buildIconLibrary(d.icons||[]);giftForm.hidden=false;$('#gift-list').innerHTML=gifts.map(g=>`<button class="gift-pick ${g.active?'':'inactive'}" data-day="${g.day}"><b>${String(g.day).padStart(2,'0')}</b><span>${escape(g.title||'Черновик')}</span><small>${g.active?'АКТИВНО':'СКРЫТО'}</small></button>`).join('');$$('.gift-pick').forEach(b=>b.onclick=()=>editGift(+b.dataset.day));if(gifts.length)editGift(giftDay||Number($('#gift-form [name=day]').value)||gifts[0].day)}catch(e){toast(e.message)}}
let removeDocument=false;
function showDocument(name){
  $('#gift-document-name').textContent=name||'Файл не прикреплён';
  $('#remove-document').hidden=!name;
}
$('#gift-document').onchange=event=>{
  const file=event.target.files[0];
  if(!file)return;
  if(!file.size||file.size>6*1024*1024){
    event.target.value='';
    showDocument(removeDocument?'':event.target.dataset.saved);
    toast('Выберите непустой файл до 6 МБ');
    return;
  }
  removeDocument=false;
  showDocument(file.name);
  giftForm.elements.gift_dm.value='on';
};
$('#remove-document').onclick=()=>{
  $('#gift-document').value='';
  removeDocument=true;
  showDocument('');
};
function editGift(day){let g=gifts.find(x=>x.day===day),f=$('#gift-form');if(!g)return;f.elements.day.value=g.day;$('#gift-day-title').textContent=`Окошко ${String(day).padStart(2,'0')}`;for(let n of ['title','host','category','teaser','body','reward','action_label','action_url','icon','task_mode','gift_dm'])f.elements[n].value=g[n]||'';removeDocument=false;$('#gift-document').value='';$('#gift-document').dataset.saved=g.document_name||'';showDocument(g.document_name);f.dataset.scope=giftScope;f.elements.active.checked=!!g.active;fillWindowEditors(g);selectIcon(g.icon_url||'');resetGiftCover(g);syncGiftMode();$$('.gift-pick').forEach(b=>b.classList.toggle('selected',+b.dataset.day===day))}
const giftForm=$('#gift-form');
const choiceReport=document.createElement('div');
choiceReport.id='choice-report';
choiceReport.className='wide';
choiceReport.hidden=true;
giftForm.elements.task_mode.closest('label').before(choiceReport);
const fileInput=$('#gift-file');
let imageChange, coverRevision=0;
const iconLabels={
  bhsad:'Британка',education:'Образование',march:'МАРШ',mfs:'Школа кино',mkt:'МКТ',mms:'Школа музыки',msca:'MSCA',scream:'Scream School',unika:'Unika',uteens:'Uteens',
  bracelet:'Браслет',camera:'Камера',case:'Портфель',chair:'Стул',cinema:'Хлопушка',column:'Колонна',design:'Дизайн',fashion:'Мода',gamepad:'Геймпад',music:'Музыка',nib:'Перо',record:'Пластинка',sculpture:'Скульптура',stars:'Звёзды',tree:'Ёлка'
};
function iconName(path){
  if(!path)return 'Автоматически';
  if(path.startsWith('art/'))return iconLabels[path.split('/').pop().split('.')[0]]||'Иллюстрация';
  return (path.startsWith('teen_')?'Uteens':'UU')+' · день '+path.split('/')[1].split('-')[0];
}
function selectIcon(path){
  giftForm.elements.icon_url.value=path;
  $('#icon-choice').textContent=iconName(path);
  const thumb=$('#icon-current');
  thumb.hidden=!path;
  if(path)thumb.src=path;
  $$('#icon-library button').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.path===path)));
  $('#icon-picker').open=false;
  updateWindowPreview();
}
$('#icon-auto').onclick=()=>selectIcon('');
function buildIconLibrary(paths){
  const library=$('#icon-library');
  library.replaceChildren();
  for(const [prefix,title] of [['art/schools/','Школы'],['art/winter/','Зимние иллюстрации'],['','Загруженные обложки']]){
    const group=paths.filter(path=>prefix?path.startsWith(prefix):!path.startsWith('art/'));
    if(!group.length)continue;
    const heading=document.createElement('h4');
    heading.textContent=title;
    library.append(heading);
    for(const path of group){
      const button=document.createElement('button');
      button.type='button';
      button.dataset.path=path;
      const image=new Image();
      image.loading='lazy';
      image.alt='';
      image.src=path;
      button.append(image,iconName(path));
      button.onclick=()=>selectIcon(path);
      library.append(button);
    }
  }
}
function showCover(src){
  const preview=$('#gift-preview');
  if(src)preview.src=src;else preview.removeAttribute('src');
  preview.hidden=!src;
  updateWindowPreview();
  $('#gift-remove').hidden=!src;
}
function resetGiftCover(g){
  coverRevision++;imageChange=undefined;fileInput.value='';
  giftForm.querySelector('.primary-button').disabled=false;
  $('#gift-feedback').textContent='';
  showCover(g.image_url);
}
function currentChoices(){
  return gifts.find(g=>g.day===Number(giftForm.elements.day.value))?.choices;
}
function syncGiftMode(){
  const options=currentChoices();
  const panel=$('#choice-report');
  panel.hidden=!options;
  for(const field of ['task_mode','reward','action_label','action_url']){
    giftForm.elements[field].closest('label').hidden=!!options;
  }
  $('#gift-document').closest('.wide').hidden=!!options;
  if(options){
    panel.innerHTML='<strong>Один подарок на выбор · без задания</strong>'+options.map(opt=>
      `<p><a href="${escape(opt.action_url)}" target="_blank" rel="noopener noreferrer">${escape(opt.kind)} · ${escape(opt.title)} ↗</a><br>Получили: <b>${opt.count}</b></p>`
    ).join('');
  }
  while(previewState.options.length>3)previewState.remove(3);
  previewState.options[2].hidden=!!options;
  previewState.options[2].disabled=!!options;
  for(const opt of options||[])previewState.add(new Option('Получено · '+opt.kind,opt.id));
  previewState.value='open';
  const required=giftForm.elements.task_mode.value!=='direct';
  updateWindowPreview();
  giftForm.elements.body.closest('label').hidden=!required;
}
giftForm.elements.active.onchange=giftForm.elements.task_mode.onchange=syncGiftMode;
$('#gift-remove').onclick=()=>{coverRevision++;imageChange='';fileInput.value='';showCover('');giftForm.querySelector('.primary-button').disabled=false};
fileInput.onchange=async()=>{
  const file=fileInput.files[0];if(!file)return;
  const revision=++coverRevision;
  const save=giftForm.querySelector('.primary-button');
  const url=URL.createObjectURL(file);
  save.disabled=true;
  try{
    if(!['image/jpeg','image/webp','image/png'].includes(file.type)||file.size>20*1024*1024)throw Error('Выберите JPG, PNG или WebP до 20 МБ');
    const img=new Image();img.src=url;await img.decode();
    const canvas=document.createElement('canvas');
    const scale=Math.min(1,1000/Math.max(img.width,img.height));
    canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));
    const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);
    let src=canvas.toDataURL('image/jpeg',0.8);
    if(src.length>690000)src=canvas.toDataURL('image/jpeg',0.5);
    if(src.length>690000)throw Error('Изображение слишком большое');
    if(revision!==coverRevision)return;
    imageChange=src.split(',')[1];showCover(src);$('#gift-feedback').textContent='Обложка готова к сохранению';
  }catch(error){if(revision===coverRevision){fileInput.value='';$('#gift-feedback').textContent=error.message}}
  finally{URL.revokeObjectURL(url);if(revision===coverRevision)save.disabled=false}
};
giftForm.onsubmit=async event=>{
  event.preventDefault();
  const g=windowDraft();
  if(!giftScope||giftForm.elements.active.checked){
    for(const key of g.task_mode==='direct'?['title','reward']:['title','body','reward']){
      if(!g[key].trim()){
        windowEditors[key].focus();
        toast('Заполните поле «'+windowEditors[key].getAttribute('aria-label')+'»');
        return;
      }
    }
  }
  g.day=Number(g.day);g.active=giftForm.elements.active.checked;
  if(imageChange!==undefined)g.image=imageChange;
  const save=giftForm.querySelector('.primary-button');
  save.disabled=true;
  try{
    const scope=giftForm.dataset.scope;if(scope!==giftScope||giftForm.hidden)return;
    const file=$('#gift-document').files[0];
    if(file)g.document=await readMailFile(file);
    else if(removeDocument)g.document=null;
    await api('/api/admin/gifts'+scope,'POST',{gift:g});if(scope!==giftScope)return;
    await loadGifts(Number(giftForm.elements.day.value));
    $('#gift-feedback').textContent='Изменения сохранены';
    toast('Окошко сохранено');
  }catch(error){$('#gift-feedback').textContent=error.message;toast(error.message)}
  finally{save.disabled=false}
};
const userSearch=$('#quick-search'), userCount=$('#users-count');
const exportUsers=$('#export-users'), exportFormats=$('#export-formats');
let searchTimer, searchVersion=0, matchedUsers=0, exporting=false;

function toggleFormats(open){
  exportFormats.hidden=!open;
  exportUsers.setAttribute('aria-expanded',String(open));
}
function updateExportButton(){
  exportUsers.disabled=exporting || !matchedUsers;
  exportUsers.querySelector('span').textContent=exporting?'Подготовка…':'Выгрузить';
}
function loadUsers(delay=0){
  clearTimeout(searchTimer);
  const version=++searchVersion, search=userSearch.value.trim();
  matchedUsers=0;
  toggleFormats(false);
  updateExportButton();
  userCount.textContent=search?'Поиск…':'Загружаем аудиторию…';
  $('#users-table').replaceChildren();
  searchTimer=setTimeout(()=>fetchUsers(version,search),delay);
}
async function fetchUsers(version,search){
  try{
    // Keep names and phone numbers out of URLs and access logs.
    const result=search?await api('/api/admin/users','POST',{search}):await api('/api/admin/users');
    if(version!==searchVersion)return;
    const rows=result.users;
    matchedUsers=result.total;
    const count=matchedUsers.toLocaleString('ru-RU');
    userCount.textContent=(search?'Найдено: ':'Всего участников: ')+count+
      (rows.length<matchedUsers?' · Показано: '+rows.length.toLocaleString('ru-RU')+'. В файл попадут все '+count+'.':'');
    renderUsers(rows);
    updateExportButton();
  }catch(error){
    if(version!==searchVersion)return;
    userCount.textContent='Не удалось загрузить аудиторию. '+error.message;
  }
}
function renderUsers(rows){
  const date=new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Moscow',dateStyle:'short',timeStyle:'medium'});
  const stamp=value=>value && Number.isFinite(Date.parse(value))?date.format(new Date(value)):'—';
  $('#users-table').innerHTML=rows.length?rows.map(u=>`
    <tr><td>${escape(u.first_name||'Пользователь')}<small>${u.username?'@'+escape(u.username):'#'+escape(u.telegram_id)}</small></td>
    <td>${escape(u.phone||'—')}</td><td>${stamp(u.agreed)}</td><td>${stamp(u.first_seen)}</td>
    <td>${stamp(u.last_seen)}</td><td>${escape(u.source||'—')}</td><td>${escape(u.campaign||'—')}</td></tr>`).join('')
    :'<tr><td colspan="7">Пользователи не найдены</td></tr>';
}
userSearch.addEventListener('input',()=>loadUsers(250));
exportUsers.onclick=()=>toggleFormats(exportFormats.hidden);
for(const name of ['click','focusin'])document.addEventListener(name,event=>{
  if(!exportFormats.hidden && !event.target.closest('.audience-export'))toggleFormats(false);
});
$('.audience-export').addEventListener('keydown',event=>{
  if(event.key==='Escape'){toggleFormats(false);exportUsers.focus()}
});
for(const button of exportFormats.querySelectorAll('button')){
  button.onclick=async()=>{
    if(exporting || !matchedUsers)return;
    const format=button.dataset.format, search=userSearch.value.trim();
    toggleFormats(false);
    exporting=true;
    updateExportButton();
    try{
      const response=await api('/api/admin/users-export','POST',{format,search},true);
      const blob=await response.blob();
      if(!blob.size || !blob.type.startsWith(format==='csv'?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')){
        throw Error('Сервер не вернул файл');
      }
      const link=document.createElement('a');
      link.href=URL.createObjectURL(blob);
      link.download=response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'uu-audience.'+format;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(()=>URL.revokeObjectURL(link.href),60000);
    }catch(error){toast('Не удалось выгрузить аудиторию. '+error.message)}
    finally{exporting=false;updateExportButton()}
  };
}
let loadingSettings = false;
async function loadSettings() {
  if (loadingSettings) return;
  loadingSettings = true;
  const form = $('#settings-form');
  form.inert = true;
  form.setAttribute('aria-busy','true');
  try {
    cfg = (await api('/api/admin/gifts')).settings;
    fillSettings();
    form.inert = false;
  } catch (error) {
    toast(error.message);
  } finally {
    form.removeAttribute('aria-busy');
    loadingSettings = false;
  }
}
function fillSettings(){let f=$('#settings-form');for(let n of ['campaign_start','campaign_days','brand','welcome_title','welcome_text'])f.elements[n].value=cfg[n]||''}
$('#settings-form').onsubmit=async e=>{e.preventDefault();let f=e.currentTarget,o={};for(let n of ['campaign_start','campaign_days','brand','welcome_title','welcome_text'])o[n]=f.elements[n].value;try{await api('/api/admin/settings','POST',o);toast('Настройки сохранены');await loadAll()}catch(err){toast(err.message)}};
const mailingForm=$('#mailing-form');
const mailEditor=$('#mail-editor');
const mailFiles=[];
const tags={B:'bold',STRONG:'bold',I:'italic',EM:'italic',U:'underline',S:'strikethrough',STRIKE:'strikethrough',A:'text_link'};
function mailContent(editor=mailEditor){
  let message='';
  const entities=[];
  function walk(node,formats){
    if(node.nodeType===Node.TEXT_NODE){
      const offset=message.length;
      const text=node.textContent.replace(/\u00a0/g,' ');
      message+=text;
      if(text.length)for(const format of formats)entities.push({...format,offset,length:text.length});
      return;
    }
    if(node.nodeName==='BR'){message+='\n';return}
    const block=['DIV','P'].includes(node.nodeName);
    if(block && node.previousSibling && !message.endsWith('\n'))message+='\n';
    const type=tags[node.nodeName];
    const active=type?[...formats.filter(f=>f.type!==type),type==='text_link'?{type,url:node.href}:{type}]:formats;
    for(const child of node.childNodes)walk(child,active);
    if(block && node.nextSibling && !message.endsWith('\n'))message+='\n';
  }
  for(const node of editor.childNodes)walk(node,[]);
  return {message,entities};
}
let previewVersion=0, submitting=false;
function showMailSize(){
  $('#mail-samples').replaceChildren();
  const limit=mailFiles.length>1?1024-'Открыть адвент'.length-2:mailFiles.length?1024:4096;
  $('#mail-length').textContent=Array.from(mailContent().message).length+' / '+limit+' символов';
}
mailEditor.oninput=showMailSize;
mailEditor.onpaste=e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'))};
mailEditor.ondrop=e=>e.preventDefault();
function bindFormat(button,editor,changed){
  button.onmousedown=e=>e.preventDefault();
  button.onclick=()=>{
    editor.focus();
    if(button.dataset.variable){document.execCommand('insertText',false,'{'+button.dataset.variable+'}');showMailSize();return}
    let url=null;
    if(button.dataset.format==='createLink'){
      if(!window.getSelection().toString()){toast('Выделите текст ссылки');return}
      url=prompt('Адрес ссылки','https://');
      if(!url)return;
      try{if(!['http:','https:'].includes(new URL(url).protocol))throw Error()}catch{toast('Введите полный адрес ссылки');return}
    }
    document.execCommand('styleWithCSS',false,false);
    document.execCommand(button.dataset.format,false,url);
    changed();
  };
}
for(const button of $$('.mail-tools button'))bindFormat(button,mailEditor,showMailSize);

const previewFrame=$('#window-frame');
const previewState=$('#window-state');
const windowEditors={};
for(const key of ['title','teaser','body','reward']){
  const input=giftForm.elements[key];
  const editor=document.createElement('div');
  editor.className='window-editor';
  editor.contentEditable='true';
  editor.setAttribute('role','textbox');
  editor.setAttribute('aria-multiline','true');
  editor.setAttribute('aria-label',input.parentElement.firstChild.textContent);
  editor.onpaste=mailEditor.onpaste;
  editor.ondrop=mailEditor.ondrop;
  const toolbar=$('#tab-mailings [data-format]').parentElement.cloneNode(true);
  for(const button of toolbar.querySelectorAll('button'))bindFormat(button,editor,updateWindowPreview);
  input.required=false;
  input.hidden=true;
  input.after(toolbar,editor);
  windowEditors[key]=editor;
}
function fillWindowEditors(g){
  const formats=JSON.parse(g.formatting||'{}');
  for(const [key,editor] of Object.entries(windowEditors)){
    editor.innerHTML=formattedText(g[key]||'',formats[key]||[]);
  }
  const url=new URL('index.html?window-preview=1'+(giftScope?'&branch=uteens':''),document.baseURI);
  if(previewFrame.src!==url.href)previewFrame.src=url.href;
}
function windowDraft(){
  const gift=Object.fromEntries(new FormData(giftForm));
  gift.formatting={};
  for(const [key,editor] of Object.entries(windowEditors)){
    const {message,entities}=mailContent(editor);
    gift[key]=message;
    if(entities.length)gift.formatting[key]=entities;
  }
  return gift;
}
function updateWindowPreview(){
  const gift=windowDraft();
  previewState.options[1].disabled=gift.task_mode!=='review';
  if(previewState.selectedOptions[0]?.disabled)previewState.value='open';
  const choices=currentChoices();
  const selected=choices?.find(option=>option.id===previewState.value);
  previewFrame.contentWindow?.previewWindow?.({
    ...gift,day:Number(gift.day),school:gift.host,image_url:$('#gift-preview').getAttribute('src'),
    claimed:!!selected||previewState.value==='claimed',submission_status:previewState.value,
    choices, ...(selected?{teaser:'',category:selected.kind,reward:selected.title,
      action_label:selected.action_label,action_url:selected.action_url}:{} )
  });
}
previewFrame.onload=previewState.onchange=updateWindowPreview;
giftForm.addEventListener('input',updateWindowPreview);
$('#toggle-preview').onclick=event=>{
  const open=$('#window-panel').classList.toggle('visible');
  event.currentTarget.textContent=open?'Вернуться к редактору':'Показать на телефоне';
  event.currentTarget.setAttribute('aria-expanded',String(open));
};
function renderMailFiles(){
  $('#mail-file-list').replaceChildren(...mailFiles.map((file,i)=>{
    const row=document.createElement('li'),remove=document.createElement('button');
    remove.type='button';remove.textContent='Убрать';remove.onclick=()=>{mailFiles.splice(i,1);renderMailFiles()};
    row.append(file.name+' ',remove);return row;
  }));
  showMailSize();
}
$('#mail-files').onchange=e=>{
  const selected=[...mailFiles,...e.target.files];
  e.target.value='';
  if(selected.length>10||selected.some(f=>!f.size)||selected.reduce((sum,f)=>sum+f.size,0)>6*1024*1024){toast('До 10 непустых файлов, суммарно до 6 МБ');return}
  mailFiles.splice(0,mailFiles.length,...selected);renderMailFiles();
};
function readMailFile(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name:file.name,data:reader.result.split(',')[1]});
    reader.onerror=()=>reject(Error('Не удалось прочитать файл '+file.name));
    reader.readAsDataURL(file);
  });
}
showMailSize();
function mailingFilter(){
  return {audience:mailingForm.elements.audience.value,track:mailingForm.elements.track.value,direction:mailingForm.elements.direction.value,
    sources:$('#all-sources').checked?null:$$('#source-options input:checked').map(box=>box.value)};
}
async function previewAudience(showSamples=false){
  $('#mail-samples').replaceChildren();
  const version=++previewVersion;
  $('#send-mailing').disabled=true;
  $('#audience-size').textContent='Подсчитываем получателей…';
  try {
    const payload=mailingFilter();
    if(showSamples===true)Object.assign(payload,mailContent(),{has_files:mailFiles.length>0,file_count:mailFiles.length});
    const {recipients,samples}=await api('/api/admin/broadcast-preview','POST',payload);
    if(version===previewVersion && showSamples===true && payload.message===mailContent().message && payload.has_files===Boolean(mailFiles.length)){
      const files=mailFiles.map(f=>escape(f.name)).join(' · ');
      $('#mail-samples').innerHTML=samples.length?samples.map((sample,i)=>`<article><small>Участник ${i+1}</small><p>${campaignText(sample)}</p><small>${files}</small></article>`).join(''):escape(!recipients?'В этом сегменте пока никого нет.':files||'Добавьте текст сообщения.');
    }
    if(version!==previewVersion)return;
    $('#audience-size').textContent='Получателей: '+recipients;
    $('#send-mailing').disabled=submitting||(recipients===0 && timing.value!=='later');
  } catch(error){if(version===previewVersion)$('#audience-size').textContent=error.message}
}
async function loadSources(){
  try{
    const {sources,tracks,directions}=await api('/api/admin/mailing-sources');
    for(const [name,items] of [['track',tracks.map(t=>[t.key,t.name])],['direction',directions.map(d=>[d,d])]]){
      const select=mailingForm.elements[name],previous=select.value;
      select.length=1;
      for(const [value,title] of items)select.add(new Option(title,value,false,value===previous));
    }
    const selected=new Set(mailingFilter().sources||[]);
    const options=$('#source-options');
    options.replaceChildren();
    for(const source of sources){
      const label=document.createElement('label'), box=document.createElement('input');
      label.className='check-label';box.type='checkbox';box.value=source;
      box.checked=selected.has(source);
      label.append(box,source||'Без метки');options.append(label);
    }
    options.hidden=$('#all-sources').checked;
    await previewAudience();
  }catch(error){$('#audience-size').textContent=error.message;$('#send-mailing').disabled=true}
}
$('#source-picker').onchange=()=>{
  $('#source-options').hidden=$('#all-sources').checked;
  previewAudience();
};
$('#mail-preview').onclick=()=>previewAudience(true);
for(const name of ['audience','track','direction'])mailingForm.elements[name].onchange=previewAudience;
const timing=$('#mail-timing'),sendTime=$('#mail-time');
timing.onchange=()=>{
  const later=timing.value==='later';$('#mail-time-label').hidden=!later;sendTime.required=later;
  $('#send-mailing').textContent=later?'Запланировать':'Отправить рассылку ↗';previewAudience();
};
let editingCampaign;
$('#campaign-history').onclick=async e=>{
  const id=Number(e.target.dataset.edit||e.target.dataset.cancel);if(!id)return;
  try{
    if(e.target.dataset.cancel){
      if(!confirm('Отменить запланированную рассылку?'))return;
      await api('/api/admin/schedule-cancel','POST',{id});await loadAll();return;
    }
    editingCampaign=summary.campaigns.find(c=>c.id===id);
    $('#edit-time').value=new Date((editingCampaign.scheduled_at+10800)*1000).toISOString().slice(0,16);
    $('#edit-message').innerHTML=campaignText(editingCampaign);$('#schedule-dialog').showModal();
  }catch(error){toast(error.message)}
};
$('#edit-message').onpaste=e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'))};
$('#edit-close').onclick=()=>$('#schedule-dialog').close();
$('#schedule-form').onsubmit=async e=>{
  e.preventDefault();
  try{await api('/api/admin/schedule-edit','POST',{id:editingCampaign.id,schedule:$('#edit-time').value,...mailContent($('#edit-message'))});
    $('#schedule-dialog').close();await loadAll();toast('Расписание обновлено');
  }catch(error){toast(error.message)}
};
mailingForm.onsubmit=async event=>{
  event.preventDefault();
  if(submitting)return;
  submitting=true;$('#send-mailing').disabled=true;
  try{
    const filter=mailingFilter();
    const content=mailContent(), files=[...mailFiles];
    if(!content.message.trim()&&!files.length){toast('Введите сообщение или прикрепите файл');return}
    if(Array.from(content.message).length>(files.length?1024:4096)){toast('Сократите текст рассылки');return}
    const schedule=timing.value==='later'?sendTime.value:null;
    const payload={...filter,schedule,title:mailingForm.elements.title.value,...content};
    const segment=mailingForm.elements.audience.selectedOptions[0].textContent;
    const names=filter.sources===null?'Все источники':filter.sources.map(s=>s||'Без метки').join(', ');
    const {recipients}=await api('/api/admin/broadcast-preview','POST',filter);
    if(!recipients&&!schedule){toast('Нет получателей');return}
    const extra=['track','direction'].filter(n=>filter[n]).map(n=>mailingForm.elements[n].selectedOptions[0].textContent);
    if(!confirm([segment,names,...extra].join(' · ')+'\nПолучателей: '+recipients+(schedule?' сейчас. Запланировать на '+schedule.replace('T',' ')+' МСК?':'. Отправить рассылку?')))return;
    payload.files=await Promise.all(files.map(readMailFile));
    const d=await api('/api/admin/broadcast','POST',payload);
    toast(d.mode==='scheduled'?'Рассылка запланирована':d.mode==='preview'?d.message:'Рассылка поставлена в очередь. Получателей: '+d.recipients);
    summary=await api('/api/admin/summary?view=dashboard');renderSummary();
  }catch(error){toast(error.message)}finally{submitting=false;previewAudience()}
};
function escape(s){return String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}


const flowForm = $('#flow-form');
let flowReady = false;
function appendStep(step = {text:'', button:''}) {
  const box = document.createElement('fieldset');
  box.innerHTML = '<label>Сообщение<textarea required maxlength="4000" rows="5"></textarea></label><label>Текст кнопки<input required maxlength="64"></label><button type="button">Удалить шаг</button>';
  box.querySelector('textarea').value = step.text;
  box.querySelector('input').value = step.button;
  box.querySelector('button').onclick = () => box.remove();
  $('#flow-steps').append(box);
}
async function loadFlow() {
  if (flowReady) return;
  try {
    const {steps} = await api('/api/admin/flow');
    $('#flow-steps').replaceChildren();
    steps.forEach(appendStep);
    flowReady = true;
  } catch (error) { toast(error.message); }
}
document.querySelector('[data-tab="flow"]').addEventListener('click',loadFlow);
$('#flow-add').onclick = () => { if(flowReady && flowForm.querySelectorAll('fieldset').length < 12) appendStep(); };
flowForm.onsubmit = async event => {
  event.preventDefault();
  if (!flowReady) return;
  const steps = Array.from(flowForm.querySelectorAll('fieldset'), box => ({
    text: box.querySelector('textarea').value.trim(), button: box.querySelector('input').value.trim()
  }));
  try { await api('/api/admin/flow','POST',{steps}); toast('Сценарий сохранён'); }
  catch (error) { toast(error.message); }
};
async function loadReviews(){
  const list=$('#reviews');
  try {
    const scope=$('#review-branch').value;const {items}=await api('/api/admin/submissions'+scope);if(scope!==$('#review-branch').value)return;
    list.replaceChildren();
    if(!items.length) list.textContent='Работ на проверку пока нет.';
    for(const item of items){
      const row=document.createElement('article');
      const title=document.createElement('p');
      title.textContent='Окошко '+item.day+' · '+item.first_name;
      const link=document.createElement('a');
      link.textContent=item.answer;
      link.href=item.answer;
      link.target='_blank';
      link.rel='noopener noreferrer';
      row.append(title,link);
      for(const [status,label] of [['approved','Выдать подарок'],['retry','Вернуть на доработку']]){
        const button=document.createElement('button');
        button.textContent=label;
        button.onclick=async()=>{
          try{await api('/api/admin/review'+scope,'POST',{...item,status});await loadReviews()}
          catch(error){toast(error.message)}
        };
        row.append(button);
      }
      list.append(row);
    }
  } catch(error){toast(error.message)}
}
$('#review-branch').onchange=$('#reload-reviews').onclick=loadReviews;

setInterval(async()=>{
  if (!key || document.hidden || !summary?.campaigns?.some(c=>c.status==='sending')) return;
  try {summary=await api('/api/admin/summary?view=dashboard');renderHistory()} catch {}
},5000);

const schoolSource = $('#school-source');
const schoolLink = $('#school-link');
function updateSchoolLink() {
  const link = new URL('https://t.me/uuadvent_bot');
  link.searchParams.set('start', 's-' + schoolSource.value + '_c-advent2026');
  schoolLink.value = link.href;
}
schoolSource.addEventListener('change', updateSchoolLink);
updateSchoolLink();
$('#copy-school-link').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(schoolLink.value);
    toast('Ссылка скопирована');
    api('/api/admin/copy','POST',{school:schoolSource.value}).catch(e=>toast(e.message));
  } catch {
    schoolLink.focus();
    schoolLink.select();
    toast('Ссылка выделена. Выберите «Копировать».');
  }
});

const auditNames={
  login:'Вход',logout:'Выход',session:'Открытие панели',summary:'Обзор',analytics:'Аналитика','uteens-analytics':'Аналитика Uteens',
  submissions:'Очередь работ','mailing-sources':'Источники рассылок',users:'Аудитория','users-export':'Выгрузка аудитории',
  funnel:'Воронка участника',gifts:'Окошки','teen-day':'Новое окошко Uteens',flow:'Сценарий бота',settings:'Настройки',review:'Проверка работы',
  broadcast:'Рассылка','broadcast-preview':'Расчёт аудитории',accounts:'Аккаунты',audit:'Журнал',
  navigation:'Переход в раздел',copy:'Копирование школьной ссылки'
};
let auditCursor=0;
async function loadAudit(append=false){
  const result=await api('/api/admin/audit?before='+(append?auditCursor:0));
  const list=$('#audit-list');
  if(!append)list.replaceChildren();
  for(const entry of result.items){
    const row=list.insertRow();
    const verb=entry.method==='GET'?'Просмотр · ':['flow','settings','gifts'].includes(entry.action)?'Изменение · ':entry.action==='accounts'?'Создание · ':'';
    for(const text of [new Date(entry.at).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'}),entry.actor,
      verb+(auditNames[entry.action]||entry.action)+(entry.detail?' · '+entry.detail:''),entry.status<400?'Успешно':'Ошибка '+entry.status]){
      row.insertCell().textContent=text;
    }
    auditCursor=entry.id;
  }
  $('#audit-more').hidden=!result.more;
}
async function loadAccess(){
  try{
    const {accounts}=await api('/api/admin/accounts');
    $('#account-list').replaceChildren(...accounts.map(a=>{
      const li=document.createElement('li');li.textContent=a.name+' · '+(a.owner?'Владелец':'Сотрудник');return li;
    }));
    await loadAudit();
  }catch(error){toast(error.message)}
}
$('#account-create').onsubmit=async e=>{
  e.preventDefault();const form=e.currentTarget;
  try{await api('/api/admin/accounts','POST',Object.fromEntries(new FormData(form)));form.reset();toast('Аккаунт создан');await loadAccess()}
  catch(error){toast(error.message)}
};
$('#audit-refresh').onclick=()=>loadAudit().catch(e=>toast(e.message));
$('#audit-more').onclick=()=>loadAudit(true).catch(e=>toast(e.message));

async function restoreLogin(){
  const old=localStorage.getItem('advent-admin-key');
  localStorage.removeItem('advent-admin-key');
  try{
    if(key)showPanel(await api('/api/admin/session'));
    else if(old)await signIn('',old);
  }catch(error){toast(error.message)}
}
restoreLogin();
