"""People who actually loaded the Uteens calendar, grouped by first-touch source."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

SCHOOLS = frozenset(("bhsad", "mfs", "music", "march", "msca", "scream", "soe", "college"))
PAGE_SIZE = 30
MOSCOW = ZoneInfo("Europe/Moscow")


def report(db, params, today):
    period = params.get("period", "all")
    source = params.get("source")
    route = params.get("route", "all")
    track = params.get("track", "all")
    page = params.get("page", 1)
    search = params.get("search", "")
    if (period not in ("all", "1", "7", "30") or route not in ("all", "prior", "switch")
            or track not in ("all", "teen", "higher", "adult", "none")
            or type(page) is not int or page < 1 or not isinstance(search, str) or len(search) > 100
            or (source is not None and not isinstance(source, str))):
        raise ValueError("Проверьте фильтры отчёта")
    search = search.strip().lstrip("@").casefold()
    end = datetime.combine(today + timedelta(days=1), time.min, MOSCOW).astimezone(timezone.utc)
    start = (end - timedelta(days=int(period))).isoformat() if period != "all" else ""
    bounds = (start, end.isoformat())
    # A refresh, return to the foreground and claim all cause GET /me. Never
    # treat request counts as visitor counts. Event IDs break same-second ties.
    rows = db.execute("""
        WITH visits AS (
            SELECT user_id, min(created_at) AS first_view, max(created_at) AS last_view,
                   max(id) AS last_event, count(DISTINCT date(created_at,'+3 hours')) AS days
              FROM events WHERE event='teen_calendar_view' AND created_at>=? AND created_at<?
             GROUP BY user_id
        )
        SELECT u.id, u.first_name, u.username, u.telegram_id, u.source,
               p.track, p.direction, v.first_view, v.last_view, v.days,
               EXISTS(SELECT 1 FROM events e WHERE e.user_id=u.id AND e.event='calendar_view'
                      AND e.id<v.last_event) AS prior,
               EXISTS(SELECT 1 FROM events e WHERE e.user_id=u.id AND e.event='teen_switch_from_main'
                      AND e.created_at>=? AND e.created_at<?) AS switched
          FROM visits v JOIN users u ON u.id=v.user_id LEFT JOIN funnel_people p ON p.uid=u.id
         ORDER BY v.last_view DESC,u.id DESC
    """, bounds + bounds)
    selected = {}
    sources = set()
    for row in rows:
        sources.add(row["source"])
        if source == ":schools":
            if row["source"] not in SCHOOLS:
                continue
        elif source is not None and row["source"] != source:
            continue
        if track != "all" and (row["track"] or "none") != track:
            continue
        if (route == "prior" and not row["prior"]) or (route == "switch" and not row["switched"]):
            continue
        selected[row["id"]] = dict(row, opened=[], claimed=[])

    windows = {r["day"]: dict(day=r["day"], title=r["title"], opened=0, claimed=0)
               for r in db.execute("SELECT day,title FROM teen_gifts ORDER BY day")}
    for kind, sql in (
        ("opened", """SELECT DISTINCT user_id,day FROM events
                     WHERE event='teen_gift_open' AND created_at>=? AND created_at<?"""),
        ("claimed", "SELECT user_id,day FROM teen_claims WHERE claimed_at>=? AND claimed_at<?"),
    ):
        for uid, day in db.execute(sql, bounds):
            if uid in selected and day in windows:
                selected[uid][kind].append(day)
                windows[day][kind] += 1

    def counts():
        return dict(visitors=0, other_schools=0, prior=0, switched=0, opened=0, claimed=0, returned=0)

    totals = counts()
    by_source = {}
    matches = []
    for person in selected.values():
        src = person["source"]
        if src not in by_source:
            by_source[src] = dict(source=src, **counts())
        for group in (totals, by_source[src]):
            group["visitors"] += 1
            group["other_schools"] += src in SCHOOLS
            group["returned"] += person["days"] > 1
            for key in ("prior", "switched", "opened", "claimed"):
                group[key] += bool(person[key])
        if not search or any(search in (person[key] or "").casefold()
                             for key in ("first_name", "username", "telegram_id")):
            del person["id"]
            matches.append(person)
    pages = max(1, (len(matches) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    return dict(totals=totals, options=sorted(sources),
                sources=sorted(by_source.values(), key=lambda row: (-row["visitors"], row["source"])),
                windows=[w for w in windows.values() if w["opened"] or w["claimed"]],
                people=matches[(page-1)*PAGE_SIZE:page*PAGE_SIZE],
                matches=len(matches), page=page, pages=pages)
