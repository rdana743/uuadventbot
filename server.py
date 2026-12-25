#!/usr/bin/env python3
"""Telegram Advent mini app and lightweight admin API (stdlib only)."""
from __future__ import annotations

from advent_analytics import report as analytics_report
from uteens_analytics import report as uteens_report

import onboarding
import gift_choices
import mailing_content
import admin_access
import audience
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from contextlib import closing, contextmanager
from datetime import datetime, date, time as dtime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
DB_PATH = Path(os.environ.get("ADVENT_DB", ROOT / "advent.sqlite3"))
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_KEY = os.environ.get("ADVENT_ADMIN_KEY", "local-advent-admin")
PORT = int(os.environ.get("PORT", "8000"))
BASE_PATH = os.environ.get("APP_BASE_PATH", "").rstrip("/")
APP_ENV = os.environ.get("APP_ENV", "development")
DEMO_MODE = os.environ.get("DEMO_MODE", "0" if APP_ENV == "production" else "1") == "1"
MOSCOW = ZoneInfo("Europe/Moscow")
WEBHOOK_SECRET = os.environ.get("ADVENT_WEBHOOK_SECRET", "")
APP_URL = os.environ.get("ADVENT_MINIAPP_URL", "https://huma.marketing/advent/").rstrip("/") + "/"
DB_LOCK = threading.RLock()

if APP_ENV == "production" and ADMIN_KEY == "local-advent-admin":
    raise RuntimeError("Set a strong ADVENT_ADMIN_KEY before starting in production.")

SEED_GIFTS = [
    ("Идея, с которой всё начинается", "Творческий старт", "Открой первое окошко и задай направление своему декабрю.", "Запиши идею, которую давно хочется воплотить. Не оценивай её — просто дай ей появиться.", "Мини-практика на 5 минут", "Начать задание", "", "✳"),
    ("Собери свою карту вдохновения", "Дизайн", "Пять образов — и уже виден твой следующий маршрут.", "Найди пять изображений, цветов или слов, которые описывают то, что тебя вдохновляет.", "Шаблон moodboard", "Собрать moodboard", "", "▧"),
    ("История в одном кадре", "Кино", "Посмотри вокруг как режиссёр и поймай момент.", "Сними кадр, который рассказывает маленькую историю без слов.", "Задание дня", "Открыть задание", "", "◉"),
    ("Саундтрек твоего декабря", "Музыка", "Подбери три трека для нового этапа.", "Собери короткий саундтрек своего декабря и придумай ему название.", "Плейлист дня", "Слушать", "", "♫"),
    ("Дай привычному новую роль", "Архитектура", "Один объект, три неожиданных применения.", "Выбери обычный предмет и придумай для него три новые функции.", "Практика наблюдения", "Придумать идеи", "", "⌂"),
    ("Маленький подарок себе", "Забота о себе", "Сегодня можно ничего не доказывать. Только выбрать то, что радует.", "Выбери занятие, которое давно откладывал(а), и выдели на него 15 минут.", "Подарок от UU", "Забрать подарок", "", "✦"),
    ("Придумай механику игры", "Геймдев", "Из простой идеи может вырасти целый мир.", "Придумай правило для игры, в которую можно сыграть с друзьями прямо сейчас.", "Игровая практика", "Начать", "", "⌘"),
    ("Урок, который запомнят", "Образование", "Объясни то, что любишь, необычным способом.", "Научи кого-нибудь одному полезному навыку за одну минуту.", "Микро-урок", "Попробовать", "", "↗"),
    ("Профессия из будущего", "Креативные индустрии", "Представь работу, которой пока нет.", "Придумай название и три задачи для профессии будущего.", "Карьерная практика", "Придумать профессию", "", "⌬"),
    ("Твоя идея заслуживает места", "Специальный подарок", "Оставь место для следующего шага — он может быть ближе, чем кажется.", "Поделись идеей с человеком, который поможет ей вырасти.", "Подарок − 5 000 ₽", "Узнать о скидке", "", "★"),
    ("Письмо себе в новый год", "Рефлексия", "Напиши себе пару строк из сегодняшнего дня.", "Закончи фразу: «В следующем году я хочу попробовать…»", "Письмо себе", "Сохранить письмо", "", "✉"),
    ("Финальное окошко — твой маршрут", "Все школы", "Собери из открытий свой следующий шаг.", "Выбери одно направление, которое хочется исследовать дальше.", "Подарок от Universal University", "Посмотреть программы", "", "↗"),
]

