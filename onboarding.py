"""Persistent Telegram qualification flow and reminders."""
import json
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

DEFAULT = dict(enabled=True, policy="https://u.university/privacy-policy/", consent="Каким был бы декабрь на обложке альбома? А в одном кадре?\n\nЭто адвент Universal University. За каждым окошком — небольшое задание или подарок от наших школ. Бери идею и пробуй по-своему.\n\nДля участия прочитай политику конфиденциальности. Подтверди согласие кнопкой под сообщением.",
               contact="Добавим в анкету твой номер. Нажми «Поделиться контактом» — Telegram спросит, можно ли передать его Universal University.", contact_mode="phone",
               direction="Куда тебя тянет сейчас? Выбери одно направление. Окошки остальных школ тоже будут в твоём календаре.", directions=["Дизайн","Кино и анимация","Музыка","Архитектура","Современное искусство","Игры","Образование"],
               track="Какие программы ты сейчас присматриваешь? Этот выбор можно поменять.", tracks=[
                   dict(key="teen",label="Для подростка или ребёнка",name="Uteens / UNIKA",anchor="calendar"),
                   dict(key="higher",label="Поступаю после 11 класса или колледжа",name="Высшее образование",anchor="calendar"),
                   dict(key="adult",label="Взрослый, 23+",name="Программы для взрослых",anchor="today")],
               reminder="Оставили для тебя закладку. Если захочешь вернуться к адвенту, нажми /start — продолжим с того же места.",
               delay=1440, hour=-1, bonus="Из адвента — в твою коллекцию.\n\n{подарок}\n\nПодарок сохранён в разделе «Мои подарки».", tomorrow="Что за следующим окошком? Одна подсказка — «{окошко}». Загляни завтра.",
               daily="Сегодня в календаре — «{окошко}». Окошко уже открыто. Загляни через /start.")
AGREE="Принимаю политику"
SWITCH="Изменить выбор"
OPEN="К календарю"
STOP="/stop"


