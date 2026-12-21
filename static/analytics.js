const biSource = $('#bi-source');
const biPeriod = $('#bi-period');
const schoolNames = new Map([...schoolSource.options].map(option => [option.value, option.text]));
const sourceTitle = source => schoolNames.get(source) || source || 'Без метки';
const percent = (n, total) => total ? Math.round(100 * n / total) + '%' : '—';
const shortDate = value => value.slice(8) + '.' + value.slice(5, 7);
let reportRequest = 0;

async function loadAnalytics() {
  if (!$('#teen-report').hidden) return loadTeenReport();
  const request = ++reportRequest;
  const source = biSource.selectedIndex > 0 ? biSource.value : null;
  const params = new URLSearchParams({period: biPeriod.value});
  if (source !== null) params.set('source', source);
  $('#bi-report').hidden = true;
  $('#bi-status').textContent = 'Загружаем отчёт…';
  try {
    const data = await api('/api/admin/analytics?' + params);
    if (request !== reportRequest) return;
    biSource.replaceChildren(new Option('Все источники', ''));
    for (const value of data.options) {
      biSource.add(new Option(sourceTitle(value), value, false, value === source));
    }
    $('#bi-report').hidden = false;
    renderAnalytics(data);
    $('#bi-status').textContent = data.users ? '' : 'По выбранным условиям пока нет участников.';
  } catch (error) {
    if (request !== reportRequest) return;
    $('#bi-status').textContent = error.message + ' ';
    const retry = document.createElement('button');
    retry.textContent = 'Повторить';
    retry.onclick = loadAnalytics;
    $('#bi-status').append(retry);
  }
}
biSource.onchange = biPeriod.onchange = loadAnalytics;

function ranking(rows, total) {
  return rows.map(([label, count]) => `<div class="bi-rank"><span>${escape(label)}</span><b>${count}</b>
    <small>${percent(count,total)}</small><div class="rank-track"><i style="width:${percent(count,total) === '—' ? '0%' : percent(count,total)}"></i></div></div>`).join('');
}

function renderTrend(days) {
  const peak = days.reduce((max,d) => Math.max(max,d.active,d.joined),1);
  const step = Math.max(1,Math.ceil(peak / 4));
  const ceiling = step * 4;
  $('#bi-axis').innerHTML = [4,3,2,1,0].map(t => `<span>${step*t}</span>`).join('');
  const trend = $('#bi-trend');
  trend.innerHTML = '<div class="plot-days">' + days.map((d,i) => `<button type="button" class="plot-day" data-index="${i}" aria-label="${d.day}, новые участники ${d.joined}, открывали календарь ${d.active}">
    <span class="plot-bars"><i style="height:${100*d.joined/ceiling}%"></i><i style="height:${100*d.active/ceiling}%"></i></span>
    <time datetime="${d.day}">${shortDate(d.day)}</time></button>`).join('') + '</div>';
  function select(index) {
    const d = days[index];
    trend.querySelector('.selected')?.classList.remove('selected');
    trend.querySelector(`[data-index="${index}"]`).classList.add('selected');
    $('#bi-detail').textContent = d.day.split('-').reverse().join('.') + '   ·   Новые участники: '+d.joined+'   ·   Открывали календарь: '+d.active;
  }
  const pick = event => {
    const button = event.target.closest('.plot-day');
    if (button) select(Number(button.dataset.index));
  };
  trend.onclick = trend.onfocusin = trend.onpointerover = pick;
  select(days.length-1);
  trend.scrollLeft = trend.scrollWidth;
}

