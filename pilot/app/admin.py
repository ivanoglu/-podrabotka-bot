import json
import re
from .catalog import current
from .ui import page
from .subscriptions import grant,refund
from .discovery import overview


def dashboard(db,now):
    total,dau,mau,new,tests=db.execute("""select count(*),sum(seen>?),sum(seen>?),
              sum(created>?),sum(premium>?) from users""",(now-86400,now-30*86400,now-86400,now)).fetchone()
    complaints=db.execute('select count(*) from complaints').fetchone()[0]
    sources=db.execute("select id,level,status,error from sources where level>=3 or error!='' or status='blocked'").fetchall()
    return (f'Пользователи {total} · DAU {dau or 0} · MAU {mau or 0} · новые за сутки {new or 0}\n'
            f'Premium тест {tests or 0} · покупки отключены\nАктивных записей {sum(1 for _ in current(db,now))}'
            f' · жалоб {complaints}\n'+'\n'.join(f"{r[0]} L{r[1]} {r[2]} {r[3]}" for r in sources))


def admin(db,uid,owner,cmd,now):
    if uid!=owner:
        return page('Только владелец.')
    if cmd=='/admin':
        return page(dashboard(db,now),[('Остановить уведомления','adm:pause'),
                    ('Блокировать FL.ru','adm:block www.fl.ru'),('Блокировать Хабр','adm:block career.habr.com'),
                    ('Жалобы','adm:reports'),('Разведка','adm:scan'),('Сводки','adm:daily')])
    if cmd=='adm:scan':
        return page(overview(db,now))
    if cmd=='adm:daily':
        row=db.execute('select summary from reports order by day desc limit 1').fetchone()
        return page('Локальные ежедневные снимки. Рассылка отключена.\n'+(row[0] if row else 'Снимков пока нет.'),
                    [('Включить','adm:dailyon'),('Отключить','adm:dailyoff')])
    if cmd=='adm:reports':
        rows=db.execute('select job,count(*) from complaints group by job order by 2 desc limit 20')
        return page('\n'.join(f'№{i} · {n}' for i,n in rows) or 'Жалоб нет.')
    if cmd.startswith(('adm:','/control ')):
        item=cmd.split(':',1)[1] if cmd.startswith('adm:') else cmd[9:]
        if not re.fullmatch(r'[A-Za-z0-9._ -]{1,100}',item):
            return page('Ошибка параметров')
        db.execute("update users set state=? where uid=?",('confirm:'+item,uid))
        import hashlib
        return page('Подтвердите действие '+item,[('Подтвердить','yes:'+hashlib.sha256(item.encode()).hexdigest()[:16])])
    state=db.execute('select state from users where uid=?',(uid,)).fetchone()[0]
    import hashlib
    item=state.removeprefix('confirm:')
    if not state.startswith('confirm:') or cmd!='yes:'+hashlib.sha256(item.encode()).hexdigest()[:16]:
        return page('Кнопка устарела.')
    db.execute("update users set state='' where uid=?",(uid,))
    op,*args=item.split()
    ok=False
    target=''
    if op in ('dailyon','dailyoff'):
        db.execute('insert into preferences(uid,owner_report) values(?,?) on conflict(uid) do update set owner_report=excluded.owner_report',
                   (uid,int(op=='dailyon')))
        ok=True
    elif op in ('block','allow') and len(args)==1:
        target=args[0]
        ok=db.execute("""update sources set status=case when ?='block' then 'blocked'
                         else case when json_extract(details,'$.уровень')='1' then 'reference' else 'quarantine' end end
                         where id=?""",(op,target)).rowcount
    elif op in ('pause','resume'):
        db.execute("insert or replace into system_health values('pause',?)",('1' if op=='pause' else '0',))
        ok=True
    elif op=='code' and len(args)==2 and args[1].isdigit() and 1<=int(args[1])<=365:
        ok=db.execute('insert or ignore into codes(code,days) values(?,?)',args).rowcount
    elif op=='gift' and len(args)==3 and args[0].isdigit() and len(args[0])<=18 and args[1].isdigit():
        ok=grant(db,int(args[0]),'gift:'+args[2],int(args[1]),now,'gift')
    elif op=='undo' and len(args)==1:
        ok=refund(db,'gift:'+args[0],now)
    elif op=='weights' and len(args)==8 and all(x.isdigit() for x in args) and sum(map(int,args))==100:
        db.execute("insert or replace into system_health values('weights',?)",(json.dumps(list(map(int,args))),))
        ok=True
    if ok:
        db.execute('insert into admin_audit values(?,?,?)',(now,op,target))
    return page('Готово.' if ok else 'Действие недоступно или уже выполнено.')
