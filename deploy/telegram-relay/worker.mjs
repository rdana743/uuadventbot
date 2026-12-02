export default {
  async fetch(request) {
    if (new URL(request.url).pathname !== '/webhook') return new Response(null, {status:404});
    if (request.method !== 'POST') return new Response(null, {status:405});
    const secret = request.headers.get('X-Telegram-Bot-Api-Secret-Token');
    if (!secret) return new Response(null, {status:403});
    return fetch('https://huma.marketing/advent/telegram', {method:'POST', redirect:'manual', body:request.body, headers:{'Content-Type':'application/json','X-Telegram-Bot-Api-Secret-Token':secret}});
  }
};
