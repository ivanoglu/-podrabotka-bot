"""Offline candidate review. Nothing in candidate text is ever requested."""
import re
from .catalog import BAD

DOMAIN=re.compile(r'(?<![\w@.-])(?:https://)?((?:[a-z0-9][a-z0-9-]{0,55}\.)+(?:ru|com|net|org|io|рф))(?![\w.-])',re.I)
SIGNALS={'условия':'комисси|регистраци|изменение выплат|минимум вывода',
         'кампания':'кампани|креатор|ugc|вертикальн|баннер',
         'бонус':'промокод|преми[яи]|доплат|повышен.*ставк|бонус',
         'риск закрытия':'закрытие|приостановка|прекращение выплат'}


def suggest(db,domain,origin,now):
    match=DOMAIN.fullmatch(domain.strip().lower())
    if not match or BAD.search(domain) or len(domain)>120:
        return False
    host=match[1]
    if db.execute('select 1 from sources where id=?',(host,)).fetchone():
        return False
    return bool(db.execute("""insert or ignore into source_candidates(domain,origin,found,risk,next_check)
             values(?,?,?,'недостаточно данных',?)""",(host,origin,now,now)).rowcount)


def inspect(db,now):
    latest=db.execute("select value from system_health where key='discovery'").fetchone()
    if latest and int(latest[0])+21600>now:
        return
    with db:
        for j in db.execute("""select o.id,o.source,o.title,o.version,o.amount,v.amount prev
                         from opportunities o left join opportunity_versions v on v.job=o.id and v.version=o.version-1
                         join sources s on s.id=o.source where s.status!='blocked' and o.checked>=?""",(now-21600,)):
            for match in DOMAIN.finditer(j['title']):
                suggest(db,match[1],j['source'],now)
            signals=[k for k,p in SIGNALS.items() if re.search(p,j['title'],re.I)]
            if j['prev'] and j['amount'] and j['prev']!=j['amount']:
                signals.append('рост бюджета' if j['amount']>j['prev'] else 'снижение бюджета')
            for kind in signals:
                db.execute('insert or ignore into signals values(?,?,?,?,?)',(kind,j['source'],j['id'],j['version'],now))
        for domain, in db.execute('select domain from source_candidates where next_check<=?',(now,)).fetchall():
            row=db.execute('select status from sources where id=?',(domain,)).fetchone()
            status='заблокирован' if row and row[0]=='blocked' else 'недостаточно данных'
            db.execute('update source_candidates set risk=?,next_check=?,attempts=attempts+1 where domain=?',
                       (status,now+86400,domain))
            db.execute('insert into risk_assessments values(?,?,?,?)',(domain,now,status,'Сверка с локальным реестром'))
        db.execute("insert or replace into system_health values('discovery',?)",(now,))


def overview(db,now):
    signals=db.execute('select kind,count(*) from signals where ts>=? group by kind',(now-86400,)).fetchall()
    count=db.execute('select count(*) from source_candidates').fetchone()[0]
    return f'Карантин · {count}. Сигналы за сутки требуют проверки.\n'+'\n'.join(f'{k} · {n}' for k,n in signals)
