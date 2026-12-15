import base64
import json
import re
import secrets
import urllib.parse
import urllib.request

MAX_BYTES = 6 * 1024 * 1024


def validate(text, entities, files):
    if not isinstance(files,list) or len(files)>10:
        raise ValueError("Можно добавить до 10 файлов")
    if not isinstance(text,str) or len(text)>(1024 if files else 4096):
        raise ValueError("Лимит текста с файлами — 1024 символа, без файлов — 4096")
    if not text.strip() and not files:
        raise ValueError("Введите сообщение или прикрепите файл")
    if not isinstance(entities,list) or len(entities)>100:
        raise ValueError("Слишком много фрагментов форматирования")
    boundaries={0}
    offset=0
    for char in text:
        offset+=2 if ord(char)>65535 else 1
        boundaries.add(offset)
    clean=[]
    for item in entities:
        if not isinstance(item,dict): raise ValueError("Некорректное форматирование")
        start,length,kind=item.get("offset"),item.get("length"),item.get("type")
        if type(start)!=int or type(length)!=int or length<=0 or start not in boundaries or start+length not in boundaries or kind not in ("bold","italic","underline","strikethrough","text_link"):
            raise ValueError("Некорректное форматирование")
        entry=dict(type=kind,offset=start,length=length)
        if kind=="text_link":
            url=item.get("url")
            if not isinstance(url,str) or urllib.parse.urlsplit(url).scheme not in ("https","http") or not urllib.parse.urlsplit(url).hostname:
                raise ValueError("Введите полный адрес ссылки")
            entry["url"]=url
        clean.append(entry)
    attachments=[]
    size=0
    for f in files:
        if not isinstance(f,dict): raise ValueError("Некорректный файл")
        name=f.get("name","")
        if not isinstance(name,str) or not name or len(name)>200 or any(not c.isprintable() or c in '/\\"' for c in name):
            raise ValueError("Переименуйте файл перед загрузкой")
        try: content=base64.b64decode(f["data"],validate=True)
        except (ValueError,TypeError,KeyError): raise ValueError("Ошибка чтения файла")
        size+=len(content)
        if not content or size>MAX_BYTES: raise ValueError("Файлы должны быть непустыми, суммарно до 6 МБ")
        attachments.append((name,content))
    return json.dumps(clean),attachments


TOKENS = re.compile(r"\{(имя|направление|подарков)\}")


def personalize(message, entities, person, limit):
    values = {"имя": person["first_name"] or "автор",
              "направление": person["direction"] or "креативные индустрии",
              "подарков": str(person["gift_count"])}
    chunks = []
    last = offset = shift = 0
    edits = []
    def units(text):
        return len(text.encode("utf-16-le")) // 2
    for match in TOKENS.finditer(message):
        prefix = message[last:match.start()]
        value = values[match[1]]
        chunks.extend((prefix, value))
        start = offset + units(prefix)
        offset = start + units(match[0])
        shift += units(value) - units(match[0])
        edits.append((start, offset, shift))
        last = match.end()
    chunks.append(message[last:])
    body = "".join(chunks)
    if len(body)>limit:
        raise ValueError(f"После подстановки текст длиннее {limit} символов. Сократите сообщение.")
    def position(index):
        delta = 0
        for start,end,change in edits:
            if index<=start: break
            if index<end: raise ValueError("Примените форматирование к переменной целиком")
            delta = change
        return index+delta
    formatted=[]
    for entity in entities:
        start=position(entity["offset"])
        end=position(entity["offset"]+entity["length"])
        formatted.append(dict(entity, offset=start, length=end-start))
    return body,json.dumps(formatted)


CTA = "Открыть адвент"

def body_limit(file_count):
    if file_count>1: return 1024-len(CTA)-2
    return 1024 if file_count else 4096


def send(chat,text,entities,files,relay,secret,token,campaign_link=None):
    fields={"chat_id":str(chat)}
    if campaign_link:
        if len(files)<=1:
            fields["reply_markup"]=json.dumps({"inline_keyboard":[[{"text":CTA,"url":campaign_link}]]})
        else:
            prefix=text+"\n\n" if text else ""
            link=dict(type="text_link",offset=len(prefix.encode("utf-16-le"))//2,length=len(CTA),url=campaign_link)
            entities=json.dumps(json.loads(entities)+[link])
            text=prefix+CTA
    blobs={}
    if not files:
        method="sendMessage"
        fields.update(text=text,entities=entities)
    else:
        media=[]
        for i,f in enumerate(files):
            part=f"file{i}"
            ref=f["telegram_file"]
            if not ref:
                ref="attach://"+part
                blobs[part]=(f["name"],f["content"])
            media.append({"type":"document","media":ref})
        if text: media[0].update(caption=text,caption_entities=json.loads(entities))
        if len(media)==1:
            method="sendDocument"
            if blobs:
                blobs["document"]=blobs.pop("file0")
            else:
                fields["document"]=media[0]["media"]
            if text: fields.update(caption=text,caption_entities=entities)
        else:
            method="sendMediaGroup"
            fields["media"]=json.dumps(media)
    if blobs:
        boundary="advent"+secrets.token_hex(16)
        parts=[]
        for key,value in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        for key,(name,content) in blobs.items():
            parts.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),content,b'\r\n'])
        parts.append(f'--{boundary}--\r\n'.encode())
        body=b''.join(parts)
        content_type="multipart/form-data; boundary="+boundary
    else:
        body=urllib.parse.urlencode(fields).encode()
        content_type="application/x-www-form-urlencoded"
    headers={"Content-Type":content_type,"User-Agent":"HUMA-Advent/1.0"}
    endpoint=f"https://api.telegram.org/bot{token}/{method}"
    if relay:
        endpoint=relay if method=="sendMessage" else urllib.parse.urljoin(relay,method)
        headers["Authorization"]="Bearer "+secret
    with urllib.request.urlopen(urllib.request.Request(endpoint,data=body,headers=headers),timeout=45) as response:
        result=json.load(response)
    if not result.get("ok"): raise ValueError("Telegram declined the message")
    messages=result["result"] if isinstance(result["result"],list) else [result["result"]]
    return [msg["document"]["file_id"] for msg in messages if "document" in msg]
