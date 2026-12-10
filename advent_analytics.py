"""Aggregate calendar engagement for a first-touch acquisition cohort."""
from datetime import date, timedelta


def report(db, source, period, today):
    first_day = today - timedelta(days=int(period) - 1) if period != 'all' else None
    conditions = ["date(first_seen, '+3 hours') <= ?"]
    args = [today.isoformat()]
    if first_day:
        conditions.append("date(first_seen, '+3 hours') >= ?")
        args.append(first_day.isoformat())
    if source is not None:
        conditions.append("source = ?")
        args.append(source)
    cohort = """WITH cohort AS (
        SELECT id, source, date(first_seen, '+3 hours') AS joined FROM users WHERE
    """ + " AND ".join(conditions) + ") "

    def rows(sql):
        return [dict(row) for row in db.execute(cohort + sql, args)]

    sources = rows("SELECT source, count(*) AS users FROM cohort GROUP BY source ORDER BY users DESC, source")
    joined = {r['joined']: r['n'] for r in rows("SELECT joined, count(*) AS n FROM cohort GROUP BY joined")}
    visits = """, visits AS (
        SELECT DISTINCT c.id, c.joined, date(e.created_at, '+3 hours') AS visited
        FROM cohort c JOIN events e ON e.user_id=c.id WHERE e.event='calendar_view'
    ) """
    active = {r['visited']: r['n'] for r in rows(visits + "SELECT visited,count(*) AS n FROM visits GROUP BY visited")}
    offsets = rows(visits + """SELECT joined, CAST(julianday(visited)-julianday(joined) AS INTEGER) AS offset,
                              count(*) AS n FROM visits GROUP BY joined,offset HAVING offset BETWEEN 1 AND 14""")
    retention = []
    for offset in range(1, 15):
        cutoff = (today - timedelta(days=offset + 1)).isoformat()
        eligible = sum(n for day, n in joined.items() if day <= cutoff)
        returned = sum(r['n'] for r in offsets if r['offset'] == offset and r['joined'] <= cutoff)
        retention.append(dict(day=offset, eligible=eligible, returned=returned))
    daily = []
    day = first_day or date.fromisoformat(min(joined, default=today.isoformat()))
    while day <= today:
        stamp = day.isoformat()
        daily.append(dict(day=stamp, joined=joined.get(stamp, 0), active=active.get(stamp, 0)))
        day += timedelta(days=1)
    steps = rows("""SELECT e.event, count(DISTINCT e.user_id) AS n FROM events e JOIN cohort c ON c.id=e.user_id
                    WHERE e.event IN ('calendar_view','gift_open') GROUP BY e.event""")
    counts = {r['event']: r['n'] for r in steps}
    claimed = rows("SELECT count(DISTINCT user_id) AS n FROM claims JOIN cohort c ON c.id=user_id")[0]['n']
    # funnel_people is created only on a bot start, including for a pre-existing app user.
    funnel = rows(""", views_after_track AS (
        SELECT e.user_id, min(e.created_at) AS opened_at FROM events e
        JOIN cohort c ON c.id=e.user_id JOIN funnel_people p ON p.uid=c.id
        WHERE e.event='calendar_view' AND CAST(strftime('%s',e.created_at) AS INTEGER)>=p.first_track_at
        GROUP BY e.user_id
    ), first_gifts AS (
        SELECT user_id,min(claimed_at) AS claimed_at FROM claims
        JOIN cohort c ON c.id=user_id GROUP BY user_id
    ) SELECT count(*) AS started, count(p.agreed) AS agreed,
        count(CASE WHEN p.agreed IS NOT NULL AND p.phone IS NOT NULL THEN 1 END) AS contact,
        count(CASE WHEN p.agreed IS NOT NULL AND p.phone IS NOT NULL AND p.first_track_at IS NOT NULL THEN 1 END) AS track,
        count(CASE WHEN p.agreed IS NOT NULL AND p.phone IS NOT NULL AND v.opened_at IS NOT NULL THEN 1 END) AS opened,
        count(CASE WHEN p.agreed IS NOT NULL AND p.phone IS NOT NULL AND f.claimed_at>=v.opened_at THEN 1 END) AS gift
        FROM cohort c JOIN funnel_people p ON p.uid=c.id
        LEFT JOIN views_after_track v ON v.user_id=c.id LEFT JOIN first_gifts f ON f.user_id=c.id""")[0]
    gifts = rows(""", opened AS (
        SELECT day,count(DISTINCT user_id) AS n FROM events JOIN cohort c ON c.id=user_id
        WHERE event='gift_open' GROUP BY day
    ), earned AS (
        SELECT day,count(*) AS n FROM claims JOIN cohort c ON c.id=user_id GROUP BY day
    ) SELECT g.day,g.title,coalesce(o.n,0) AS opens,coalesce(e.n,0) AS claims FROM gifts g
      LEFT JOIN opened o ON o.day=g.day LEFT JOIN earned e ON e.day=g.day ORDER BY g.day""")
    campaigns=rows(""", delivery AS (
        SELECT j.campaign_id,count(*) AS recipients,sum(j.status='sent') AS sent,sum(j.status='failed') AS failed,
               count(j.clicked_at) AS clicks,sum(j.converted) AS gifts
        FROM mailing_jobs j JOIN users u ON u.telegram_id=j.chat_id JOIN cohort c ON c.id=u.id GROUP BY j.campaign_id
    ) SELECT k.id,k.title,k.status,k.link_key IS NOT NULL AS tracked,k.scheduled_at,
        coalesce(d.recipients,0) AS recipients,coalesce(d.sent,0) AS sent,coalesce(d.failed,0) AS failed,
        coalesce(d.clicks,0) AS clicks,coalesce(d.gifts,0) AS gifts
        FROM campaigns k LEFT JOIN delivery d ON d.campaign_id=k.id ORDER BY k.id DESC""")
    if source is None and period=='all':
        historical={r["id"]:r for r in db.execute("SELECT id,sent,failed FROM campaigns WHERE link_key IS NULL")}
        for item in campaigns:
            if item["id"] in historical:
                for key in ("sent","failed"):
                    item[key]=max(item[key],historical[item["id"]][key])
    return dict(campaigns=campaigns, first_gift_funnel=funnel, users=sum(joined.values()), calendars=counts.get('calendar_view', 0),
                opens=counts.get('gift_open', 0), claimed=claimed, daily=daily, retention=retention,
                sources=sources, gifts=gifts, options=[r[0] for r in db.execute("SELECT DISTINCT source FROM users ORDER BY source")])
