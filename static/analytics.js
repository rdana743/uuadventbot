const biSource = $('#bi-source');
const biPeriod = $('#bi-period');
const schoolNames = new Map([...schoolSource.options].map(option => [option.value, option.text]));
const sourceTitle = source => schoolNames.get(source) || source || 'Без метки';
const percent = (n, total) => total ? Math.round(100 * n / total) + '%' : '—';
const shortDate = value => value.slice(8) + '.' + value.slice(5, 7);
let reportRequest = 0;

async function loadAnalytics() {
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
    <small>${percent(count,total)}</small><meter min="0" max="${total || 1}" value="${count}">${count}</meter></div>`).join('');
}

function renderAnalytics(data) {
  const d1 = data.retention[0];
  const cards = [
    ['Участники',data.users,'первый вход в бот'],
    ['Открывали календарь',data.calendars,'уникальные участники'],
    ['Забрали подарок',data.claimed,'хотя бы одно окошко'],
    ['Возврат на D1',percent(d1.returned,d1.eligible),d1.eligible ? d1.returned+' из '+d1.eligible+' участников' : 'пока мало истории']
  ];
  $('#bi-kpis').innerHTML = cards.map(([label,value,note]) => `<article class="kpi"><span>${label}</span><b>${value}</b><small>${note}</small></article>`).join('');
  const peak = data.daily.reduce((max,d) => Math.max(max,d.active,d.joined),1);
  $('#bi-trend').innerHTML = '<div class="bi-days">' + data.daily.map(d => `<div class="bi-day"><div class="bi-pair">
    <div><small>${d.joined}</small><i style="height:${90*d.joined/peak}px"></i></div>
    <div><small>${d.active}</small><i style="height:${90*d.active/peak}px"></i></div></div><time datetime="${d.day}" title="${d.day}">${shortDate(d.day)}</time></div>`).join('') + '</div>';
  $('#bi-trend').scrollLeft = $('#bi-trend').scrollWidth;
  $('#bi-retention').innerHTML = '<div class="bi-tiles">' + data.retention.map(r => `<div class="bi-tile" style="--fill:${r.eligible ? 8+65*r.returned/r.eligible : 0}%"><small>D${r.day}</small>
    <b>${percent(r.returned,r.eligible)}</b><span>${r.eligible ? r.returned+' из '+r.eligible : 'Нет данных'}</span></div>`).join('') + '</div>';
  $('#bi-sources').innerHTML = ranking(data.sources.map(r=>[sourceTitle(r.source),r.users]),data.users) || '<p>Нет источников</p>';
  $('#bi-funnel').innerHTML = ranking([['Запустили бота',data.users],['Открыли календарь',data.calendars],['Открыли окошко',data.opens],['Забрали подарок',data.claimed]],data.users);
  $('#bi-gifts').innerHTML = data.gifts.map(g=>`<tr><td>${g.day}</td><td>${escape(g.title)}</td><td>${g.opens}</td><td>${g.claims}</td></tr>`).join('');
}