function renderAnalytics(data) {
  $('#bi-campaigns').innerHTML=data.campaigns.map(c=>`<tr><td>${escape(c.title)}</td><td>${escape(statusLabel(c.status))}</td><td>${c.sent}</td><td>${c.failed}</td><td>${c.tracked?c.clicks:'—'}</td><td>${c.tracked?percent(c.clicks,c.sent):'—'}</td><td>${c.tracked?c.gifts:'—'}</td></tr>`).join('')||'<tr><td colspan="7">Кампаний пока нет</td></tr>';
  const d1 = data.retention[0];
  const funnel = data.first_gift_funnel;
  const phoneShare = data.users
    ? (funnel.contact / data.users).toLocaleString('ru-RU', {style:'percent', maximumFractionDigits:1}) + ' участников'
    : 'нет участников';
  const value = percent(data.claimed,data.users);
  $('#bi-conversion').innerHTML = `<div><span>Конверсия в подарок</span><strong>${value}</strong><small>${data.claimed} из ${data.users} участников забрали подарок</small></div><i class="bi-ring" aria-hidden="true" style="--segment:${data.users ? 360*data.claimed/data.users : 0}deg"></i>`;
  const cards = [
    ['Участники',data.users,'первый вход в бот'],
    ['Передали номер телефона',funnel.contact,phoneShare],
    ['Открывали календарь',data.calendars,'уникальные участники'],
    ['Возврат на D1',percent(d1.returned,d1.eligible),d1.eligible ? d1.returned+' из '+d1.eligible+' участников' : 'пока мало истории']
  ];
  $('#bi-kpis').innerHTML = cards.map(([label,value,note]) => `<article><span>${label}</span><b>${value}</b><small>${note}</small></article>`).join('');
  renderTrend(data.daily);
  $('#bi-retention').innerHTML = data.retention.map(r => `<div class="bi-tile ${r.eligible?'':'unobserved'}" style="--fill:${r.eligible ? 8+65*r.returned/r.eligible : 0}%"><small>День ${r.day}</small>
    <b>${percent(r.returned,r.eligible)}</b><span>${r.eligible ? r.returned+' из '+r.eligible : 'Нет данных'}</span></div>`).join('');
  $('#bi-sources').innerHTML = ranking(data.sources.map(r=>[sourceTitle(r.source),r.users]),data.users) || '<p>Нет источников</p>';
  const stages=[['started','Запустили бота'],['agreed','Подтвердили согласие'],['contact','Передали номер телефона'],['track','Выбрали трек'],['opened','Открыли mini-app'],['gift','Забрали первый подарок']];
  $('#bi-funnel').innerHTML=stages.map(([key,label],i)=>{
    const count=funnel[key];
    const conversion=i?percent(count,funnel[stages[i-1][0]]):'—';
    return `<div class="bi-rank"><span>${label}</span><b>${count}</b><small>${conversion}</small><div class="rank-track"><i style="width:${funnel.started?100*count/funnel.started:0}%"></i></div></div>`;
  }).join('');
  $('#bi-gifts').innerHTML = data.gifts.map(g=>`<tr><td>${g.day}</td><td>${escape(g.title)}</td><td>${g.opens}</td><td>${g.claims}</td></tr>`).join('');
}

const teenSource = $('#ut-source');
const teenQuery = $('#ut-query');
const teenFilters = ['period','source','route','track'];
const teenDate = new Intl.DateTimeFormat('ru-RU',{
  timeZone:'Europe/Moscow', day:'2-digit', month:'2-digit', year:'2-digit',
  hour:'2-digit', minute:'2-digit'
});
let teenPage = 1, teenTimer, teenRequest = 0;
function showTeenList(name) {
  for (const button of $$('#ut-tabs button')) {
    const selected = button.dataset.list === name;
    button.setAttribute('aria-pressed', String(selected));
    $('#ut-'+button.dataset.list).hidden = !selected;
  }
}
for (const button of $$('#ut-tabs button')) button.onclick = () => showTeenList(button.dataset.list);
for (const button of $$('#calendar-reports button')) button.onclick = () => {
  const teens = button.dataset.report === 'uteens';
  for (const tab of $$('#calendar-reports button')) tab.setAttribute('aria-pressed',String(tab===button));
  $('#main-report').hidden = teens;
  $('#teen-report').hidden = !teens;
  clearTimeout(teenTimer);
  loadAnalytics();
};
function filterTeens(){
  teenQuery.value = '';
  loadTeenReport();
}
for (const key of teenFilters) $('#ut-'+key).onchange = filterTeens;
$('#ut-reset').onclick = () => {
  for (const key of teenFilters) $('#ut-'+key).selectedIndex = 0;
  filterTeens();
};
teenQuery.oninput = () => {
  clearTimeout(teenTimer);
  ++teenRequest;
  teenTimer = setTimeout(()=>loadTeenReport(),300);
};
$('#ut-prev').onclick = () => loadTeenReport(teenPage-1);
$('#ut-next').onclick = () => loadTeenReport(teenPage+1);

