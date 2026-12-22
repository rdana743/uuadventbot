"""The design school's two alternatives for window 7 of the main calendar."""
DAY = 7
OPTIONS = {
    "lecture": {
        "kind": "Видеолекция",
        "title": "От хорошего дизайнера к востребованному профессионалу",
        "caption": "Мила Ивенсен, Британка",
        "description": "Как работать с заказчиками, управлять проектами и продвигать себя, сохраняя творческую свободу. Мила Ивенсен руководит направлением пространственного и промышленного дизайна в Британке и курирует программу «Дизайн интерьера. Повышение квалификации».",
        "action_label": "Смотреть лекцию",
        "action_url": "https://youtu.be/J1l4Fk-x7x8",
    },
    "guide": {
        "kind": "Гайд · PDF",
        "title": "Нейросети для дизайна интерьера: подборка сервисов",
        "caption": "Инструменты, примеры и тарифы",
        "description": "Эксперты Британки собрали сервисы для редизайна комнаты по фото, визуализации скетчей, подбора материалов и мебели, поиска референсов и разбора брифа. Внутри — описание функций, инструкции, примеры работ и тарифы.",
        "action_label": "Открыть гайд",
        "action_url": "https://disk.360.yandex.ru/d/r-EmIiw_0lT2zQ",
    },
}


def install(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gift_selections'").fetchone():
        # Existing claims and queued Telegram messages store a snapshot of the URL.
        old = "https://disk.yandex.ru/i/TibAubs8H-kTQw"
        new = OPTIONS["lecture"]["action_url"]
        db.execute("""UPDATE gift_selections SET action_url=?
                      WHERE day=? AND option_id='lecture' AND action_url=?""", (new, DAY, old))
        db.execute("""UPDATE funnel_notices SET body=replace(body,?,?)
                      WHERE kind=? AND status='queued' AND instr(body,?)>0""",
                   (old, new, f"gift:{DAY}", old))
        return
    db.execute("""CREATE TABLE gift_selections (
        user_id INTEGER NOT NULL, day INTEGER NOT NULL, option_id TEXT NOT NULL,
        reward TEXT NOT NULL, action_label TEXT NOT NULL, action_url TEXT NOT NULL,
        PRIMARY KEY(user_id, day),
        FOREIGN KEY(user_id, day) REFERENCES claims(user_id, day) ON DELETE CASCADE)""")
    # Preserve access to anything already issued before this window changed.
    db.execute("""INSERT INTO gift_selections
        SELECT c.user_id, c.day, 'legacy', g.reward, g.action_label, g.action_url
        FROM claims c JOIN gifts g ON g.day=c.day WHERE c.day=?""", (DAY,))
    db.execute("""UPDATE gifts SET title=?, category='', teaser=?, body='', task_mode='direct',
        reward='Подарок на выбор', action_label='', action_url='', formatting='{}',
        icon_url='art/schools/bhsad.webp', image_url='art/winter/chair.webp', active=1
        WHERE day=?""", ("Пространственный и промышленный дизайн",
                         "Выбери один подарок от Британки. Заданий нет.", DAY))
    db.execute("INSERT OR REPLACE INTO funnel_hosts(day,name) VALUES(?,?)", (DAY, "Британка"))


def selection(db, uid):
    return db.execute("SELECT * FROM gift_selections WHERE user_id=? AND day=?", (uid, DAY)).fetchone()


def save(db, uid, key):
    item = OPTIONS[key]
    db.execute("INSERT INTO gift_selections VALUES(?,?,?,?,?,?)",
               (uid, DAY, key, item["title"], item["action_label"], item["action_url"]))


def present(db, uid, item):
    if not item["unlocked"]:
        return
    if not item["claimed"]:
        item["choices"] = [
            dict(id=key, **{field: opt[field] for field in ("kind", "title", "caption", "description")})
            for key, opt in OPTIONS.items()
        ]
        return
    chosen = selection(db, uid)
    if chosen:
        item.update({field: chosen[field] for field in ("reward", "action_label", "action_url")})
        item["formatting"].pop("reward", None)
        item["teaser"] = ""
        if chosen["option_id"] in OPTIONS:
            item["selected"] = chosen["option_id"]
            item["category"] = OPTIONS[chosen["option_id"]]["kind"]
            item["document_status"] = None
