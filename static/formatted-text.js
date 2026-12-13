function formattedText(text,entities){
  function escape(s){return String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
  const stops=[...new Set([0,text.length,...entities.flatMap(e=>[e.offset,e.offset+e.length])])].sort((a,b)=>a-b);
  const tags={bold:'b',italic:'i',underline:'u',strikethrough:'s'};
  return stops.slice(1).map((end,i)=>{
    const start=stops[i];
    let html=escape(text.slice(start,end)).replace(/\n/g,'<br>');
    for(const entity of entities.filter(e=>e.offset<=start && e.offset+e.length>=end)){
      const tag=tags[entity.type];
      if(tag)html='<'+tag+'>'+html+'</'+tag+'>';
      else if(entity.type==='text_link' && /^https?:\/\//i.test(entity.url)){
        html='<a href="'+escape(entity.url)+'" target="_blank" rel="noopener noreferrer">'+html+'</a>';
      }
    }
    return html;
  }).join('');
}
