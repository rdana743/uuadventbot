const journeyForm=$('#journey-form');
const fieldDefs=[
 ['policy','Ссылка на политику','url'],['consent','Согласие с политикой'],
 ['contact','Запрос контакта'],['contact_mode','Какие контакты собрать',{phone:'Свой контакт через кнопку Telegram'}],
 ['direction','Вопрос о направлении'],['directions','Направления, по одному в строке'],
 ['track','Вопрос для выбора трека'],['reminder','Напоминание о незавершённом шаге'],
 ['delay','Одно напоминание после согласия, с 11 до 19 МСК. Задержка в минутах (0 — выключено)','number'],
 ['bonus','После выдачи подарка · {подарок}'],['tomorrow','Анонс следующего дня · {окошко}'],
 ['daily','Сообщение в день открытия · {окошко}'],['hour','Час по Москве (−1 — выключено)','number']
];
let journey;
function journeyField(parent,name,title,value,type){
 const label=document.createElement('label');
 const el=document.createElement(typeof type==='object'?'select':type?'input':'textarea');
 if(typeof type==='object')for(const [v,t] of Object.entries(type))el.add(new Option(t,v));
 else if(type)el.type=type;
 el.name=name;el.value=value;label.append(title,el);parent.append(label);return el;
}
async function loadJourney(){
 try{
  const result=await api('/api/admin/funnel');journey=result.config;
  const counts=result.counts;
  $('#funnel-state').textContent=(journey.enabled?'Воронка включена':'Черновик · действует обычный сценарий /start')+
    ' · На согласии: '+(counts.consent||0)+' · Оставляют контакт: '+(counts.contact||0)+' · Выбирают направление: '+(counts.direction||0)+
    ' · Выбирают трек: '+(counts.track||0)+' · Прошли: '+(counts.ready||0)+' · Ожидают CRM: '+result.pending;
  const fields=$('#journey-fields');fields.replaceChildren();
  for(const [key,title,type] of fieldDefs)journeyField(fields,key,title,key==='directions'?journey[key].join('\n'):journey[key],type);
  $('#journey-tracks').replaceChildren();$('#journey-branches').replaceChildren();
  for(const t of journey.tracks){
    const tag=document.createElement('span');tag.textContent=t.name;$('#journey-branches').append(tag);
    const group=document.createElement('fieldset');
    journeyField(group,t.key+'-label','Ответ участника',t.label,'text');
    journeyField(group,t.key+'-name','Название ветки',t.name,'text');
    journeyField(group,t.key+'-anchor',t.key==='adult'?'Основной адвент':'Адвент Uteens',t.anchor,t.key==='adult'?{today:'Главный экран адвента'}:{today:'Сегодня',calendar:'Календарь',collection:'Подарки'});
    $('#journey-tracks').append(group);
  }
  journeyForm.elements.enabled.checked=journey.enabled;
 }catch(e){toast(e.message)}
}
$('[data-tab="flow"]').addEventListener('click',loadJourney);
journeyForm.onsubmit=async e=>{
 e.preventDefault();if(!journey)return;
 const payload={enabled:journeyForm.elements.enabled.checked};
 for(const [key,,type] of fieldDefs){
   const value=journeyForm.elements[key].value.trim();
   payload[key]=key==='directions'?value.split('\n').map(s=>s.trim()).filter(Boolean):type==='number'?Number(value):value;
 }
 payload.tracks=journey.tracks.map(({key})=>Object.fromEntries([['key',key],...['label','name','anchor'].map(n=>[n,journeyForm.elements[key+'-'+n].value.trim()])]));
 try{await api('/api/admin/funnel','POST',payload);await loadJourney();toast('Воронка сохранена')}catch(err){toast(err.message)}
};
