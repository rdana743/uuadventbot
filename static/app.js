const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); tg.setHeaderColor?.('#f3f0e9'); tg.setBackgroundColor?.('#f3f0e9'); }
const $ = s => document.querySelector(s);
const apiBase = document.baseURI;
let state, selected;
const api = async (path, body) => {
  const r = await fetch(new URL(path.replace(/^\//,''),apiBase), {method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||''},...(body?{body:JSON.stringify(body)}:{})});
  const d=await r.json(); if(!r.ok) throw Error(d.error||'Ошибка запроса'); return d;
};
const toast = msg => {const e=$('#toast');e.textContent=msg;e.classList.add('show');clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>e.classList.remove('show'),2500)};
const esc = s => String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const plusDays=(s,n)=>{let d=new Date(s+'T12:00:00+03:00');d.setDate(d.getDate()+n);return d.toISOString().slice(0,10)};
const dateLabel=s=>new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short'}).format(new Date(s+'T12:00:00+03:00'));
function render(){if(!state)return;const {settings,gifts,available_days:available,user}=state,total=+settings.campaign_days;
 $('#welcome-title').innerHTML=esc(settings.welcome_title||'Твой декабрь, чтобы создавать новое').replace(' чтобы ','<br><em>чтобы</em> ');
 $('#welcome-text').textContent=settings.welcome_text;
 const campaignDate=new Date(settings.campaign_start+'T12:00:00+03:00');$('#campaign-caption').textContent=`НОВОГОДНИЙ СПЕЦПРОЕКТ · С ${campaignDate.toLocaleDateString('ru-RU',{day:'numeric',month:'long'})}`;$('.calendar-art strong').textContent=total;
 $('#progress-count').textContent=`${available}/${total}`;$('#progress-bar').style.width=`${Math.min(100,available/total*100)}%`;
 const today=new Date(), start=new Date(settings.campaign_start+'T00:00:00+03:00');
 if(today<start){$('#status-text').textContent=total>1?`Первое окошко уже открыто. Второе — ${dateLabel(plusDays(settings.campaign_start,1))} в 00:00 по Москве.`:'Первое окошко уже открыто.'}
 else if(available>=total)$('#status-text').textContent='Ты открыл(а) все окошки. Пусть идеи продолжаются!';
 else $('#status-text').textContent=`День ${available} из ${total} уже доступен. Следующее окошко откроется в 00:00 по Москве.`;
 $('#calendar-subtitle').textContent=user?.name?`${user.name}, каждый день — новый повод создать что-то своё.`:'Каждый день — новый повод создать что-то своё.';
 $('#door-grid').innerHTML=gifts.map(g=>{const open=g.unlocked&&!!g.active,todayDoor=open&&g.day===available&&!g.claimed,status=g.claimed?'ЗАБРАНО':todayDoor?'СЕГОДНЯ':open?'ОТКРЫТО':'СКОРО',calDay=plusDays(available===0?settings.campaign_start:user.started_on,g.day-1);return `<button class="door ${open?'available':''} ${g.claimed?'claimed':''} ${!open?'locked':''}" ${open?`data-day="${g.day}"`:''}><div class="door-top"><span class="door-number">${String(g.day).padStart(2,'0')}</span><span class="door-state">${status}</span></div><span class="door-icon">${esc(g.icon||'✳')}</span><div><div class="door-name">${esc(g.title)}</div><div class="door-date">${today<start && g.day===1?"Уже доступно":dateLabel(calDay)}</div></div>${!open?'<span class="door-veil"></span>':''}</button>`}).join('');
 document.querySelectorAll('.door[data-day]').forEach(b=>b.onclick=()=>openGift(+b.dataset.day));
}
async function openGift(day){selected=state.gifts.find(g=>g.day===day);if(!selected)return;try{await api('/api/event',{event:'gift_open',day})}catch(e){toast(e.message);return}
 const g=selected;$('#modal-day').textContent=`ОКОШКО ${String(day).padStart(2,'0')}`;$('#modal-category').textContent=(g.category||'ПОДАРОК').toUpperCase();$('#modal-icon').textContent=g.icon||'✳';$('#modal-title').textContent=g.title;$('#modal-teaser').textContent=g.teaser;$('#modal-body').textContent=g.body;$('#task-answer').value='';showTask(g);$('#gift-modal').classList.add('visible');$('#gift-modal').setAttribute('aria-hidden','false');tg?.HapticFeedback?.impactOccurred('light');}
function closeGift(){$('#gift-modal').classList.remove('visible');$('#gift-modal').setAttribute('aria-hidden','true')}
document.querySelectorAll('[data-close]').forEach(e=>e.onclick=closeGift);document.addEventListener('keydown',e=>{if(e.key==='Escape')closeGift()});
function showTask(g){
  const pending=g.submission_status==='pending';
  $('#response-wrap').hidden=g.claimed||pending;
  $('#response-label').textContent=g.task_mode==='review'?'Ссылка на твою работу':'Твой ответ на задание';
  $('#reward-wrap').style.display=g.claimed?'flex':'none';
  $('#modal-reward').textContent=g.reward||'';
  const action=$('#gift-action');
  action.hidden=pending||(g.claimed&&!g.action_url);
  action.disabled=false;
  action.textContent=g.claimed?(g.action_label||'Открыть подарок'):g.task_mode==='review'?'Отправить на проверку':'Отправить ответ и получить подарок';
  $('#claim-note').textContent=g.claimed?'Подарок сохранён в этом окошке.':pending?'Работа на проверке. После одобрения подарок появится здесь.':g.submission_status==='retry'?'Работу вернули на доработку. Отправь новую ссылку.':'';
}
$('#gift-action').onclick=async()=>{
  const gift=selected;
  if(gift.claimed){
    if(gift.action_url) tg?.openLink?tg.openLink(gift.action_url):window.open(gift.action_url,'_blank','noopener');
    return;
  }
  const answer=$('#task-answer').value.trim();
  if(!answer){$('#task-answer').focus();return}
  $('#gift-action').disabled=true;
  try {
    await api('/api/tasks/submit',{day:gift.day,answer});
    state=await api('/api/me');
    render();
    if(selected===gift){
      selected=state.gifts.find(g=>g.day===gift.day);
      if(selected)showTask(selected);else closeGift();
    }
  } catch(error){toast(error.message);if(selected===gift)$('#gift-action').disabled=false}
};
$('#calendar-jump').onclick=()=>$('#calendar').scrollIntoView({behavior:'smooth'});
async function refresh(){
  try {state=await api('/api/me');render()}
  catch {$('#status-text').textContent='Для персонального календаря открой приложение в Telegram.'}
}
refresh();
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
function scheduleMidnight(){
  const moscow=new Date(Date.now()+3*3600000);
  const next=Date.UTC(moscow.getUTCFullYear(),moscow.getUTCMonth(),moscow.getUTCDate()+1)-3*3600000;
  setTimeout(()=>{refresh();scheduleMidnight()},Math.max(100,next-Date.now()+100));
}
scheduleMidnight();
