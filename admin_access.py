"""Named panel accounts, expiring sessions and action history."""
import hashlib
import hmac
import secrets
import time

OWNER = {"name":"Администратор", "owner":True}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS panel_accounts(
            login TEXT PRIMARY KEY, name TEXT NOT NULL, salt BLOB NOT NULL, digest BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS panel_sessions(
            token TEXT PRIMARY KEY, login TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS panel_audit(
            id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL,
            method TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, status INTEGER NOT NULL);
    """)


def password_digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)


def create_account(db, name, password):
    if not isinstance(name,str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("Укажите имя длиной до 64 символов")
    if not isinstance(password,str) or not 10 <= len(password) <= 256:
        raise ValueError("Пароль должен содержать от 10 до 256 символов")
    name = name.strip()
    login = name.casefold()
    if login in ("admin",OWNER["name"].casefold()) or any(not c.isprintable() for c in name):
        raise ValueError("Выберите другое имя")
    if db.execute("SELECT 1 FROM panel_accounts WHERE login=?", (login,)).fetchone():
        raise ValueError("Аккаунт с таким именем уже есть")
    salt = secrets.token_bytes(16)
    db.execute("INSERT INTO panel_accounts VALUES(?,?,?,?)",(login,name,salt,password_digest(password,salt)))
    return name


def login(db, name, password, owner_password):
    if not isinstance(name,str) or not isinstance(password,str) or len(password)>256:
        return None
    key = name.strip().casefold()
    if key in ("","admin",OWNER["name"].casefold()):
        if not hmac.compare_digest(password.encode(),owner_password.encode()):
            return None
        key, actor = "", OWNER
    else:
        account = db.execute("SELECT * FROM panel_accounts WHERE login=?", (key,)).fetchone()
        if not account or not hmac.compare_digest(password_digest(password,account["salt"]),account["digest"]):
            return None
        actor = {"name":account["name"],"owner":False}
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM panel_sessions WHERE expires<=?",(now,))
    db.execute("INSERT INTO panel_sessions VALUES(?,?,?)",(token_hash(token),key,now+43200))
    return token, actor


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def identify(db, token):
    row = db.execute("""SELECT s.login,a.name FROM panel_sessions s LEFT JOIN panel_accounts a
                        ON a.login=s.login WHERE s.token=? AND s.expires>?""",
                     (token_hash(token),int(time.time()))).fetchone()
    if row and row["login"] == "": return OWNER
    if row and row["name"]: return {"name":row["name"],"owner":False}
    return None
