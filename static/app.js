const tg = window.Telegram?.WebApp;
const $ = selector => document.querySelector(selector);
const pages = ['today','calendar','collection'];
let state, page='today', selectedDay, featured, refreshId=0, submitting=false;
const sheet=$('#sheet');
const teenCalendar=new URLSearchParams(location.search).get('branch')==='uteens';
const switchCalendar=$('#calendar-switch');
// Keep the marker through failed requests and reloads until /me succeeds.
let switchedFromMain=teenCalendar && new URLSearchParams(location.search).get('via')==='main';
if(!teenCalendar) switchCalendar.addEventListener('click',()=>{
  const target=new URL(switchCalendar.href);
  target.searchParams.set('via','main');
  switchCalendar.href=target.href;
});
function confirmCalendarSwitch(){
  switchedFromMain=false;
  const clean=new URL(location.href);
  clean.searchParams.delete('via');
  try{history.replaceState(history.state,'',clean)}catch{/* Embedded browser without History API */}
}
if(teenCalendar){
  document.documentElement.classList.add('uteens');
  document.title='Адвент для школьников · Uteens';
  const teenLogo=new Image(139,54);
  teenLogo.src='art/uteens-logo.png';
  teenLogo.alt='Uteens';
  teenLogo.className='uteens-logo';
  const wordmark=document.createElement('div');
  wordmark.className='teen-wordmark';
  wordmark.append(teenLogo);
  document.querySelector('header .uu-wordmark').replaceWith(wordmark);
  document.querySelector('header span').textContent='Адвент для школьников';
  switchCalendar.href='?section=today';
  switchCalendar.querySelector('b').textContent='Основной адвент';
  switchCalendar.querySelector('span').textContent='UU ↗';
  $('#hero-title').textContent='Творческий адвент';
  $('#hero-info').textContent='Для школьников и подростков';
  $('#calendar h1').textContent='Календарь';
  $('#calendar>small').hidden=true;
  $('#collection>small').hidden=true;
  $('#task small').textContent='Задание';
  $('#reward-wrap small').textContent='Твой подарок';
  document.querySelectorAll('nav i').forEach(icon=>icon.setAttribute('aria-hidden','true'));
}
if(location.hash.includes('tgWebAppData='))switchCalendar.hash=location.hash;
const number=day=>String(day).padStart(2,'0');
const winterArt = ['cinema','case','column','education','record','gamepad','sculpture','design','stars','fashion','bracelet','nib','music','chair','camera'];
function art(day){
  const gift=getGift(day);
  if(gift?.icon_url)return gift.icon_url;
  if(gift?.image_url)return gift.image_url;
  return 'art/winter/'+winterArt[(day-1)%winterArt.length]+'.webp';
}
const drafts=new Map();
const getGift=day=>state?.gifts.find(g=>g.day===day);
const status=g=>g.claimed?'Получено':g.submission_status==='pending'?'На проверке':g.submission_status==='retry'?'На доработку':g.unlocked?'Доступно':'Закрыто';
const actionable=g=>g.unlocked&&!g.claimed&&g.submission_status!=='pending';
tg?.ready();tg?.expand();
if(tg?.isVersionAtLeast?.('6.1')){tg.setHeaderColor(teenCalendar?'#1e1e1e':'#090618');tg.setBackgroundColor(teenCalendar?'#f4f4f4':'#080618')}
let switchRequest;
function api(path,body){
  if(path!=='me'||!switchedFromMain)return requestApi(path,body);
  // The foreground and retry handlers can fire together.
  if(!switchRequest){
    switchRequest=requestApi(path,body,true).then(data=>{
      confirmCalendarSwitch();
      return data;
    }).finally(()=>{switchRequest=null});
  }
  return switchRequest;
}
async function requestApi(path,body,viaMain=false){
  const url=new URL('api/'+path,document.baseURI);if(teenCalendar)url.searchParams.set('branch','uteens');
  if(viaMain)url.searchParams.set('via','main');
  const res=await fetch(url,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||''},...(body?{body:JSON.stringify(body)}:{})});
  const data=await res.json();
  if(!res.ok)throw Object.assign(Error(data.error||'Не удалось загрузить календарь'),{code:data.code});
  return data;
}
function dateFor(day){
  const start=state.settings.campaign_start;
  const ms=Date.parse(start+'T12:00:00+03:00')+(day-1)*86400000;
  return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',timeZone:'Europe/Moscow'}).format(ms);
}
function navigate(target){
  page=target;
  pages.forEach(name=>$('#'+name).hidden=name!==page);
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.page===page?'page':'false'));
  if(target==='today')fitHero();
  syncBack();window.scrollTo(0,0);
}
function syncBack(){
  if(!tg?.isVersionAtLeast?.('6.1'))return;
  if(sheet.open||page!=='today')tg.BackButton.show();else tg.BackButton.hide();
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>navigate(b.dataset.page));
tg?.BackButton?.onClick(()=>$('#invite-sheet').open?$('#invite-sheet').close():sheet.open?sheet.close():navigate('today'));
function element(tag,text){
  const node=document.createElement(tag);if(text!=null)node.textContent=keepTogether(String(text));return node;
}
function sculpture(day){
  const image=element('img');image.src=art(day);image.alt='';return image;
}
const landingSchools=[
  ['МАРШ','march','Архитектурная школа'],
  ['School of Education','education'],
  ['Scream School','scream','Школа компьютерной графики'],
  ['MSCA','msca','Московская школа современного искусства'],
  ['МКТ','mkt','Московский креативный техникум'],
  ['Британская высшая школа дизайна','bhsad','Британка'],
  ['Uteens','uteens','Ютинс'],
  ['Unika','unika','Уника'],
  ['MMS','mms','Московская школа музыки'],
  ['Moscow Film School','mfs','Московская школа кино']
];
function schoolFor(g){
  const host=g.school?.trim().toLowerCase();
  return host?landingSchools.find(names=>names.some(n=>n.toLowerCase()===host)):landingSchools[g.day-1];
}
function schoolDoor(g){
  const host=g.school?.trim();
  const school=schoolFor(g);
  const name=host||school?.[0]||'Universal University';
  const button=element('button');
  button.className='door school-door';button.disabled=!g.unlocked;
  const image=element('img');image.alt='';image.loading='lazy';
  image.src=g.icon_url||(school?'art/schools/'+school[1]+'.webp':g.image_url||'art/uu-header.png');
  const label=element('span',name);
  label.append(element('em',g.missed?'Пропущено':g.unlocked?status(g):dateFor(g.day)+' · Закрыто'));
  button.append(element('small',number(g.day)),image,label);
  button.onclick=()=>openGift(g.day);
  return button;
}
// Replace whitespace one-for-one so UTF-16 formatting offsets remain valid.
function keepTogether(text){
  return text.replace(/([а-яё]|во|со|ко|на|по|из|за|до|от|об|не|ни|для|без|при|про|под|над|обо|или|но|из-за|из-под|через|перед|of|[–—])([ \t]+)(?=\S)/giu,
    (match,word,space,index)=>index&&!/[\s(«“]/.test(text[index-1])?match:word+'\u00a0'.repeat(space.length));
}
function typesetLabels(selector){
  document.querySelectorAll(selector).forEach(node=>{
    node.textContent=keepTogether(node.textContent);
  });
}
function fitHero(){
  const hero=$('.hero');
  if(!hero.offsetWidth)return;
  hero.classList.remove('wide-title');
  const title=$('#hero-title');
  title.style.width='min-content';
  const wide=title.offsetWidth>title.parentElement.clientWidth;
  title.style.width='';
  hero.classList.toggle('wide-title',wide);
}
window.addEventListener('resize',fitHero);
function teenDoor(g){
  const button=element('button');
  button.className='door teen-door';button.disabled=!g.unlocked;
  const poster=element('div');poster.className='teen-poster';
  poster.dataset.day=number(g.day);
  poster.append(sculpture(g.day));
  const copy=element('div');copy.className='teen-caption';
  copy.append(element('small','День '+number(g.day)+(g.school?' · '+g.school:'')),element('strong',g.title),
    element('em',g.missed?'Пропущено':g.unlocked?status(g):dateFor(g.day)));
  button.append(poster,copy);button.onclick=()=>openGift(g.day);
  return button;
}
function homeAnnouncement(gift){
  if(gift.submission_status==='pending')return 'Твоя работа на проверке.';
  const source=gift.teaser?.trim()||gift.category?.trim()||'';
  const firstLine=source.split(/\r?\n/,1)[0].replace(/\*\*(.*?)\*\*/g,'$1').replace(/\\$/,'').trim();
  if(firstLine.length<=100)return firstLine;
  const excerpt=firstLine.slice(0,100).replace(/\s+\S*$/,'').trimEnd();
  return excerpt.length && excerpt.length<100 ? excerpt+'…' : 'Открой окошко, чтобы узнать подробности.';
}
function renderTeenToday(gifts,earned,next){
  const cover=featured||next||earned[earned.length-1];
  $('#hero-art').hidden=false;
  $('#hero-art').src=cover?.image_url||'art/winter/tree.webp';
  $('#hero-label').textContent=featured?'День '+number(featured.day)+(featured.school?' · '+featured.school:''):'Адвент Uteens';
  $('#hero-title').textContent=featured?.title||(next?'До следующего окошка':earned.length?'Подарки собраны':'Скоро открытие');
  $('#hero-info').textContent=featured?homeAnnouncement(featured):
    next?'Следующее окошко откроется '+dateFor(next.day)+'.':earned.length?'Всё, что ты получил, хранится в коллекции.':'ВО, МКТ и Uteens готовят первые задания.';
  $('#hero-action').hidden=!gifts.length;
  $('#hero-action').textContent=featured?(featured.submission_status==='pending'?'Посмотреть статус':featured.submission_status==='retry'?'Доработать задание':featured.task_mode==='direct'?'Открыть подарок':'Посмотреть задание'):earned.length?'Мои подарки':'Календарь';
  $('#calendar').classList.toggle('awaiting-windows',!gifts.length);
  $('#calendar-info').textContent=gifts.length?'Открыто '+gifts.filter(g=>g.unlocked).length+' из '+gifts.length:'Здесь появятся задания ВО, МКТ и Uteens.';
}
function render(){
  const gifts=state.gifts, earned=gifts.filter(g=>g.claimed), next=gifts.find(g=>g.day>state.available_days&&!g.unlocked);
  featured=gifts.find(g=>g.day===state.available_days&&actionable(g))||gifts.find(actionable)||gifts.find(g=>g.unlocked&&!g.claimed);
  $('#hero-art').hidden=teenCalendar&&!featured?.image_url;
  $('#hero-art').src=featured?.image_url||'art/winter/tree.webp';
  $('#hero-label').textContent=featured?'ОКОШКО '+number(featured.day)+' / '+number(state.settings.campaign_days):'ТВОЙ АДВЕНТ';
  $('#hero-title').textContent=featured?.title||(next?'На сегодня всё':earned.length?'Твои открытия':teenCalendar?'Творческий адвент':'Адвент');
  $('#hero-info').textContent=featured?homeAnnouncement(featured):next?'Следующее окошко откроется '+dateFor(next.day)+'.':state.settings.welcome_text;
  $('#hero-action').textContent=featured?(featured.submission_status==='pending'?'Посмотреть статус':featured.submission_status==='retry'?'Доработать задание':featured.choices?'Выбрать подарок':featured.task_mode==='direct'?'Получить подарок':'Открыть задание')+' ↗':earned.length?'К подаркам ↗':'К календарю ↗';
  $('#hero-action').disabled=false;
  $('#hero-action').onclick=()=>featured?openGift(featured.day):navigate(earned.length?'collection':'calendar');
  $('.progress').hidden=teenCalendar&&!gifts.length;
  $('#score').textContent=earned.length+' из '+gifts.length+' получено';
  $('#segments').replaceChildren(...gifts.map(g=>{const bar=element('i');if(g.claimed)bar.className='done';return bar}));
  $('#next-block').hidden=!next;
  if(next){$('#next-title').textContent=next.title;$('#next-date').textContent=dateFor(next.day)+' · 00:00 МСК'}
  $('#calendar-info').textContent=teenCalendar&&!gifts.length?'Школы готовят задания. Первое опубликованное окошко появится здесь.':'Доступно окошек: '+gifts.filter(g=>g.unlocked).length+' из '+gifts.length;
  $('#doors').replaceChildren(...gifts.map(g=>{
    return teenCalendar?teenDoor(g):schoolDoor(g);
  }));
  const first=Math.max(0,gifts.findIndex(g=>g.day===(featured?.day||next?.day))-1);
  $('#peek').hidden=!gifts.length;
  $('#peek-doors').replaceChildren(...Array.from($('#doors').children).slice(first,first+3).map((button,i)=>{
    const copy=button.cloneNode(true);copy.onclick=()=>openGift(gifts[first+i].day);return copy;
  }));
  if(teenCalendar){
    renderTeenToday(gifts,earned,next);
  }
  if(gifts.length && !next && !featured && state.available_days>gifts[gifts.length-1].day){
    $('#hero-title').textContent='Адвент завершён';
    $('#hero-info').textContent=earned.length?'Твои подарки сохранены в коллекции.':'Все окошки уже закрыты.';
  }
  typesetLabels('#hero-title,#hero-info,#hero-label,#hero-action,#next-title,#calendar-info,#score');
  fitHero();
  $('#all-days').onclick=()=>navigate('calendar');
  const rewards=$('#rewards');rewards.replaceChildren();
  for(const g of earned){
    const row=element('button');row.className='row';row.append(sculpture(g.day),element('b',g.reward||g.title),element('span','↗'));row.onclick=()=>openGift(g.day);rewards.append(row);
  }
  if(!earned.length){
    const empty=element('div');empty.className='empty';const link=element('button','В календарь');link.className='secondary';link.onclick=()=>navigate('calendar');
    empty.append(element('strong','Здесь будут твои подарки'),element('p','Открой доступное окошко и забери подарок. Он останется здесь.'),link);rewards.append(empty);
  }
}
// Preserve editorial line breaks. Split long unformatted prose at sentence boundaries.
function formatWindowText(value){
  const text=(value||'').trim();
  if(text.length<240||text.includes('\n')||!window.Intl?.Segmenter)return text;
  const paragraphs=[];
  let paragraph='';
  for(const {segment} of new Intl.Segmenter('ru',{granularity:'sentence'}).segment(text)){
    paragraph+=segment;
    if(paragraph.length>=125){
      paragraphs.push(paragraph.trim());
      paragraph='';
    }
  }
  if(paragraph.trim())paragraphs.push(paragraph.trim());
  return paragraphs.join('\n\n');
}
const choiceList = $('#gift-choices');
let choiceDraft = null;

function renderChoices(g) {
  const choosing = !g.claimed && !!g.choices?.length;
  choiceList.hidden = !choosing;
  sheet.classList.toggle('choosing', choosing);
  choiceList.replaceChildren();
  if (!choosing) return;
  const action = $('#gift-action');
  const select = option => {
    choiceDraft = option.id;
    action.disabled = submitting;
    action.textContent = option.id === 'lecture' ? 'Забрать лекцию' : 'Забрать гайд';
    for (const row of choiceList.children) {
      row.classList.toggle('picked', row.querySelector('input').checked);
    }
  };
  action.disabled = true;
  action.textContent = 'Сначала выбери подарок';
  $('#claim-note').textContent = 'После получения изменить выбор нельзя.';
  for (const option of g.choices) {
    const card = element('div');
    card.className = 'choice-card';
    const label = element('label');
    const radio = element('input');
    radio.type = 'radio';
    radio.name = 'gift-choice';
    radio.value = option.id;
    radio.checked = choiceDraft === option.id;
    radio.onchange = () => select(option);
    const art = element('img');
    art.src = option.id === 'lecture' ? 'art/winter/cinema.webp' : 'art/winter/nib.webp';
    art.alt = '';
    label.append(art, element('small', option.kind), radio,
      element('strong', keepTogether(option.title)), element('span', keepTogether(option.caption)));
    const details = element('details');
    details.append(element('summary', option.id === 'lecture' ? 'О лекции' : 'Что внутри'),
      element('p', keepTogether(option.description)));
    card.append(label, details);
    choiceList.append(card);
  }
  const previous = g.choices.find(option => option.id === choiceDraft);
  if (previous) select(previous);
}

function drawSheet(g){
  const direct=g.task_mode==='direct';
  const pending=!direct&&g.submission_status==='pending';
  const school=teenCalendar?null:schoolFor(g);
  const host=g.school?.trim()||school?.[0]||(teenCalendar?'Uteens':'Universal University');
  const category=g.category?.trim();
  const title=g.title.trim();
  $('#modal-category').textContent=host;
  $('#modal-day').textContent=number(g.day);
  $('#sheet-art').src=g.icon_url||g.image_url||(school?'art/schools/'+school[1]+'.webp':art(g.day));
  $('#modal-topic').textContent=category&&category!==title&&category!==host?category:'';
  for(const key of ['title','teaser','body','reward']){
    const node=$('#modal-'+key);
    const text=g[key]||'';
    const entities=g.formatting?.[key];
    if(entities?.length)node.innerHTML=formattedText(keepTogether(text),entities);
    else node.textContent=keepTogether(['teaser','body'].includes(key)?formatWindowText(text):text.trim());
  }
  $('#task').hidden=g.claimed||direct;
  $('#response-wrap').hidden=g.claimed||pending||direct;$('#response-label').textContent=g.task_mode==='review'?'Ссылка на твою работу':'Твой ответ';
  const reward=g.reward?.trim();
  $('#reward-wrap').hidden=!g.claimed||!reward||(reward===title&&!g.formatting?.reward?.length);
  $('#claim-note').textContent=g.claimed?'Сохранено в разделе «Подарки».':pending?'Работа на проверке. После одобрения подарок появится здесь.':g.submission_status==='retry'?'Работу вернули на доработку. Пришли новую ссылку.':'';
  if(g.claimed && g.document_status){
    const status={sent:'Файл отправлен в чат с ботом.',queued:'Файл в очереди на отправку в чат.',inflight:'Бот отправляет файл в чат.',failed:'Не удалось отправить файл в чат.'};
    if(status[g.document_status])$('#claim-note').textContent+=' '+status[g.document_status];
  }
  $('#gift-action').hidden=pending||(g.claimed&&!g.action_url);$('#gift-action').disabled=submitting;
  $('#gift-action').textContent=g.claimed?(g.action_label||'Открыть подарок'):direct?'Получить подарок':g.task_mode==='review'?'Отправить на проверку':'Отправить и получить подарок';
  renderChoices(g);
  typesetLabels('#modal-category,#modal-topic,#response-label,#claim-note,#gift-action');
}
function openGift(day){
  const gift=getGift(day);if(!gift?.unlocked)return;
  choiceDraft=null;selectedDay=day;drawSheet(gift);$('#task-answer').value=drafts.get(day)||'';
  sheet.showModal();sheet.scrollTop=0;syncBack();
  api('event',{event:'gift_open',day}).catch(error=>{
    if(error.code==='window_closed')refresh();
    if(selectedDay===day && !gift.claimed){
      $('#claim-note').textContent='Не удалось сохранить открытие. Открой окошко ещё раз до полуночи по Москве.';
    }
  });
}
$('#task-answer').oninput=e=>drafts.set(selectedDay,e.target.value);
$('.close').onclick=()=>sheet.close();
sheet.onclick=e=>{if(e.target===sheet)sheet.close()};
sheet.onclose=()=>{selectedDay=null;syncBack()};
$('#gift-action').onclick=async()=>{
  const g=getGift(selectedDay);if(!g||submitting)return;
  if(g.claimed){if(g.action_url){api('event',{event:'cta_click',day:g.day}).catch(()=>{});try{if(tg?.initData&&tg.openLink)tg.openLink(g.action_url);else window.open(g.action_url,'_blank','noopener')}catch{window.open(g.action_url,'_blank','noopener')}}return}
  const answer=$('#task-answer').value.trim();
  if(g.task_mode!=='direct'&&!answer){$('#claim-note').textContent='Добавь ответ, чтобы отправить задание.';$('#task-answer').focus();return}
  if(g.choices && !g.choices.some(option=>option.id===choiceDraft))return;
  const payload=g.choices?{day:g.day,choice:choiceDraft}:{day:g.day,answer};
  submitting=true;$('#gift-action').disabled=true;choiceList.disabled=true;
  try{
    await api('tasks/submit',payload);
    drafts.delete(g.day);
    await refresh();
    if(selectedDay===g.day && g.choices)sheet.scrollTop=0;
  }catch(error){
    if(error.code==='already_chosen')await refresh();
    if(selectedDay===g.day)$('#claim-note').textContent=error.message;
  }finally{
    submitting=false;
    choiceList.disabled=false;
    $('#gift-action').disabled=!choiceList.hidden&&!choiceList.querySelector('input:checked');
  }
};
async function refresh(){
  const seq=++refreshId;
  try{
    const data=await api('me');if(seq!==refreshId)return;
    state=data;$('#calendar-switch').hidden=false;render();
    if(entryDay!==null){
      const gift=getGift(entryDay);entryDay=null;
      if(gift?.claimed)navigate('collection');
      else if(gift?.unlocked)openGift(gift.day);
    }
    if(sheet.open){const g=getGift(selectedDay);if(g?.unlocked)drawSheet(g);else sheet.close()}
  }catch(error){
    if(seq!==refreshId)return;
    if(error.code==='phone_required'){
      state=null;
      if(sheet.open)sheet.close();
      navigate('today');
      $('#hero-title').textContent='Поделись контактом';
      $('#hero-info').textContent=error.message;
      $('#hero-action').disabled=false;
      $('#hero-action').textContent='Вернуться в бот';
      $('#hero-action').onclick=()=>tg?.initData?tg.close():location.assign('https://t.me/uuadvent_bot');
      for(const selector of ['nav','.progress','#peek','#next-block','#calendar-switch'])$(selector).hidden=true;
      return;
    }
    if(state){$('#toast').textContent='Не удалось обновить календарь';setTimeout(()=>$('#toast').textContent='',3000);return}
    const inTelegram=!!tg?.initData;
    $('#hero-info').textContent=inTelegram?'Не удалось загрузить твой календарь. Попробуй ещё раз.':'Открой календарь в боте, чтобы выполнять задания и сохранять подарки.';
    $('#hero-action').disabled=false;$('#hero-action').textContent=inTelegram?'Повторить':'Открыть в Telegram ↗';
    $('#hero-action').onclick=inTelegram?refresh:()=>location.assign('https://t.me/uuadvent_bot');
    $('nav').hidden=true;$('.progress').hidden=true;
  }
  if(state){$('nav').hidden=false;$('.progress').hidden=teenCalendar&&!state.gifts.length}
}
let entryDay=Number(new URLSearchParams(location.search).get('day')) || null;
const entrySection=new URLSearchParams(location.search).get('section') || location.hash.slice(1);
if(window.parent!==window&&new URLSearchParams(location.search).get('window-preview')==='1'){
  $('main').hidden=true;
  sheet.querySelector('article').inert=true;
  sheet.onclick=null;
  sheet.oncancel=event=>event.preventDefault();
  window.previewWindow=gift=>{
    const changed=state?.gifts[0].day!==gift.day;
    state={gifts:[gift]};
    drawSheet(gift);
    if(!sheet.open)sheet.showModal();
    if(changed)sheet.scrollTop=0;
  };
}else{
  navigate(pages.includes(entrySection)?entrySection:'today');
  refresh();
  scheduleMidnight();
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
}
function scheduleMidnight(){
  const now=Date.now(), day=86400000, offset=3*3600000;
  setTimeout(()=>{refresh();scheduleMidnight()},day-(now+offset)%day+200);
}

function useTelegramLink(id, open) {
  const link = document.getElementById(id);
  link.addEventListener('click', event => {
    if (!tg?.initData || !open) return;
    try {
      open.call(tg, link.href);
      event.preventDefault();
    } catch {
      // Older clients can follow the ordinary HTTPS link.
    }
  });
}
useTelegramLink('wish-choose', tg?.openLink);
useTelegramLink('certificate-link', tg?.openLink);
const inviteSheet = $('#invite-sheet');
const styles = $('#invite-styles');
const inviteSend = $('#invite-send');
const fallback = $('#invite-fallback');
const statusLine = $('#invite-status');
const attributedBot = 'https://t.me/uuadvent_bot?start=s-sharing_c-advent2026';
let invites, preparedId, revision = 0;
const prepared = new Map();

function plainInvite() {
  preparedId = null;
  fallback.hidden = false;
  statusLine.textContent = 'В сообщении будет текст и ссылка на бота.';
}

async function previewInvite(style) {
  const request = ++revision;
  const invite = invites[style];
  $('#invite-text').textContent = invite.text;
  $('#invite-link').textContent = invite.link;
  fallback.href = 'https://t.me/uuadvent_bot?start=wishinvite-' + style;
  const share = new URL('https://t.me/share/url');
  share.searchParams.set('url', attributedBot);
  share.searchParams.set('text', invite.text);
  inviteSend.href = share.href;
  plainInvite();
  if (!tg?.initData || !tg?.isVersionAtLeast?.('8.0') || !tg.shareMessage) return;
  const cached = prepared.get(style);
  if (cached && cached.until > Date.now()) {
    preparedId = cached.id;
  } else {
    try {
      const result = await api('wishlist/invite',{style});
      if (!result.id) return;
      prepared.set(style,{id:result.id,until:Date.now()+60000});
      if (revision !== request) return;
      preparedId = result.id;
    } catch { return; }
  }
  fallback.hidden = true;
  statusLine.textContent = '';
}

$('#wish-share').onclick = async () => {
  try {
    if (!invites) {
      const response = await fetch(new URL('wish-invites.json',document.baseURI));
      if (!response.ok) throw Error();
      invites = await response.json();
      for (const [value,invite] of Object.entries(invites)) {
        const label = document.createElement('label');
        const radio = document.createElement('input');
        radio.type = 'radio';
        radio.name = 'invite-tone';
        radio.value = value;
        radio.checked = !styles.children.length;
        const caption = document.createElement('span');
        caption.textContent = invite.label;
        label.append(radio,caption);
        styles.append(label);
      }
    }
    if (!inviteSheet.open) inviteSheet.showModal();
    previewInvite(styles.querySelector(':checked').value);
  } catch {
    $('#toast').textContent = 'Не удалось открыть приглашения. Попробуй ещё раз.';
    setTimeout(()=>$('#toast').textContent='',3000);
  }
};
styles.onchange = event => previewInvite(event.target.value);
$('#invite-close').onclick = () => inviteSheet.close();
useTelegramLink('invite-fallback', tg?.openTelegramLink);
inviteSend.onclick = event => {
  if (preparedId) {
    try {
      tg.shareMessage(preparedId,sent=>{
        if (sent && inviteSheet.open) inviteSheet.close();
        else if (!sent) plainInvite();
      });
      event.preventDefault();
      return;
    } catch { plainInvite(); }
  }
  if (tg?.openTelegramLink && tg.initData) {
    try {
      tg.openTelegramLink(inviteSend.href);
      event.preventDefault();
    } catch { /* The anchor opens Telegram's share URL directly. */ }
  }
};
