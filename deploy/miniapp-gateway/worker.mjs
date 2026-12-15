const publicRoute = /^\/advent\/(?:$|index\.html$|(?:mobile|uteens)\.css$|(?:app|formatted-text)\.js$|wish-invites\.json$|art\/[\w/.-]+$|(?:teen_)?gift-media\/[\w.-]+$|api\/(?:me|health|event|tasks\/submit|wishlist\/invite)$)/;
export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (!publicRoute.test(url.pathname)) return new Response(null, {status:404});
    if (!['GET','HEAD','POST'].includes(request.method)) return new Response(null, {status:405});
    const origin = new URL(url.pathname + url.search, 'https://huma.marketing:8443');
    const headers = new Headers();
    for (const key of ['content-type','x-telegram-init-data']) {
      if (request.headers.has(key)) headers.set(key,request.headers.get(key));
    }
    const result = await fetch(origin, {method:request.method,headers,body:request.body,redirect:'manual',cache:'no-store'});
    const response = new Response(result.body,result);
    response.headers.set('Cache-Control','no-store');
    return response;
  }
};