@contextmanager
def connect():
    with closing(sqlite3.connect(DB_PATH, timeout=15)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        with con:
            yield con

DEFAULT_FLOW = [{"text": "Добро пожаловать в адвент Universal University. Школы кино, дизайна, музыки и других направлений собрали задания и подарки в одном календаре.\n\nКаждый день в 00:00 по Москве открывается новое окошко. Открой его до полуночи, и сможешь забрать подарок позже. Пропущенные окошки закрываются.", "button": "Открыть мой адвент"}]

def read_flow(db):
    row = db.execute("SELECT steps FROM bot_flow WHERE id=1").fetchone()
    return json.loads(row[0]) if row else DEFAULT_FLOW

def valid_flow(steps):
    return isinstance(steps,list) and 1 <= len(steps) <= 12 and all(
        isinstance(step,dict) and set(step)=={"text","button"} and
        all(isinstance(step[k],str) and step[k].strip() and len(step[k])<=limit
            for k,limit in (("text",4000),("button",64))) and
        not step["button"].startswith("/") for step in steps)

def init_db():
    with DB_LOCK, connect() as db:
        admin_access.initialize(db)
        onboarding.init(db)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS gifts (
            day INTEGER PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL DEFAULT '', teaser TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '', reward TEXT NOT NULL DEFAULT '', action_label TEXT NOT NULL DEFAULT '',
            action_url TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '✳', active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id TEXT UNIQUE NOT NULL, first_name TEXT NOT NULL DEFAULT '',
            username TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT '', started_on TEXT NOT NULL,
            first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
            medium TEXT NOT NULL DEFAULT '', campaign TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '',
            term TEXT NOT NULL DEFAULT '', start_param TEXT NOT NULL DEFAULT '', consent INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
            event TEXT NOT NULL, day INTEGER, details TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS claims (
            user_id INTEGER NOT NULL REFERENCES users(id), day INTEGER NOT NULL REFERENCES gifts(day),
            claimed_at TEXT NOT NULL, PRIMARY KEY(user_id, day)
        );
        CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, audience TEXT NOT NULL,
            status TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        """)
        db.execute("CREATE TABLE IF NOT EXISTS telegram_updates (id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE IF NOT EXISTS bot_flow(id INTEGER PRIMARY KEY, steps TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS bot_dialog(chat INTEGER PRIMARY KEY, steps TEXT NOT NULL, pos INTEGER NOT NULL)")
        if "gift_dm" not in {r["name"] for r in db.execute("PRAGMA table_info(gifts)")}:
            db.execute("ALTER TABLE gifts ADD COLUMN gift_dm TEXT NOT NULL DEFAULT 'off'")
            db.execute("UPDATE gifts SET gift_dm='scenario'")
        if "task_mode" not in {row["name"] for row in db.execute("PRAGMA table_info(gifts)")}:
            db.execute("ALTER TABLE gifts ADD COLUMN task_mode TEXT NOT NULL DEFAULT 'text'")
        if "image_url" not in {row["name"] for row in db.execute("PRAGMA table_info(gifts)")}:
            db.execute("ALTER TABLE gifts ADD COLUMN image_url TEXT NOT NULL DEFAULT ''")
        db.execute("CREATE TABLE IF NOT EXISTS gift_media(day INTEGER PRIMARY KEY REFERENCES gifts(day), path TEXT UNIQUE, content BLOB NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS submissions(
            user_id INTEGER REFERENCES users(id), day INTEGER REFERENCES gifts(day),
            answer TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(user_id,day))""")
        if "submitted_at" not in {row["name"] for row in db.execute("PRAGMA table_info(submissions)")}:
            db.execute("ALTER TABLE submissions ADD COLUMN submitted_at TEXT")
        db.execute("""CREATE TABLE IF NOT EXISTS mailing_jobs(
            campaign_id INTEGER REFERENCES campaigns(id), chat_id TEXT, status TEXT DEFAULT 'queued',
            PRIMARY KEY(campaign_id,chat_id))""")
        if "scheduled_at" not in {r["name"] for r in db.execute("PRAGMA table_info(campaigns)")}:
            db.execute("ALTER TABLE campaigns ADD COLUMN scheduled_at INTEGER")
            db.execute("ALTER TABLE campaigns ADD COLUMN link_key TEXT")
            db.execute("CREATE UNIQUE INDEX campaign_link ON campaigns(link_key)")
            db.execute("ALTER TABLE mailing_jobs ADD COLUMN clicked_at REAL")
            db.execute("ALTER TABLE mailing_jobs ADD COLUMN converted INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX mailing_clicks ON mailing_jobs(chat_id,clicked_at)")
        if "personal_body" not in {r["name"] for r in db.execute("PRAGMA table_info(mailing_jobs)")}:
            db.execute("ALTER TABLE mailing_jobs ADD COLUMN personal_body TEXT")
            db.execute("ALTER TABLE mailing_jobs ADD COLUMN personal_entities TEXT")
        if "filters" not in {r["name"] for r in db.execute("PRAGMA table_info(campaigns)")}:
            db.execute("ALTER TABLE campaigns ADD COLUMN filters TEXT NOT NULL DEFAULT '{}'")
        if "sources" not in {row["name"] for row in db.execute("PRAGMA table_info(campaigns)")}:
            db.execute("ALTER TABLE campaigns ADD COLUMN sources TEXT")
        if "entities" not in {r["name"] for r in db.execute("PRAGMA table_info(campaigns)")}:
            db.execute("ALTER TABLE campaigns ADD COLUMN entities TEXT NOT NULL DEFAULT '[]'")
            db.execute("ALTER TABLE campaigns ADD COLUMN filenames TEXT NOT NULL DEFAULT '[]'")
        db.execute("""CREATE TABLE IF NOT EXISTS mailing_files(campaign_id INTEGER REFERENCES campaigns(id),
                      pos INTEGER, name TEXT NOT NULL, content BLOB NOT NULL, telegram_file TEXT, PRIMARY KEY(campaign_id,pos))""")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS teen_gifts (
                day INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
                teaser TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', reward TEXT NOT NULL DEFAULT '',
                action_label TEXT NOT NULL DEFAULT '', action_url TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '✳',
                active INTEGER NOT NULL DEFAULT 0, task_mode TEXT NOT NULL DEFAULT 'text',
                image_url TEXT NOT NULL DEFAULT '', gift_dm TEXT NOT NULL DEFAULT 'off');
            CREATE TABLE IF NOT EXISTS teen_claims (
                user_id INTEGER REFERENCES users(id), day INTEGER REFERENCES teen_gifts(day),
                claimed_at TEXT NOT NULL, PRIMARY KEY(user_id,day));
            CREATE TABLE IF NOT EXISTS teen_submissions (
                user_id INTEGER REFERENCES users(id), day INTEGER REFERENCES teen_gifts(day),
                answer TEXT NOT NULL,status TEXT NOT NULL,submitted_at TEXT,PRIMARY KEY(user_id,day));
            CREATE TABLE IF NOT EXISTS teen_gift_media (
                day INTEGER PRIMARY KEY REFERENCES teen_gifts(day),path TEXT UNIQUE,content BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS teen_funnel_hosts (
                day INTEGER PRIMARY KEY REFERENCES teen_gifts(day),name TEXT NOT NULL);
        """)
        db.execute("CREATE TABLE IF NOT EXISTS archived_covers(path TEXT PRIMARY KEY, content BLOB NOT NULL)")
        for table in ("gifts", "teen_gifts"):
            if "icon_url" not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN icon_url TEXT NOT NULL DEFAULT ''")
            if "formatting" not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN formatting TEXT NOT NULL DEFAULT '{{}}'")
        db.executemany("INSERT OR IGNORE INTO teen_gifts(day) VALUES(?)",((day,) for day in range(1,17)))
        defaults = {"campaign_start":"2026-12-15", "timezone":"Europe/Moscow", "campaign_days":"12", "brand":"Universal University", "welcome_title":"Твой декабрь, чтобы создавать новое", "welcome_text":"Открывай по одному окошку каждый день, выполняй короткие задания и собирай свой маршрут."}
        for key, value in defaults.items(): db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key,value))
        db.execute("CREATE INDEX IF NOT EXISTS events_user_event_day ON events(user_id,event,day)")
        old_rule = "Начинаем 15 декабря. Если присоединишься позже, начнёшь с первого окошка. Следующие открываются в полночь по Москве, а пропущенные можно забрать позже."
        new_rule = "Каждый день в 00:00 по Москве открывается новое окошко. Открой его до полуночи, и сможешь забрать подарок позже. Пропущенные окошки закрываются."
        db.execute("UPDATE bot_flow SET steps=replace(steps,?,?) WHERE instr(steps,?)>0", (old_rule,new_rule,old_rule))
        sync_calendar_starts(db)
        for idx, row in enumerate(SEED_GIFTS, 1):
            db.execute("INSERT OR IGNORE INTO gifts(day,title,category,teaser,body,reward,action_label,action_url,icon) VALUES(?,?,?,?,?,?,?,?,?)", (idx,*row))
        gift_choices.install(db)

def now_msk(): return datetime.now(timezone.utc).astimezone(MOSCOW)
def iso_now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def settings(db): return {r["key"]:r["value"] for r in db.execute("SELECT key,value FROM settings")}
def track(db, user_id, event, day=None, details=None):
    db.execute("INSERT INTO events(user_id,event,day,details,created_at) VALUES(?,?,?,?,?)", (user_id,event,day,json.dumps(details or {},ensure_ascii=False),iso_now()))

def parse_start_param(param):
    values = {"source":"", "medium":"", "campaign":"", "content":"", "term":""}
    if not param: return values
    # Supports Telegram-safe payloads such as s-google_m-ads_c-winter, as well
    # as descriptive pairs such as source-google_campaign-winter.
    aliases = {"s":"source", "m":"medium", "c":"campaign", "ct":"content", "t":"term"}
    for pair in param.split("_"):
        if "-" in pair:
            key, val = pair.split("-",1)
            key = aliases.get(key, key.removeprefix("utm_"))
            if key in values: values[key] = urllib.parse.unquote(val)
    return values

def validate_init_data(init_data):
    if not BOT_TOKEN or not init_data: return None
    params = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received = params.pop("hash", "")
    if not received: return None
    check = "\n".join(f"{k}={v}" for k,v in sorted(params.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received): return None
    try:
        auth_date = int(params.get("auth_date", "0"))
        if not -60 <= time.time() - auth_date <= 86400: return None
        user = json.loads(params.get("user", "{}"))
        if not user.get("id"): return None
        return user, params.get("start_param", "")
    except Exception: return None

def sync_calendar_starts(db):
    # first_seen is UTC. The campaign uses Moscow calendar days (UTC+3).
    start = settings(db)["campaign_start"]
    db.execute("""UPDATE users SET started_on=max(:start,date(first_seen,'+3 hours'))
                  WHERE started_on<>max(:start,date(first_seen,'+3 hours'))""", {"start":start})


def campaign_day(start):
    return (now_msk().date() - date.fromisoformat(start)).days + 1


def calendar_access(db, uid, prefix):
    cfg = settings(db)
    start = cfg["campaign_start"]
    today = campaign_day(start)
    limit = (db.execute("SELECT max(day) FROM teen_gifts").fetchone()[0] or 0
             if prefix else int(cfg["campaign_days"]))
    # Only an actual opening on the scheduled Moscow date reserves a window.
    allowed = {row[0] for row in db.execute("""
        SELECT DISTINCT day FROM events WHERE user_id=? AND event=?
        AND date(created_at,'+3 hours')=date(?,(day-1)||' days')
        AND day<?""", (uid, prefix+"gift_open", start, today))}
    if 1 <= today <= limit:
        allowed.add(today)
    claims = {r[0] for r in db.execute(f"SELECT day FROM {prefix}claims WHERE user_id=?", (uid,))}
    statuses = dict(db.execute(f"SELECT day,status FROM {prefix}submissions WHERE user_id=?", (uid,)))
    allowed.update(claims)
    allowed.update(day for day in statuses if day <= today)
    return today, {day for day in allowed if 1 <= day <= limit}, claims, statuses


def overview(db):
    cfg = settings(db)
    today = now_msk().date()
    start = date.fromisoformat(cfg["campaign_start"])
    first = db.execute("SELECT title,body,reward,active,image_url,task_mode FROM gifts WHERE day=1").fetchone()
    upcoming = db.execute("SELECT min(day) FROM gifts WHERE active=1 AND day BETWEEN ? AND ?",
                          (max(1,(today-start).days+2),int(cfg["campaign_days"]))).fetchone()[0]
    next_date = start + timedelta(days=upcoming-1) if upcoming else None
    queue = db.execute("""SELECT count(*) AS pending,
        CASE WHEN count(submitted_at)=count(*) THEN min(submitted_at) END AS oldest
        FROM submissions WHERE status='pending' AND day!=?""", (gift_choices.DAY,)).fetchone()
    return {"first":dict(first) if first else None,"early":today<start,
            "next_day":upcoming,"next_date":next_date.isoformat() if next_date else None,
            "queue":dict(queue)}

def create_or_touch_user(db, telegram_user, start_param):
    now = now_msk()
    seen = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    uid = str(telegram_user.get("id")); curr = db.execute("SELECT * FROM users WHERE telegram_id=?",(uid,)).fetchone()
    utm = parse_start_param(start_param)
    if curr:
        db.execute("UPDATE users SET first_name=?,username=?,language=?,last_seen=? WHERE id=?", (telegram_user.get("first_name", ""),telegram_user.get("username", ""),telegram_user.get("language_code", ""),iso_now(),curr["id"]))

        return db.execute("SELECT * FROM users WHERE id=?",(curr["id"],)).fetchone(),False
    db.execute("""INSERT INTO users(telegram_id,first_name,username,language,started_on,first_seen,last_seen,source,medium,campaign,content,term,start_param)
      VALUES(?,?,?,?,max(?,(SELECT value FROM settings WHERE key='campaign_start')),?,?,?,?,?,?,?,?)""", (uid,telegram_user.get("first_name", ""),telegram_user.get("username", ""),telegram_user.get("language_code", ""),now.date().isoformat(),seen,seen,utm["source"],utm["medium"],utm["campaign"],utm["content"],utm["term"],start_param))
    row=db.execute("SELECT * FROM users WHERE telegram_id=?",(uid,)).fetchone(); track(db,row["id"],"bot_entry",details={"start_param":start_param})
    return row,True

def returning_participant(db, user, prefix=""):
    uid=user["id"]
    today, allowed, claims, _ = calendar_access(db, uid, prefix)
    total = len(claims)
    gift=db.execute(f"""SELECT g.day,g.title,h.name,c.day AS claimed,s.status
        FROM {prefix}gifts g LEFT JOIN {prefix}funnel_hosts h ON h.day=g.day
        LEFT JOIN {prefix}claims c ON c.day=g.day AND c.user_id=?
        LEFT JOIN {prefix}submissions s ON s.day=g.day AND s.user_id=?
        WHERE g.active=1 AND g.day=?""",(uid,uid,today if today in allowed else 0)).fetchone()
    body="Продолжим с твоего окошка?" if total==0 else f"С возвращением. В твоей коллекции подарков — {total}."
    if gift and gift["claimed"] is None:
        host=f" · {gift['name']}" if gift["name"] else ""
        body+=f"\n\nОкошко №{gift['day']}{host} — «{gift['title']}»."
        pending=gift["status"]=="pending"
        if pending: body+=" Работа на проверке. Здесь появится подарок после одобрения."
        label="Посмотреть задание" if pending else "Открыть окошко"
        target=f"?section=calendar&day={gift['day']}"
    elif total:
        body+=" Подарок из этого окошка уже там."
        label,target="Мои подарки","?section=collection"
    else:
        body="Сегодня нового окошка нет. Загляни в календарь."
        label,target="Открыть календарь","?section=calendar"
    return {"text":body,"reply_markup":{"inline_keyboard":[[{"text":label,"web_app":{"url":APP_URL+target+("&branch=uteens" if prefix else "")}}]]}}


def valid_link(value):
    try:
        url=urllib.parse.urlsplit(value)
        return url.scheme=="https" and bool(url.hostname) and not any(c.isspace() for c in value)
    except ValueError:
        return False

def window_icons(db):
    assets = ROOT / "static"
    icons = [str(file.relative_to(assets)) for group in ("schools","winter")
             for file in sorted((assets / "art" / group).glob("*.webp"))]
    icons.extend(row[0] for row in db.execute(
        "SELECT path FROM gift_media UNION SELECT path FROM teen_gift_media UNION SELECT path FROM archived_covers"))
    return icons


def public_gift(gift, today, allowed, claimed, status):
    item = {key:gift[key] for key in ("day","title","icon","active","image_url","school","icon_url")}
    item.update(unlocked=gift["day"] in allowed, missed=gift["day"] < today and gift["day"] not in allowed, claimed=claimed)
    if item["unlocked"]:
        item.update({key:gift[key] for key in ("category","teaser","body","task_mode")})
        formatting=json.loads(gift["formatting"])
        if not claimed:
            formatting.pop("reward",None)
        item["formatting"]=formatting
        item["submission_status"]=None if gift["task_mode"]=="direct" else status
        if claimed:
            item["document_status"]=gift["document_status"]
            item.update({key:gift[key] for key in ("reward","action_url","action_label")})
    return item

def grant_reward(db, uid, day, completed_task=True, prefix="", choice=None):
    if not prefix and day == gift_choices.DAY and choice not in gift_choices.OPTIONS:
        raise ValueError("Missing gift choice")
    if db.execute(f"INSERT OR IGNORE INTO {prefix}claims VALUES(?,?,?)",(uid,day,iso_now())).rowcount:
        if completed_task: track(db,uid,prefix+"task_complete",day)
        if choice:
            gift_choices.save(db, uid, choice)
        track(db,uid,prefix+"gift_claim",day, {"choice": choice} if choice else None)
        db.execute("""UPDATE mailing_jobs SET converted=1 WHERE rowid=(
            SELECT j.rowid FROM mailing_jobs j JOIN users u ON u.telegram_id=j.chat_id
            WHERE u.id=? AND j.clicked_at>=? ORDER BY j.clicked_at DESC LIMIT 1)""",(uid,time.time()-72*3600))
        onboarding.reward(db,uid,day,prefix,gift_choices.OPTIONS.get(choice))

def rowdict(row): return dict(row) if row else None

def schedule_time(value):
    try:
        stamp=int(datetime.strptime(value,"%Y-%m-%dT%H:%M").replace(tzinfo=MOSCOW).timestamp())
    except (ValueError,TypeError):
        raise ValueError("Укажите дату и время по Москве")
    if stamp<=time.time():raise ValueError("Выберите время в будущем")
    return stamp


def campaign_people(selection):
    return "SELECT u.telegram_id,u.first_name,p.direction,(SELECT count(*) FROM claims c WHERE c.user_id=u.id) AS gift_count"+selection+" ORDER BY u.id"


def launch_due_campaign(db):
    campaign=db.execute("SELECT * FROM campaigns WHERE status='scheduled' AND scheduled_at<=? ORDER BY scheduled_at LIMIT 1",(time.time(),)).fetchone()
    if not campaign:return
    selection,params=mailing_selection(campaign["audience"],json.loads(campaign["sources"] or "null"),**json.loads(campaign["filters"]))
    limit=mailing_content.body_limit(len(json.loads(campaign["filenames"])))
    styles=json.loads(campaign["entities"])
    count=0
    for person in db.execute(campaign_people(selection),params):
        try:
            body,entities=mailing_content.personalize(campaign["body"],styles,person,limit)
            status="queued"
        except ValueError:
            body,entities,status=None,None,"failed"
        db.execute("INSERT INTO mailing_jobs(campaign_id,chat_id,personal_body,personal_entities,status) VALUES(?,?,?,?,?)",
                   (campaign["id"],person["telegram_id"],body,entities,status))
        count+=1
    db.execute("UPDATE campaigns SET status=? WHERE id=?",("sending" if count else "sent",campaign["id"]))


def process_mailings():
    # A connection lost after sendMessage may already have delivered. Never replay it blindly.
    with connect() as db:
        db.execute("UPDATE mailing_jobs SET status='failed' WHERE status='inflight'")
    while True:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            launch_due_campaign(db)
            db.execute("""UPDATE mailing_jobs SET status='skipped' WHERE status='queued' AND chat_id IN
                       (SELECT u.telegram_id FROM users u JOIN funnel_people p ON p.uid=u.id WHERE p.paused=1)""")
            db.execute("""UPDATE campaigns SET
                sent=(SELECT count(*) FROM mailing_jobs WHERE campaign_id=campaigns.id AND status='sent'),
                failed=(SELECT count(*) FROM mailing_jobs WHERE campaign_id=campaigns.id AND status='failed'),
                status=CASE WHEN EXISTS(SELECT 1 FROM mailing_jobs WHERE campaign_id=campaigns.id AND status='queued') THEN 'sending'
                    WHEN EXISTS(SELECT 1 FROM mailing_jobs WHERE campaign_id=campaigns.id AND status='failed') THEN 'partial' ELSE 'sent' END
                WHERE status='sending' AND EXISTS(SELECT 1 FROM mailing_jobs WHERE campaign_id=campaigns.id)""")
            job=db.execute("""SELECT campaign_id,chat_id,coalesce(personal_body,body),coalesce(personal_entities,entities),link_key FROM mailing_jobs JOIN campaigns ON campaigns.id=campaign_id
                              WHERE mailing_jobs.status='queued' ORDER BY campaign_id LIMIT 1""").fetchone()
            if job:
                cid,chat,message,entities,key=job
                files=db.execute("SELECT name,telegram_file,CASE WHEN telegram_file IS NULL THEN content END AS content FROM mailing_files WHERE campaign_id=? ORDER BY pos",(cid,)).fetchall()
                db.execute("UPDATE mailing_jobs SET status='inflight' WHERE campaign_id=? AND chat_id=?",(cid,chat))
        if not job:
            time.sleep(2)
            continue
        delay=0.06
        outcome="failed"
        file_ids=[]
        try:
            file_ids=mailing_content.send(chat,message,entities,files,os.environ.get("TELEGRAM_SEND_RELAY"),
                                          os.environ.get("TELEGRAM_RELAY_SECRET",""),BOT_TOKEN,
                                          "https://t.me/uuadvent_bot?start=mail_"+key if key else None)
            outcome="sent"
        except urllib.error.HTTPError as error:
            if error.code==429:
                try:
                    delay=max(1,int(json.load(error)["parameters"]["retry_after"]))
                    outcome="queued"
                except (KeyError,ValueError,TypeError):
                    pass
        except (OSError,ValueError):
            pass
        with connect() as db:
            db.executemany("UPDATE mailing_files SET telegram_file=? WHERE campaign_id=? AND pos=?",
                           ((file_id,cid,pos) for pos,file_id in enumerate(file_ids)))
            db.execute("UPDATE mailing_jobs SET status=? WHERE campaign_id=? AND chat_id=?",(outcome,cid,chat))
        time.sleep(delay)

def set_calendar_menu(chat=None):
    payload={"menu_button":{"type":"commands"}}
    if chat is not None:
        payload={"chat_id":chat,"menu_button":{"type":"web_app","text":"Адвент","web_app":{"url":APP_URL}}}
    relay=os.environ.get("TELEGRAM_SEND_RELAY")
    endpoint=urllib.parse.urljoin(relay,"setChatMenuButton") if relay else f"https://api.telegram.org/bot{BOT_TOKEN}/setChatMenuButton"
    headers={"Content-Type":"application/json"}
    if relay: headers["Authorization"]="Bearer "+os.environ.get("TELEGRAM_RELAY_SECRET","")
    request=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),headers=headers)
    with urllib.request.urlopen(request,timeout=10) as response:
        if not json.load(response).get("ok"): raise ValueError("Telegram menu update failed")


def sync_calendar_menus():
    default_set=False
    while True:
        try:
            if not default_set:
                set_calendar_menu()
                default_set=True
            with connect() as db:
                row=db.execute("""SELECT u.id,u.telegram_id FROM funnel_people p JOIN users u ON u.id=p.uid
                    LEFT JOIN calendar_menu_sync m ON m.uid=p.uid WHERE coalesce(p.phone,'')!=''
                    AND coalesce(m.target,'')!=? ORDER BY p.changed DESC LIMIT 1""",(APP_URL,)).fetchone()
            if not row:
                time.sleep(2)
                continue
            try:
                set_calendar_menu(row["telegram_id"])
            except urllib.error.HTTPError as error:
                if error.code not in (400,403): raise
                # A blocked or unavailable chat can be retried on its next /start.
            with connect() as db:
                db.execute("INSERT OR REPLACE INTO calendar_menu_sync VALUES(?,?)",(row["id"],APP_URL))
            time.sleep(.2)
        except (OSError,ValueError,sqlite3.Error):
            time.sleep(30)


def process_funnel_notices():
    while True:
        try:
            now=int(time.time())
            with connect() as db:
                row=db.execute("""SELECT n.uid,n.kind,n.body,u.telegram_id FROM funnel_notices n
                    JOIN users u ON n.uid=u.id LEFT JOIN funnel_people p ON p.uid=n.uid
                    WHERE coalesce(p.paused,0)=0 AND (n.kind LIKE 'gift:%' OR (? AND p.uid IS NOT NULL)) AND n.status='queued' AND n.due<=? AND n.expires>?
                    AND (n.kind!='step' OR (p.agreed IS NOT NULL AND p.stage NOT IN ('ready','consent') AND ?)) ORDER BY n.due,n.rowid LIMIT 1""",(onboarding.config(db)["enabled"],now,now,onboarding.daytime(now)==now)).fetchone()
                if row and row["kind"].startswith("daily:") and db.execute("SELECT 1 FROM claims WHERE user_id=? AND day=?",(row["uid"],row["kind"].split(":")[1])).fetchone():
                    db.execute("UPDATE funnel_notices SET status='skipped' WHERE uid=? AND kind=?",(row["uid"],row["kind"]))
                    row=None
                if row:
                    db.execute("UPDATE funnel_notices SET status='inflight' WHERE uid=? AND kind=?",(row["uid"],row["kind"]))
            if not row:
                time.sleep(3)
                continue
            status="sent"
            retry_at=now
            try:
                files=[]
                message=row["body"]
                if row["kind"].startswith("gift:") and row["kind"].endswith(":file"):
                    with connect() as db:
                        document=db.execute("SELECT name,content FROM gift_documents WHERE id=?",(message,)).fetchone()
                    if document is None: raise ValueError("Missing gift document")
                    files=[dict(document,telegram_file="")]
                    message=""
                mailing_content.send(row["telegram_id"],message,"[]",files,os.environ.get("TELEGRAM_SEND_RELAY"),os.environ.get("TELEGRAM_RELAY_SECRET",""),BOT_TOKEN)
            except urllib.error.HTTPError as error:
                status="failed"
                if error.code==429:
                    retry_at=now+int(json.load(error).get("parameters",{}).get("retry_after",60))
                    status="queued"
            except (OSError,ValueError,KeyError):status="failed"
            with connect() as db:
                db.execute("UPDATE funnel_notices SET status=?,due=? WHERE uid=? AND kind=? AND status='inflight'",(status,retry_at,row["uid"],row["kind"]))
        except (sqlite3.Error,OSError,ValueError):time.sleep(3)


def mailing_selection(audience, sources, track="", direction=""):
    conditions, params = ["coalesce(p.paused,0)=0"], []
    if track not in ("","teen","higher","adult"): raise ValueError("Неверный трек")
    if not isinstance(direction,str) or len(direction)>64: raise ValueError("Неверное направление")
    for field,value in (("track",track),("direction",direction)):
        if value:
            conditions.append("p."+field+"=?")
            params.append(value)
    if audience == "active":
        conditions.append("u.last_seen>=?")
        params.append((datetime.now(timezone.utc)-timedelta(days=7)).isoformat())
    elif audience in ("claimed","not_claimed"):
        exists = "EXISTS (SELECT 1 FROM claims c WHERE c.user_id=u.id)"
        conditions.append(exists if audience=="claimed" else "NOT "+exists)
    elif audience != "all":
        raise ValueError("Неверный сегмент")
    if sources is not None:
        if not isinstance(sources,list) or len(sources)>500 or not all(isinstance(s,str) for s in sources):
            raise ValueError("Неверный список источников")
        placeholders = ",".join("?" for _ in sources)
        conditions.append(f"u.source IN ({placeholders})" if sources else "0")
        params.extend(sources)
    return " FROM users u LEFT JOIN funnel_people p ON p.uid=u.id" + (" WHERE "+" AND ".join(conditions) if conditions else ""), params

WISH_INVITES = json.loads((ROOT/"static"/"wish-invites.json").read_text())
WISH_BOT_LINK = "https://t.me/uuadvent_bot?start=s-sharing_c-advent2026"


def wish_message(style):
    invite = WISH_INVITES[style]
    return {"message_text":invite["text"]+'\n\n<a href="'+WISH_BOT_LINK+'">'+invite["link"]+'</a>',
            "parse_mode":"HTML","link_preview_options":{"is_disabled":True}}


def prepare_wish(user_id,style):
    result={"type":"article","id":style,"title":WISH_INVITES[style]["label"],
            "input_message_content":wish_message(style)}
    relay=os.environ.get("TELEGRAM_SEND_RELAY")
    endpoint=urllib.parse.urljoin(relay,"prepare") if relay else f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage"
    headers={"User-Agent":"HUMA-Advent/1.0"}
    if relay: headers["Authorization"]="Bearer "+os.environ.get("TELEGRAM_RELAY_SECRET","")
    body=urllib.parse.urlencode({"user_id":user_id,"result":json.dumps(result,ensure_ascii=False),
                                 "allow_user_chats":"true","allow_group_chats":"true"})
    request=urllib.request.Request(endpoint,data=body.encode(),headers=headers)
    with urllib.request.urlopen(request,timeout=8) as response:
        return json.load(response)["result"]["id"]


class Handler(BaseHTTPRequestHandler):
    server_version = "AdventMiniApp/1.0"
    def log_message(self, fmt, *args): print(f"[{self.log_date_time_string()}] {fmt % args}")
    def audit(self, status):
        if getattr(self,"actor",None) and hasattr(self,"audit_db"):
            db=self.audit_db
            if status>=400: db.rollback()
            db.execute("INSERT INTO panel_audit(at,actor,method,action,detail,status) VALUES(?,?,?,?,?,?)",
                       (iso_now(),self.actor["name"],self.command,self.route_path().rsplit("/",1)[-1],
                        getattr(self,"audit_detail",""),status))
            db.commit()
    def json(self, data, status=200):
        self.audit(status)
        raw=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(raw))); self.send_header("Cache-Control","no-store"); self.send_header("Access-Control-Allow-Origin","*"); self.send_header("Access-Control-Allow-Headers","Content-Type, X-Admin-Key, X-Telegram-Init-Data"); self.send_header("Access-Control-Allow-Methods","GET, POST, PUT, OPTIONS"); self.end_headers(); self.wfile.write(raw)
    def body(self):
        size=int(self.headers.get("Content-Length","0")); return json.loads(self.rfile.read(size) or b"{}")
    def admin(self,db):
        self.audit_db=db
        self.session_token=self.headers.get("Authorization","").removeprefix("Bearer ")
        self.actor=admin_access.identify(db,self.session_token) if self.session_token else None
        legacy=self.headers.get("X-Admin-Key","")
        if not self.actor and legacy and hmac.compare_digest(legacy.encode(),ADMIN_KEY.encode()):
            self.actor=admin_access.OWNER
        return bool(self.actor)
    def route_path(self):
        path=urllib.parse.urlparse(self.path).path
        if not BASE_PATH:return path
        if path==BASE_PATH:return "/"
        if path.startswith(BASE_PATH+"/"):return path[len(BASE_PATH):]
        return ""
    def calendar_prefix(self):
        params=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        return "teen_" if params.get("branch")==["uteens"] else ""

    def user(self,db):
        init=self.headers.get("X-Telegram-Init-Data","")
        validated=validate_init_data(init)
        if validated: return create_or_touch_user(db,*validated)[0]
        if not BOT_TOKEN and DEMO_MODE:
            return create_or_touch_user(db,{"id":900000001,"first_name":"Гость","username":"demo_user","language_code":"ru"},"demo")[0]
        return None
    def do_OPTIONS(self): self.json({"ok":True})
    def audience_request(self, data, *, export=False):
        # Use a separate read snapshot. Neither compression nor the download
        # should hold the global bot lock or a SQLite read transaction.
        with connect() as db:
            if not self.admin(db):
                return self.json({"error":"Войдите в панель"}, 401)
            if not isinstance(data, dict):
                return self.json({"error":"Проверьте параметры запроса"}, 400)
            fmt = data.get("format")
            if export and (not isinstance(fmt, str) or fmt not in audience.MIME_TYPES):
                return self.json({"error":"Выберите Excel или CSV"}, 400)
            try:
                db.execute("BEGIN")
                rows, total = audience.select_users(db, data.get("search", ""), export=export)
                db.commit()
                if not export:
                    return self.json({"users":[dict(row) for row in rows], "total":total})
                if not total:
                    return self.json({"error":"Нет участников для выгрузки"}, 400)
                raw = audience.xlsx_file(rows) if fmt == "xlsx" else audience.csv_file(rows)
            except ValueError as exc:
                return self.json({"error":str(exc)}, 400)
            self.audit_detail = f"{fmt.upper()} · {total} строк"
            self.audit(200)
        name = f"uu-audience-{now_msk():%Y-%m-%d_%H-%M-%S}.{fmt}"
        self.send_response(200)
        self.send_header("Content-Type", audience.MIME_TYPES[fmt])
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path=self.route_path()
        if path=="/api/admin/users":
            return self.audience_request({})
        prefix=self.calendar_prefix()
        with DB_LOCK, connect() as db:
            if path.startswith("/api/admin/"):
                if not self.admin(db): return self.json({"error":"Войдите в панель"},401)
                if path in ("/api/admin/accounts","/api/admin/audit") and not self.actor["owner"]:
                    return self.json({"error":"Доступно только владельцу"},403)
            if path=="/api/admin/session": return self.json(self.actor)
            if path=="/api/admin/accounts":
                return self.json({"accounts":[admin_access.OWNER]+[{"name":r[0],"owner":False} for r in db.execute("SELECT name FROM panel_accounts ORDER BY login")]})
            if path=="/api/admin/audit":
                before=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("before",["0"])[0]
                if not before.isascii() or not before.isdigit() or len(before)>18:
                    return self.json({"error":"Некорректная страница"},400)
                rows=db.execute("SELECT * FROM panel_audit WHERE ?=0 OR id<? ORDER BY id DESC LIMIT 51",(int(before),int(before))).fetchall()
                return self.json({"items":[dict(r) for r in rows[:50]],"more":len(rows)>50})
            if path=="/api/admin/analytics":
                params=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query,keep_blank_values=True)
                period=params.get("period",["all"])[0]
                if period not in ("all","7","30"): return self.json({"error":"Некорректный период"},400)
                return self.json(analytics_report(db,params.get("source",[None])[0],period,now_msk().date()))
            if path.startswith(("/gift-media/","/teen_gift-media/")):
                prefix="teen_" if path.startswith("/teen_") else ""
                row=db.execute(f"SELECT content FROM {prefix}gift_media WHERE path=?",(path.lstrip("/"),)).fetchone()
                if not row:
                    row=db.execute("SELECT content FROM archived_covers WHERE path=?",(path.lstrip("/"),)).fetchone()
                if not row: return self.json({"error":"Not found"},404)
                self.send_response(200)
                self.send_header("Content-Type","image/jpeg")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Cache-Control","public, max-age=86400")
                self.send_header("Content-Length",str(len(row[0])))
                self.end_headers()
                self.wfile.write(row[0])
                return
            if path=="/api/health": return self.json({"ok":True,"telegram_configured":bool(BOT_TOKEN)})
            if path=="/api/me":
                user=self.user(db)
                if not user: return self.json({"error":"Telegram auth required"},401)
                if BOT_TOKEN and not onboarding.has_phone(db,user["id"]):
                    return self.json({"code":"phone_required","error":"Отправь /start в чате с ботом и поделись своим контактом."},403)
                track(db,user["id"],prefix+"calendar_view")
                if prefix and urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("via") == ["main"]:
                    track(db, user["id"], "teen_switch_from_main")
                cfg=settings(db)
                if prefix: cfg.update(campaign_days=str(db.execute("SELECT max(day) FROM teen_gifts").fetchone()[0]),welcome_text="Окошки готовят ВО, МКТ и Uteens. Скоро здесь появится первое задание.")
                available, allowed, claims, statuses = calendar_access(db,user["id"],prefix)
                gifts=db.execute(f"SELECT g.*, h.name AS school,n.status AS document_status FROM {prefix}gifts g LEFT JOIN {prefix}funnel_hosts h ON h.day=g.day LEFT JOIN funnel_notices n ON n.uid=? AND n.kind=('gift:' || ? || g.day || ':file') WHERE g.active=1 AND g.day<=? ORDER BY g.day",(user["id"],prefix,int(cfg["campaign_days"]))).fetchall()
                items = [public_gift(g, available, allowed, g["day"] in claims, statuses.get(g["day"])) for g in gifts]
                if not prefix:
                    for item in items:
                        if item["day"] == gift_choices.DAY:
                            gift_choices.present(db, user["id"], item)
                return self.json({"onboarding":onboarding.profile(db,user["id"]),"school_tag":user["source"],"user":{"id":user["telegram_id"],"name":user["first_name"],"username":user["username"],"started_on":user["started_on"]},"settings":cfg,"available_days":available,"gifts":items})
            if path=="/api/admin/funnel":
                counts=dict(db.execute("SELECT stage,count(*) FROM funnel_people GROUP BY stage"))
                pending=db.execute("SELECT count(*) FROM funnel_people WHERE crm_status='pending'").fetchone()[0]
                return self.json({"config":onboarding.config(db),"counts":counts,"pending":pending})
            if path=="/api/admin/flow":
                return self.json({"steps":read_flow(db)})
            if path=="/api/admin/submissions":
                rows=db.execute(f"""SELECT s.*,u.first_name FROM {prefix}submissions s JOIN users u ON u.id=s.user_id
                                   WHERE status='pending' AND s.day!=? ORDER BY s.rowid LIMIT 100""", (0 if prefix else gift_choices.DAY,))
                return self.json({"items":[dict(row) for row in rows]})
            if path=="/api/admin/mailing-sources":
                return self.json({"tracks":onboarding.config(db)["tracks"],"directions":[r[0] for r in db.execute("SELECT DISTINCT direction FROM funnel_people WHERE direction IS NOT NULL ORDER BY direction")],"sources":[r[0] for r in db.execute("SELECT DISTINCT source FROM users ORDER BY source COLLATE NOCASE")]})
            if path=="/api/admin/summary":
                if urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("view")==["dashboard"]:
                    return self.json({"overview":overview(db),"telegram_configured":bool(BOT_TOKEN),"campaigns":[dict(r) for r in db.execute("SELECT * FROM campaigns WHERE status='scheduled' OR id IN (SELECT id FROM campaigns ORDER BY id DESC LIMIT 8) ORDER BY id DESC")]})
                user_count=db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                events={r[0]:r[1] for r in db.execute("SELECT event,COUNT(*) FROM events GROUP BY event")}
                funnel=[{"step":"Запустили бота","value":user_count},{"step":"Открыли календарь","value":db.execute("SELECT COUNT(DISTINCT user_id) FROM events WHERE event='calendar_view'").fetchone()[0]},{"step":"Открыли подарок","value":db.execute("SELECT COUNT(DISTINCT user_id) FROM events WHERE event='gift_open'").fetchone()[0]},{"step":"Забрали подарок","value":db.execute("SELECT COUNT(DISTINCT user_id) FROM claims").fetchone()[0]}]
                utms=[dict(r) for r in db.execute("SELECT COALESCE(NULLIF(source,''),'без метки') AS source,medium,campaign,content,term,COUNT(*) AS users FROM users GROUP BY source,medium,campaign,content,term ORDER BY users DESC LIMIT 30")]
                daily=[dict(r) for r in db.execute("SELECT substr(first_seen,1,10) AS day,COUNT(*) AS users FROM users GROUP BY day ORDER BY day DESC LIMIT 14")]
                giftstats=[dict(r) for r in db.execute("SELECT g.day,g.title,COUNT(DISTINCT CASE WHEN e.event='gift_open' THEN e.user_id END) AS opens,COUNT(DISTINCT c.user_id) AS claims FROM gifts g LEFT JOIN events e ON e.day=g.day LEFT JOIN claims c ON c.day=g.day GROUP BY g.day ORDER BY g.day")]
                return self.json({"users":user_count,"events":events,"funnel":funnel,"utms":utms,"daily":list(reversed(daily)),"giftstats":giftstats,"telegram_configured":bool(BOT_TOKEN),"campaigns":[dict(r) for r in db.execute("SELECT * FROM campaigns WHERE status='scheduled' OR id IN (SELECT id FROM campaigns ORDER BY id DESC LIMIT 8) ORDER BY id DESC")]})
            if path=="/api/admin/gifts":
                items = [dict(r) for r in db.execute(f"SELECT g.*,COALESCE(h.name,'') AS host,d.name AS document_name FROM {prefix}gifts g LEFT JOIN {prefix}funnel_hosts h ON h.day=g.day LEFT JOIN window_documents w ON w.branch=? AND w.day=g.day LEFT JOIN gift_documents d ON d.id=w.document ORDER BY g.day",(prefix,))]
                if not prefix:
                    counts = dict(db.execute("SELECT option_id,count(*) FROM gift_selections WHERE day=? GROUP BY option_id", (gift_choices.DAY,)))
                    for item in items:
                        if item["day"] == gift_choices.DAY:
                            item["choices"] = [dict(opt, id=key, count=counts.get(key, 0))
                                               for key, opt in gift_choices.OPTIONS.items()]
                return self.json({"icons":window_icons(db),"gifts":items,"settings":settings(db)})
            return self.static(path)
    def do_POST(self):
        path=self.route_path()
        prefix=self.calendar_prefix()
        if path=="/telegram":
            supplied=self.headers.get("X-Telegram-Bot-Api-Secret-Token","")
            if not WEBHOOK_SECRET or not secrets.compare_digest(supplied.encode(),WEBHOOK_SECRET.encode()):
                return self.json({"error":"Forbidden"},403)
            update=self.body()
            msg=update.get("message",{})
            chat=msg.get("chat",{})
            words=msg.get("text","").split(maxsplit=1)
            if chat.get("type")!="private" or (not words and not msg.get("contact")):
                return self.json({"ok":True})
            with DB_LOCK, connect() as db:
                if not db.execute("INSERT OR IGNORE INTO telegram_updates VALUES(?)",(update["update_id"],)).rowcount:
                    return self.json({"ok":True})
                start=bool(words and words[0].split("@")[0]=="/start")
                if start:
                    if len(words)>1 and words[1].startswith("mail_"):
                        db.execute("""UPDATE mailing_jobs SET clicked_at=? WHERE chat_id=? AND status IN ('sent','inflight')
                                   AND campaign_id=(SELECT id FROM campaigns WHERE link_key=?)""",(time.time(),str(chat["id"]),words[1][5:]))
                    style=words[1].removeprefix("wishinvite-") if len(words)>1 and words[1].startswith("wishinvite-") else None
                    if style in WISH_INVITES:
                        content=wish_message(style)
                        return self.json({"method":"sendMessage","chat_id":chat["id"],"text":content["message_text"],
                                          "parse_mode":"HTML","link_preview_options":content["link_preview_options"]})
                    user,_=create_or_touch_user(db,msg["from"],words[1] if len(words)>1 else "")
                    db.execute("DELETE FROM calendar_menu_sync WHERE uid=?",(user["id"],))
                else:
                    user=db.execute("SELECT * FROM users WHERE telegram_id=?",(str(msg["from"]["id"]),)).fetchone()
                if user:
                    response=onboarding.reply(db,user,msg,start,APP_URL)
                    if response and start:
                        profile=onboarding.profile(db,user["id"])
                        if profile and onboarding.has_phone(db,user["id"]): response=returning_participant(db,user,onboarding.calendar_prefix(profile["track"]))
                    if response:return self.json({"method":"sendMessage","chat_id":chat["id"],**response})
                if not user or not onboarding.has_phone(db,user["id"]):
                    return self.json({"method":"sendMessage","chat_id":chat["id"],"text":"Отправь /start и поделись своим контактом, чтобы открыть адвент."})
                if start:
                    steps, pos = read_flow(db), 0
                else:
                    dialog=db.execute("SELECT steps,pos FROM bot_dialog WHERE chat=?",(chat["id"],)).fetchone()
                    if not dialog:
                        return self.json({"ok":True})
                    steps, pos = json.loads(dialog["steps"]), dialog["pos"]
                    if msg.get("text") != steps[pos]["button"]:
                        return self.json({"ok":True})
                    pos += 1
                step=steps[pos]
                button={"text":step["button"]}
                if pos==len(steps)-1:
                    db.execute("DELETE FROM bot_dialog WHERE chat=?",(chat["id"],))
                    button["web_app"]={"url":APP_URL}
                    markup={"inline_keyboard":[[button]]}
                else:
                    db.execute("INSERT OR REPLACE INTO bot_dialog VALUES(?,?,?)",(chat["id"],json.dumps(steps),pos))
                    markup={"keyboard":[[button]],"resize_keyboard":True,"one_time_keyboard":True}
            return self.json({"method":"sendMessage","chat_id":chat["id"],"text":step["text"],"reply_markup":markup})
        data=self.body()
        if path in ("/api/admin/users", "/api/admin/users-export"):
            return self.audience_request(data, export=path.endswith("-export"))
        if path=="/api/wishlist/invite":
            auth=validate_init_data(self.headers.get("X-Telegram-Init-Data",""))
            if not auth: return self.json({"error":"Открой адвент в Telegram"},401)
            style=data.get("style")
            if not isinstance(style,str) or style not in WISH_INVITES: return self.json({"error":"Выберите приглашение"},400)
            try: message_id=prepare_wish(auth[0]["id"],style)
            except (OSError,ValueError,KeyError,TypeError):
                return self.json({"error":"Попробуйте ещё раз или получите приглашение в боте"},503)
            return self.json({"id":message_id})
        with DB_LOCK, connect() as db:
            if path=="/api/admin/login":
                result=admin_access.login(db,data.get("name",""),data.get("password"),ADMIN_KEY)
                if not result: return self.json({"error":"Неверное имя или пароль"},401)
                token,self.actor=result
                self.audit_db=db
                return self.json({"token":token,"account":self.actor})
            if path.startswith("/api/admin/") and not self.admin(db):
                return self.json({"error":"Войдите в панель"},401)
            if path == "/api/admin/uteens-analytics":
                if not isinstance(data, dict):
                    return self.json({"error":"Проверьте фильтры отчёта"},400)
                try:
                    result = uteens_report(db, data, now_msk().date())
                except ValueError as error:
                    return self.json({"error":str(error)},400)
                return self.json(result)
            if path in ("/api/admin/navigation","/api/admin/copy"):
                sections={"overview":"Обзор","analytics":"Аналитика","gifts":"Окошки","teens":"Окошки Uteens","reviews":"Проверка работ",
                          "audience":"Аудитория","mailings":"Рассылки","flow":"Сценарий","settings":"Настройки","access":"Доступ"}
                self.audit_detail=sections.get(str(data.get("section")),"") if path.endswith("navigation") else str(data.get("school",""))[:40]
                return self.json({"ok":True})
            if path=="/api/admin/logout":
                db.execute("DELETE FROM panel_sessions WHERE token=?",(admin_access.token_hash(self.session_token),))
                return self.json({"ok":True})
            if path=="/api/admin/accounts":
                if not self.actor["owner"]: return self.json({"error":"Доступно только владельцу"},403)
                try: self.audit_detail=admin_access.create_account(db,data.get("name"),data.get("password"))
                except ValueError as exc: return self.json({"error":str(exc)},400)
                return self.json({"ok":True},201)

            if path=="/api/admin/teen-day":
                day=db.execute("INSERT INTO teen_gifts(day) SELECT max(day)+1 FROM teen_gifts RETURNING day").fetchone()[0]
                self.audit_detail=f"Uteens · день {day}"
                return self.json({"day":day})
            if path=="/api/tasks/submit":
                user=self.user(db)
                if not user: return self.json({"error":"Открой календарь в Telegram"},401)
                if BOT_TOKEN and not onboarding.has_phone(db,user["id"]):
                    return self.json({"code":"phone_required","error":"Отправь /start в чате с ботом и поделись своим контактом."},403)
                day=data.get("day")
                if type(day) is not int or day not in calendar_access(db,user["id"],prefix)[1]:
                    return self.json({"error":"Окошко закрыто"},403)
                gift=db.execute(f"SELECT * FROM {prefix}gifts WHERE day=? AND active=1",(day,)).fetchone()
                if not gift: return self.json({"error":"Окошко скрыто"},404)
                uid=user["id"]
                choice = None
                if not prefix and day == gift_choices.DAY:
                    choice = data.get("choice")
                    chosen = gift_choices.selection(db, uid)
                    if chosen and choice != chosen["option_id"]:
                        return self.json({"code":"already_chosen","error":"Подарок уже сохранён в коллекции."},409)
                    if not isinstance(choice, str) or choice not in gift_choices.OPTIONS:
                        return self.json({"error":"Выбери один подарок. Если нет вариантов, обнови календарь."},400)
                if db.execute(f"SELECT 1 FROM {prefix}claims WHERE user_id=? AND day=?",(uid,day)).fetchone():
                    return self.json({"status":"approved"})
                if gift["task_mode"]=="direct":
                    db.execute(f"UPDATE {prefix}submissions SET status='approved' WHERE user_id=? AND day=? AND status='pending'",(uid,day))
                    grant_reward(db,uid,day,completed_task=False,prefix=prefix,choice=choice)
                    return self.json({"status":"approved"})
                prior=db.execute(f"SELECT status FROM {prefix}submissions WHERE user_id=? AND day=?",(uid,day)).fetchone()
                if prior and prior[0]=="pending": return self.json({"status":"pending"})
                answer=data.get("answer")
                if not isinstance(answer,str) or not 1<=len(answer.strip())<=2000:
                    return self.json({"error":"Добавь ответ длиной до 2000 символов"},400)
                status="approved"
                if gift["task_mode"]=="review":
                    if not valid_link(answer.strip()): return self.json({"error":"Введи HTTPS-ссылку на работу"},400)
                    status="pending"
                db.execute(f"INSERT OR REPLACE INTO {prefix}submissions(user_id,day,answer,status,submitted_at) VALUES(?,?,?,?,?)",(uid,day,answer.strip(),status,iso_now()))
                if status=="approved": grant_reward(db,uid,day,prefix=prefix)
                return self.json({"status":status})
            if path=="/api/admin/review":
                status=data.get("status")
                if status not in ("approved","retry"): return self.json({"error":"Некорректное решение"},400)
                uid,day=data.get("user_id"),data.get("day")
                if not prefix and day == gift_choices.DAY:
                    return self.json({"error":"В этом окошке участник сам выбирает подарок."},409)
                self.audit_detail=f"Работа участника {uid}, день {day}: {status}"
                changed=db.execute(f"UPDATE {prefix}submissions SET status=? WHERE user_id=? AND day=? AND status='pending' AND answer=?",
                                   (status,uid,day,data.get("answer"))).rowcount
                if not changed: return self.json({"error":"Заявка уже изменилась"},409)
                if status=="approved": grant_reward(db,uid,day,prefix=prefix)
                return self.json({"ok":True})
            if path=="/api/event":
                user=self.user(db)
                if not user:return self.json({"error":"Telegram auth required"},401)
                if BOT_TOKEN and not onboarding.has_phone(db,user["id"]):
                    return self.json({"code":"phone_required","error":"Отправь /start в чате с ботом и поделись своим контактом."},403)
                event=data.get("event",""); day=data.get("day")
                if event not in ("calendar_view","gift_open","gift_claim","cta_click","task_complete","share_click"):return self.json({"error":"Invalid event"},400)
                if event in ("gift_open","gift_claim","cta_click") and (type(day) is not int or day<1 or not db.execute(f"SELECT 1 FROM {prefix}gifts WHERE day=? AND active=1",(day,)).fetchone()):
                    return self.json({"error":"Gift unavailable"},400)
                if day is not None:
                    day=int(day)
                    if event in ("gift_open","cta_click") and day not in calendar_access(db,user["id"],prefix)[1]:
                        return self.json({"error":"Окошко закрыто","code":"window_closed"},403)
                if event=="gift_open":
                    track(db,user["id"],prefix+event,day); db.execute("UPDATE users SET consent=MAX(consent,?) WHERE id=?",(int(bool(data.get("consent"))),user["id"]))
                elif event in ("gift_claim","task_complete"):
                    return self.json({"error":"Сначала отправь результат задания"},403)
                else: track(db,user["id"],prefix+event,day,data.get("details"))
                return self.json({"ok":True})
            if path=="/api/admin/gifts":
                gift=data.get("gift",{}); day=int(gift.get("day",0))
                self.audit_detail=("Uteens · " if prefix else "")+f"День {day}"
                if day<1:return self.json({"error":"Некорректный номер дня"},400)
                mode=gift.get("task_mode","text")
                if not prefix and day == gift_choices.DAY:
                    if mode != "direct" or gift.get("action_url") or gift.get("document"):
                        return self.json({"error":"У каждого подарка своя ссылка. Обновите редактор окошка."},400)
                if mode not in ("direct","text","review") or ((not prefix or gift.get("active",True)) and ((mode!="direct" and not gift.get("body","").strip()) or not gift.get("reward","").strip() or (prefix and not gift.get("title","").strip()))):
                    return self.json({"error":"Укажите задание, режим проверки и подарок"},400)
                if gift.get("action_url") and not valid_link(gift["action_url"]):
                    return self.json({"error":"Ссылка подарка должна начинаться с https://"},400)
                if "gift_dm" in gift and gift["gift_dm"] not in ("on","off","scenario"):
                    return self.json({"error":"Выберите режим доставки подарка"},400)
                document=gift.get("document")
                if document is not None:
                    try:
                        _,attachments=mailing_content.validate("",[],[document])
                        name,content=attachments[0]
                    except ValueError as error:
                        return self.json({"error":str(error)},400)
                image=gift.get("image")
                if image is not None and image!="":
                    try:
                        if not isinstance(image,str) or len(image)>700000: raise ValueError()
                        image=base64.b64decode(image,validate=True)
                        if not image.startswith(b"\xff\xd8\xff") or not image.endswith(b"\xff\xd9"): raise ValueError()
                    except ValueError:
                        return self.json({"error":"Не удалось прочитать изображение"},400)
                if gift.get("icon_url") and gift["icon_url"] not in window_icons(db):
                    return self.json({"error":"Выберите иконку из библиотеки"},400)
                formatting={}
                if "formatting" in gift:
                    if not isinstance(gift["formatting"],dict):
                        return self.json({"error":"Проверьте форматирование окошка"},400)
                    for key in ("title","teaser","body","reward"):
                        entities=gift["formatting"].get(key)
                        if entities:
                            try:
                                clean,_=mailing_content.validate(gift.get(key,""),entities,[])
                                formatting[key]=json.loads(clean)
                            except ValueError as error:
                                return self.json({"error":str(error)},400)
                else:
                    previous=db.execute(f"SELECT * FROM {prefix}gifts WHERE day=?",(day,)).fetchone()
                    if previous:
                        formatting={k:v for k,v in json.loads(previous["formatting"]).items() if gift.get(k)==previous[k]}
                fields=(gift.get("title",""),gift.get("category",""),gift.get("teaser",""),gift.get("body",""),gift.get("reward",""),gift.get("action_label",""),gift.get("action_url",""),gift.get("icon","✳"),int(bool(gift.get("active",True))),day)
                db.execute(f"""INSERT INTO {prefix}gifts(title,category,teaser,body,reward,action_label,action_url,icon,active,day) VALUES(?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(day) DO UPDATE SET title=excluded.title,category=excluded.category,teaser=excluded.teaser,body=excluded.body,reward=excluded.reward,action_label=excluded.action_label,action_url=excluded.action_url,icon=excluded.icon,active=excluded.active""",fields)
                db.execute(f"UPDATE {prefix}gifts SET task_mode=?,formatting=? WHERE day=?",(mode,json.dumps(formatting),day))
                if "gift_dm" in gift:
                    db.execute(f"UPDATE {prefix}gifts SET gift_dm=? WHERE day=?",(gift["gift_dm"],day))
                if "document" in gift:
                    if document is None:
                        db.execute("DELETE FROM window_documents WHERE branch=? AND day=?",(prefix,day))
                    else:
                        digest=hashlib.sha256(name.encode()+b"\0"+content).hexdigest()
                        db.execute("INSERT OR IGNORE INTO gift_documents VALUES(?,?,?)",(digest,name,content))
                        db.execute("INSERT OR REPLACE INTO window_documents VALUES(?,?,?)",(prefix,day,digest))
                if "host" in gift:
                    db.execute(f"INSERT OR REPLACE INTO {prefix}funnel_hosts VALUES(?,?)",(day,str(gift["host"]).strip()[:100]))
                if "icon_url" in gift:
                    db.execute(f"UPDATE {prefix}gifts SET icon_url=? WHERE day=?",(gift["icon_url"] or "",day))
                if image is not None:
                    db.execute(f"INSERT OR IGNORE INTO archived_covers SELECT path,content FROM {prefix}gift_media WHERE day=?",(day,))
                    path=""
                    if image:
                        path=f"{prefix}gift-media/{day}-{hashlib.sha256(image).hexdigest()[:20]}.jpg"
                        db.execute(f"INSERT OR REPLACE INTO {prefix}gift_media(day,path,content) VALUES(?,?,?)",(day,path,image))
                    else:
                        db.execute(f"DELETE FROM {prefix}gift_media WHERE day=?",(day,))
                    db.execute(f"UPDATE {prefix}gifts SET image_url=? WHERE day=?",(path,day))
                return self.json({"ok":True})
            if path=="/api/admin/funnel":
                try: onboarding.save(db,data)
                except ValueError as exc: return self.json({"error":str(exc)},400)
                return self.json({"ok":True})
            if path=="/api/admin/flow":
                steps=data.get("steps")
                if not valid_flow(steps): return self.json({"error":"Нужно от 1 до 12 шагов с текстом и кнопкой. Название кнопки не может начинаться с /."},400)
                db.execute("INSERT OR REPLACE INTO bot_flow VALUES(1,?)",(json.dumps(steps,ensure_ascii=False),))
                return self.json({"ok":True})
            if path=="/api/admin/settings":
                self.audit_detail=", ".join(k for k in data if k in ("campaign_start","campaign_days","brand","welcome_title","welcome_text"))
                for k,v in data.items():
                    if k in ("campaign_start","campaign_days","brand","welcome_title","welcome_text"):
                        if k=="campaign_start":v=date.fromisoformat(str(v)).isoformat()
                        if k=="campaign_days" and not (1<=int(v)<=31):return self.json({"error":"Длительность должна быть от 1 до 31 дня"},400)
                        db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v)))
                        if k=="campaign_start":sync_calendar_starts(db)
                return self.json({"ok":True})
            if path in ("/api/admin/schedule-edit","/api/admin/schedule-cancel"):
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT * FROM campaigns WHERE id=? AND status='scheduled'",(data.get("id"),)).fetchone()
                if not row:return self.json({"error":"Рассылка уже запущена или отменена"},409)
                if path.endswith("cancel"):
                    db.execute("UPDATE campaigns SET status='cancelled' WHERE id=?",(row["id"],))
                else:
                    try:
                        due=schedule_time(data.get("schedule"))
                        body=data.get("message","")
                        names=json.loads(row["filenames"])
                        if not isinstance(body,str) or len(body)>mailing_content.body_limit(len(names)):raise ValueError("Сократите текст")
                        if body.strip() or not names: styles,_=mailing_content.validate(body,data.get("entities",[]),[])
                        else:styles="[]"
                    except ValueError as exc:return self.json({"error":str(exc)},400)
                    db.execute("UPDATE campaigns SET body=?,entities=?,scheduled_at=? WHERE id=?",(body,styles,due,row["id"]))
                self.audit_detail=f"Кампания №{row['id']}"
                return self.json({"ok":True})
            if path in ("/api/admin/broadcast","/api/admin/broadcast-preview"):
                title=str(data.get("title", "")).strip(); message=data.get("message", ""); audience=data.get("audience","all")
                sources=data.get("sources")
                filters={key:data.get(key,"") for key in ("track","direction")}
                try: selection,params=mailing_selection(audience,sources,**filters)
                except ValueError as error: return self.json({"error":str(error)},400)
                people_sql=campaign_people(selection)
                if path.endswith("-preview"):
                    count=db.execute("SELECT count(*)"+selection,params).fetchone()[0]
                    samples=[]
                    if type(data.get("file_count",0))!=int or not 0<=data.get("file_count",0)<=10:return self.json({"error":"Некорректное число файлов"},400)
                    if message and count:
                        try:
                            clean,_=mailing_content.validate(message,data.get("entities",[]),[])
                            for person in db.execute(people_sql+" LIMIT 3",params):
                                body,styles=mailing_content.personalize(message,json.loads(clean),person,mailing_content.body_limit(data.get("file_count",int(bool(data.get("has_files"))))))
                                samples.append(dict(body=body,entities=styles))
                        except ValueError as exc:return self.json({"error":str(exc)},400)
                    return self.json({"recipients":count,"samples":samples})
                try:
                    entities,files=mailing_content.validate(message,data.get("entities",[]),data.get("files",[]))
                    due=schedule_time(data["schedule"]) if data.get("schedule") else None
                    styles=json.loads(entities)
                    recipients=[(p["telegram_id"],*mailing_content.personalize(message,styles,p,mailing_content.body_limit(len(files))))
                                for p in db.execute(people_sql,params)]
                except ValueError as exc: return self.json({"error":str(exc)},400)
                if not recipients and not due:return self.json({"error":"В выбранной аудитории нет получателей"},400)
                saved_sources=json.dumps(sources,ensure_ascii=False) if sources is not None else None
                if BOT_TOKEN and APP_ENV=="production" and not (os.environ.get("TELEGRAM_SEND_RELAY") and os.environ.get("TELEGRAM_RELAY_SECRET")):
                    return self.json({"error":"Канал отправки ещё не подключён"},503)
                cur=db.execute("INSERT INTO campaigns(title,body,entities,filenames,audience,sources,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                               (title or "Без названия",message,entities,json.dumps([name for name,_ in files]),audience,saved_sources,
                                "sending" if BOT_TOKEN else "preview",iso_now()))
                campaign_id=cur.lastrowid
                db.execute("UPDATE campaigns SET filters=?,scheduled_at=?,link_key=? WHERE id=?",(json.dumps(filters,ensure_ascii=False),due,secrets.token_urlsafe(12),campaign_id))
                db.executemany("INSERT INTO mailing_files(campaign_id,pos,name,content) VALUES(?,?,?,?)",
                               ((campaign_id,i,name,content) for i,(name,content) in enumerate(files)))
                if not BOT_TOKEN: return self.json({"ok":True,"mode":"preview","message":"Рассылка сохранена как черновик"})
                if due:
                    db.execute("UPDATE campaigns SET status='scheduled' WHERE id=?",(campaign_id,))
                    return self.json({"ok":True,"mode":"scheduled","campaign_id":campaign_id})
                db.executemany("INSERT INTO mailing_jobs(campaign_id,chat_id,personal_body,personal_entities) VALUES(?,?,?,?)",((campaign_id,*recipient) for recipient in recipients))
                if not recipients:
                    db.execute("UPDATE campaigns SET status='sent' WHERE id=?",(campaign_id,))
                self.audit_detail=f"Кампания №{campaign_id}, получателей: {len(recipients)}"
                return self.json({"ok":True,"mode":"queued","recipients":len(recipients),"campaign_id":campaign_id})

        self.json({"error":"Not found"},404)
    def do_PUT(self): self.do_POST()
    def static(self,path):
        name="index.html" if path=="/" else "admin.html" if path=="/admin" else path.lstrip("/")
        static_root=(ROOT/"static").resolve(); target=(static_root/name).resolve()
        try: target.relative_to(static_root)
        except ValueError: return self.json({"error":"Not found"},404)
        if not target.is_file():return self.json({"error":"Not found"},404)
        ctype="text/html; charset=utf-8" if target.suffix==".html" else "text/css; charset=utf-8" if target.suffix==".css" else "application/javascript; charset=utf-8" if target.suffix==".js" else "image/webp" if target.suffix==".webp" else "application/octet-stream"
        raw=target.read_bytes()
        if target.suffix==".html":
            if name=="index.html" and "window-preview=1" in self.path:
                raw=raw.replace(b'<script src="https://telegram.org/js/telegram-web-app.js"></script>',b'')
            base=(BASE_PATH or "")+"/"
            raw=raw.replace(b"<head>",f'<head><base href="{base}">'.encode("utf-8"),1)
        self.send_response(200);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)

if __name__=="__main__":
    init_db(); print(f"Advent mini app on http://localhost:{PORT} | admin key: {ADMIN_KEY if ADMIN_KEY=='local-advent-admin' else '[configured]'}")
    if BOT_TOKEN:
        threading.Thread(target=sync_calendar_menus,daemon=True).start()
        threading.Thread(target=process_funnel_notices,daemon=True).start()
    threading.Thread(target=process_mailings,daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1",PORT),Handler).serve_forever()
