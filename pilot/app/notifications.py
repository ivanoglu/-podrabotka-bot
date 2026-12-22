import json
from .catalog import current
from .ranking import compatible


def enqueue(db,now):
    rows=list(current(db,now))
    with db:
        for uid,raw,p in db.execute('select uid,query,profile from saved_searches join users using(uid) where premium>?',(now,)):
            if json.loads(p).get('schedule','Выкл')=='Выкл':
                continue
            for j in rows:
                if j.get('confirmed') and compatible(j,json.loads(raw),now):
                    db.execute('insert or ignore into notification_queue(uid,job,version,ts) values(?,?,?,?)',
                               (uid,j['id'],j['version'],now))


def allowed(schedule,now):
    hour=(now//3600+3)%24
    return 8<=hour<22 and (schedule=='Сразу' or hour=={'Утро':9,'День':14,'Вечер':19}.get(schedule,-1))


def deliver(db,now,recheck,send):
    # Only for isolated tests. No production transport is connected.
    if db.execute("select 1 from system_health where key='pause' and value='1'").fetchone():
        return
    jobs={j['id']:j for j in current(db,now)}
    pending=db.execute("""select q.rowid,q.*,u.profile from notification_queue q join users u using(uid)
                          where q.status='pending' and u.premium>?""",(now,)).fetchall()
    for r in pending:
        p=json.loads(r['profile'])
        if not allowed(p.get('schedule'),now):
            continue
        uid=r['uid']
        if db.execute("select count(*) from notification_queue where uid=? and status='sent' and ts>?",(uid,now-86400)).fetchone()[0]>=3:
            continue
        j=jobs.get(r['job'])
        if not j or j['version']!=r['version'] or not j.get('confirmed'):
            state='obsolete'
        else:
            try:
                if not recheck(j):
                    continue
                send(uid,j)
                state='sent'
            except PermissionError:
                p['schedule']='Выкл'
                with db:
                    db.execute('update users set profile=? where uid=?',(json.dumps(p),uid))
                    db.execute("update notification_queue set status='blocked' where uid=?",(uid,))
                return
            except OSError:
                continue
        with db:
            db.execute('update notification_queue set status=?,ts=? where rowid=?',(state,now,r['rowid']))