def init(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS funnel_config(id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS funnel_people(uid INTEGER PRIMARY KEY REFERENCES users(id), stage TEXT NOT NULL,
        agreed TEXT, policy TEXT, phone TEXT, email TEXT, direction TEXT, track TEXT, age_group TEXT, changed INTEGER NOT NULL,
        crm_status TEXT, paused INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS calendar_menu_sync(uid INTEGER PRIMARY KEY, target TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS funnel_hosts(day INTEGER PRIMARY KEY REFERENCES gifts(day),name TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS funnel_notices(uid INTEGER, kind TEXT, due INTEGER, expires INTEGER, body TEXT,
        status TEXT DEFAULT 'queued', PRIMARY KEY(uid,kind));
      CREATE TABLE IF NOT EXISTS gift_documents(id TEXT PRIMARY KEY, name TEXT NOT NULL, content BLOB NOT NULL);
      CREATE TABLE IF NOT EXISTS window_documents(branch TEXT, day INTEGER, document TEXT NOT NULL REFERENCES gift_documents(id),
        PRIMARY KEY(branch,day));
      CREATE INDEX IF NOT EXISTS funnel_due ON funnel_notices(status,due);
    """)
    if "first_track_at" not in {r[1] for r in db.execute("PRAGMA table_info(funnel_people)")}:
        db.execute("ALTER TABLE funnel_people ADD COLUMN first_track_at INTEGER")
        # For older profiles, the last known update is a conservative upper bound.
        db.execute("UPDATE funnel_people SET first_track_at=changed WHERE track IS NOT NULL")



def config(db):
    row=db.execute("SELECT payload FROM funnel_config WHERE id=1").fetchone()
    if not row: return DEFAULT
    c=json.loads(row[0])
    c["contact_mode"]="phone"
    c["tracks"][-1]["anchor"]="today"
    return c


def save(db,c):
    if not isinstance(c,dict) or set(c)!=set(DEFAULT): raise ValueError("Проверьте поля сценария")
    if type(c["enabled"])!=bool or c["contact_mode"] != "phone": raise ValueError("Проверьте режим контакта")
    for k in ("consent","contact","direction","track","reminder","bonus","tomorrow","daily"):
        if not isinstance(c[k],str) or not 1<=len(c[k].strip())<=2000: raise ValueError("Заполните тексты сообщений")
    if not isinstance(c["policy"],str) or (c["enabled"] or c["policy"]) and (urlsplit(c["policy"]).scheme!="https" or not urlsplit(c["policy"]).hostname):
        raise ValueError("Укажите HTTPS-ссылку на политику")
    if not isinstance(c["directions"],list) or not 1<=len(c["directions"])<=30 or any(not isinstance(x,str) or not 1<=len(x.strip())<=64 for x in c["directions"]) or len(set(c["directions"]))!=len(c["directions"]):
        raise ValueError("Проверьте список направлений")
    if not isinstance(c["tracks"],list) or len(c["tracks"])!=3: raise ValueError("Нужны три ветки")
    for t,original in zip(c["tracks"],DEFAULT["tracks"]):
        if not isinstance(t,dict) or t.get("key")!=original["key"] or t.get("anchor") not in ("today","calendar","collection") or any(not isinstance(t.get(k),str) or not 1<=len(t[k].strip())<=64 for k in ("name","label")): raise ValueError("Проверьте настройки веток")
    if len({t["label"] for t in c["tracks"]})!=3: raise ValueError("Ответы веток должны различаться")
    if type(c["delay"])!=int or not 0<=c["delay"]<=10080 or type(c["hour"])!=int or not -1<=c["hour"]<=23:raise ValueError("Проверьте время напоминаний")
    db.execute("INSERT OR REPLACE INTO funnel_config VALUES(1,?)",(json.dumps(c,ensure_ascii=False),))


def notice(db,uid,kind,due,body,expires):
    db.execute("INSERT OR IGNORE INTO funnel_notices(uid,kind,due,expires,body) VALUES(?,?,?,?,?)",(uid,kind,due,expires,body))


def daytime(timestamp):
    local=datetime.fromtimestamp(timestamp,ZoneInfo("Europe/Moscow"))
    if 11<=local.hour<19: return timestamp
    if local.hour>=19: local+=timedelta(days=1)
    return int(local.replace(hour=11,minute=0,second=0,microsecond=0).timestamp())


def calendar_prefix(track):
    return "" if track == "adult" else "teen_"


def has_phone(db,uid):
    return bool(db.execute("SELECT 1 FROM funnel_people WHERE uid=? AND coalesce(phone,'')!=''",(uid,)).fetchone())


def reply(db,user,msg,start,app_url):
    c=config(db)
    if not c["enabled"] and has_phone(db,user["id"]): return None
    uid=user["id"]
    row=db.execute("SELECT * FROM funnel_people WHERE uid=?",(uid,)).fetchone()
    if not row and not start:return None
    now=int(time.time())
    if not row:
        db.execute("INSERT INTO funnel_people(uid,stage,changed) VALUES(?,'consent',?)",(uid,now))
    row=dict(db.execute("SELECT * FROM funnel_people WHERE uid=?",(uid,)).fetchone())
    stage=row["stage"]
    if not row["phone"] and stage not in ("consent","contact"):
        stage="contact" if row["agreed"] else "consent"
    text=msg.get("text","").strip()
    if text==STOP:
        db.execute("UPDATE funnel_people SET paused=1 WHERE uid=?",(uid,))
        db.execute("DELETE FROM funnel_notices WHERE uid=? AND status='queued'",(uid,))
        return {"text":"Напоминания выключены. Захочешь вернуться — нажми /start.","reply_markup":{"remove_keyboard":True}}
    if row["paused"] and not start:return {"text":"Вернуться к адвенту можно через /start."}
    if start:db.execute("UPDATE funnel_people SET paused=0 WHERE uid=?",(uid,))
    prefix=""
    if not start:
        if stage=="consent" and text in (AGREE,"Согласен с политикой"):
            db.execute("UPDATE funnel_people SET agreed=?,policy=? WHERE uid=?",(datetime.now(ZoneInfo("Europe/Moscow")).isoformat(),row["policy"] or c["consent"]+"\n"+c["policy"],uid))
            stage="contact"
        elif stage=="contact":
            shared=msg.get("contact") or {}
            phone=re.sub(r"[()\s-]","",shared.get("phone_number",""))
            if shared.get("user_id")==msg["from"]["id"] and re.fullmatch(r"\+?[0-9]{7,15}",phone):
                db.execute("UPDATE funnel_people SET phone=?,crm_status='pending' WHERE uid=?",("+"+phone.lstrip("+"),uid))
                stage="direction"
            else:
                prefix="Для анкеты подойдёт только твой контакт из Telegram.\n\n"
        elif stage=="direction" and text in c["directions"]:
            db.execute("UPDATE funnel_people SET direction=? WHERE uid=?",(text,uid))
            stage="track"
        elif stage=="track":
            chosen=next((t for t in c["tracks"] if t["label"]==text),None)
            if chosen:
                row["track"]=chosen["key"]
                db.execute("UPDATE funnel_people SET track=?,age_group=COALESCE(age_group,?),first_track_at=COALESCE(first_track_at,?) WHERE uid=?",(row["track"],chosen["label"],now,uid))
                stage="ready"
        elif stage=="ready" and text in (SWITCH,"Сменить образовательный трек"):stage="track"
    if stage!=row["stage"] or start:
        db.execute("UPDATE funnel_people SET stage=?,changed=? WHERE uid=?",(stage,now,uid))
        db.execute("DELETE FROM funnel_notices WHERE uid=? AND kind='step' AND status='queued'",(uid,))
        if c["delay"] and stage not in ("ready","consent"):
            due=daytime(now+60*c["delay"])
            notice(db,uid,"step",due,c["reminder"]+"\n\nОтключить напоминания — /stop.",due+86400)
    if stage=="consent":
        body=c["consent"]+"\n"+c["policy"];buttons=[AGREE]
        db.execute("UPDATE funnel_people SET policy=? WHERE uid=? AND agreed IS NULL",(body,uid))
    elif stage=="contact":
        body=c["contact"]
        buttons=[{"text":"Поделиться контактом","request_contact":True}]
    elif stage=="direction" and not c["enabled"]:
        return {"text":"Номер сохранён. Открывай календарь.","reply_markup":{"inline_keyboard":[[{"text":"Адвент","web_app":{"url":app_url}}]]}}
    elif stage=="direction":body=c["direction"];buttons=c["directions"]
    elif stage=="track":body=c["track"];buttons=[t["label"] for t in c["tracks"]]
    else:
        t=next(t for t in c["tracks"] if t["key"]==row["track"])
        body=f"Выбор сохранён: {row['direction']} · {t['name']}.\n\nТеперь ход за тобой. Открывай окошко и смотри, что приготовила школа."
        if text in (OPEN,"Открыть мини-приложение"):
            return {"text":"Открывай календарь. Внутри найдёшь задания школ и свою коллекцию подарков.","reply_markup":{"inline_keyboard":[[{"text":"Открыть мой адвент","web_app":{"url":app_url+"?branch=uteens&section="+t["anchor"] if calendar_prefix(t["key"]) else app_url}}]]}}
        buttons=[OPEN,SWITCH]
    markup={"keyboard":[[b if isinstance(b,dict) else {"text":b}] for b in buttons],"resize_keyboard":True,"is_persistent":True} if buttons else {"remove_keyboard":True}
    return {"text":prefix+body,"reply_markup":markup}


def profile(db,uid):
    r=db.execute("SELECT direction,track,age_group FROM funnel_people WHERE uid=? AND stage='ready'",(uid,)).fetchone()
    return dict(r) if r else None


def queue_gift_messages(db,uid,day,prefix,gift,template,now):
    if "{подарок}" not in template: template+="\n{подарок}"
    body=template.replace("{подарок}",gift["reward"])
    if gift["action_url"]: body+="\n\n"+gift["action_url"]
    if len(body)>4096:
        body=f"Твой подарок за окошко №{day} уже в разделе «Мои подарки» мини-приложения."
    notice(db,uid,f"gift:{prefix}{day}",now,body,now+86400)
    attachment=db.execute("SELECT document FROM window_documents WHERE branch=? AND day=?",(prefix,day)).fetchone()
    if attachment:
        notice(db,uid,f"gift:{prefix}{day}:file",now,attachment[0],now+86400)


def reward(db,uid,day,prefix=""):
    c=config(db)
    person=db.execute("SELECT stage,paused FROM funnel_people WHERE uid=?",(uid,)).fetchone()
    if person and person["paused"]: return
    qualified=c["enabled"] and person and person["stage"]=="ready"
    now=int(time.time())
    gift=db.execute(f"SELECT gift_dm,reward,action_url FROM {prefix}gifts WHERE day=?",(day,)).fetchone()
    if gift["gift_dm"]=="on" or (gift["gift_dm"]=="scenario" and qualified):
        queue_gift_messages(db,uid,day,prefix,gift,c["bonus"],now)
    if prefix or not qualified:return
    settings=dict(db.execute("SELECT key,value FROM settings"))
    start=max(date.fromisoformat(settings["campaign_start"]),date.fromisoformat(db.execute("SELECT started_on FROM users WHERE id=?",(uid,)).fetchone()[0]))
    tz=ZoneInfo("Europe/Moscow")
    today=datetime.now(tz).date()
    next_day=max(2,(today-start).days+2)
    next_gift=db.execute("SELECT day,title FROM gifts WHERE active=1 AND day BETWEEN ? AND ? ORDER BY day LIMIT 1",
                         (next_day,int(settings["campaign_days"]))).fetchone()
    if not next_gift:return
    n,title=next_gift
    host=db.execute("SELECT name FROM funnel_hosts WHERE day=?",(n,)).fetchone()
    if host and host[0]: title+=" · "+host[0]
    opens=start+timedelta(days=n-1)
    midnight=int(datetime.combine(opens,datetime.min.time(),tzinfo=tz).timestamp())
    notice(db,uid,f"tomorrow:{n}",max(now+1,midnight-86400),c["tomorrow"].replace("{окошко}",title),midnight)
    if c["hour"]>=0:notice(db,uid,f"daily:{n}",midnight+3600*c["hour"],c["daily"].replace("{окошко}",title),midnight+86400)
