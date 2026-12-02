const origin = 'https://huma.marketing/advent/telegram';

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (request.method !== 'POST') return new Response(null, {status: 405});
    if (path === '/webhook') {
      const secret = request.headers.get('X-Telegram-Bot-Api-Secret-Token');
      if (!env.WEBHOOK_SECRET || secret !== env.WEBHOOK_SECRET) return new Response(null, {status: 403});
      return fetch(origin, {
        method: 'POST', redirect: 'manual', body: request.body,
        headers: {'Content-Type': 'application/json', 'X-Telegram-Bot-Api-Secret-Token': secret}
      });
    }
    if (path === '/send') {
      if (!env.SEND_SECRET || request.headers.get('Authorization') !== 'Bearer ' + env.SEND_SECRET)
        return new Response(null, {status: 403});
      if (!env.BOT_TOKEN) return new Response(null, {status: 503});
      return fetch('https://api.telegram.org/bot' + env.BOT_TOKEN + '/sendMessage', {
        method: 'POST', redirect: 'manual', body: request.body,
        headers: {'Content-Type': 'application/x-www-form-urlencoded'}
      });
    }
    return new Response(null, {status: 404});
  }
};