async function loadTeenReport(page=1) {
  clearTimeout(teenTimer);
  const request = ++teenRequest;
  const status = $('#ut-status');
  const params = {page,search:teenQuery.value.trim()};
  for (const key of teenFilters) params[key] = $('#ut-'+key).value;
  if (teenSource.selectedIndex===0) delete params.source;
  status.textContent = 'Загружаем статистику Uteens…';
  $('#ut-results').setAttribute('aria-busy','true');
  try {
    const data = await api('/api/admin/uteens-analytics','POST',params);
    if (request!==teenRequest) return;
    teenSource.options.length = 2;
    for (const src of data.options) teenSource.add(new Option(sourceTitle(src),src));
    if (params.source!==undefined && !data.options.includes(params.source) && params.source!==':schools'){
      teenSource.add(new Option(sourceTitle(params.source),params.source));
    }
    teenSource.value = params.source ?? '*';
    renderTeenReport(data);
    status.textContent = '';
    $('#ut-results').hidden = false;
  } catch(error) {
    if (request!==teenRequest) return;
    $('#ut-results').hidden = true;
    status.textContent = error.message+' ';
    const retry = document.createElement('button');
    retry.textContent = 'Повторить';
    retry.onclick = () => loadTeenReport(page);
    status.append(retry);
  } finally {
    if (request===teenRequest) $('#ut-results').removeAttribute('aria-busy');
  }
}

function renderTeenReport(data){
  const t=data.totals;
  $('#ut-path-summary').hidden=!t.visitors;
  if(t.visitors){
    const share=(t.prior/t.visitors).toLocaleString('ru-RU',{style:'percent',maximumFractionDigits:1});
    $('#ut-prior-count').textContent=`Ранее открывали основной адвент — ${t.prior} из ${t.visitors} посетителей Uteens (${share}).`;
  }
  const cards=[
    ['Открыли Uteens',t.visitors,'уникальных посетителей'],
    ['Из других школ',t.other_schools,'по первому входу в бот'],
    ['По кнопке',t.switched,'из основного в Uteens'],
    ['Вернулись',t.returned,'в другой день'],
    ['Открыли окошко',t.opened,'хотя бы одно'],
    ['Забрали подарок',t.claimed, t.visitors ? percent(t.claimed,t.visitors)+' посетителей' : 'нет посетителей']
  ];
  $('#ut-kpis').innerHTML=cards.map(([title,count,note])=>
    `<article><span>${title}</span><b>${count.toLocaleString('ru-RU')}</b><small>${note}</small></article>`).join('');
  $('#ut-source-rows').innerHTML=data.sources.map((r,index)=>
    `<tr><td><button type="button" data-index="${index}">${escape(sourceTitle(r.source))} ↗</button></td>
    <td><b>${r.visitors}</b></td><td>${r.prior}</td><td>${r.switched}</td><td>${r.opened}</td><td>${r.claimed}</td></tr>`
  ).join('') || '<tr><td colspan="6">По этим фильтрам нет посещений Uteens.</td></tr>';
  for(const button of $$('#ut-source-rows button')) button.onclick=()=>{
    teenSource.value=data.sources[Number(button.dataset.index)].source;
    showTeenList('people');
    filterTeens();
  };
  const trackName = Object.fromEntries([...$('#ut-track').options].map(o=>[o.value,o.text]));
  $('#ut-person-rows').innerHTML=data.people.map(p=>{
    const path = p.switched ? 'По кнопке из основного' : p.prior ? 'Ранее был в основном' : 'Переход не зафиксирован';
    const tg = p.username ? `@${escape(p.username)} · ` : '';
    return `<tr><td><b>${escape(p.first_name)||'Участник'}</b><small>${tg}ID ${escape(p.telegram_id)}</small></td>
      <td>${escape(sourceTitle(p.source))}</td><td>${escape(trackName[p.track]||'Не выбран')}<small>${escape(p.direction)}</small></td>
      <td>${path}</td><td>${teenDate.format(new Date(p.first_view))}<small>${teenDate.format(new Date(p.last_view))}</small></td>
      <td>${p.opened.length}</td><td>${p.claimed.length}</td></tr>`;
  }).join('') || '<tr><td colspan="7">Участники не найдены.</td></tr>';
  $('#ut-found').textContent='Найдено участников: '+data.matches;
  teenPage=data.page;
  $('#ut-pager').hidden=data.pages<2;
  $('#ut-page').textContent=data.page+' из '+data.pages;
  $('#ut-prev').disabled=data.page<=1;
  $('#ut-next').disabled=data.page>=data.pages;
  $('#ut-window-rows').innerHTML=data.windows.map(w=>
    `<tr><td>${w.day}</td><td>${escape(w.title)}</td><td>${w.opened}</td><td>${w.claimed}</td></tr>`
  ).join('') || '<tr><td colspan="4">За этот период окошки не открывали и подарки не забирали.</td></tr>';
}
