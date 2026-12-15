export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (path === '/send' || path === '/identity' || path === '/prepare' || path === '/setChatMenuButton' || path === '/sendDocument' || path === '/sendMediaGroup') {
      if (request.method !== 'POST') return new Response(null, {status:405});
      if (!env.SEND_SECRET || !env.BOT_TOKEN) return new Response(null, {status:503});
      if (request.headers.get('Authorization') !== 'Bearer ' + env.SEND_SECRET)
        return new Response(null, {status:403});
      const method = path === '/send' ? 'sendMessage' : path === '/prepare' ? 'savePreparedInlineMessage' : path === '/identity' ? 'getMe' : path.slice(1);
      const upstream = await fetch('https://api.telegram.org/bot' + env.BOT_TOKEN + '/' + method, {
        method:'POST', redirect:'manual', body:request.body,
        headers:{'Content-Type':request.headers.get('Content-Type') || 'application/x-www-form-urlencoded'}
      });
      return new Response(upstream.body, {status:upstream.status, headers:{'Content-Type':'application/json','Cache-Control':'no-store'}});
    }
    if (path !== '/webhook') return new Response(null, {status:404});
    if (request.method !== 'POST') return new Response(null, {status:405});
    const secret = request.headers.get('X-Telegram-Bot-Api-Secret-Token');
    if (!secret) return new Response(null, {status:403});
    return fetch('https://huma.marketing/advent/telegram', {method:'POST', redirect:'manual', body:request.body, headers:{'Content-Type':'application/json','X-Telegram-Bot-Api-Secret-Token':secret}});
  }
};
