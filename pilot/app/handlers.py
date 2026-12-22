import json
import re
import time
from .admin import admin
from .analytics import stats,intervals
from .catalog import current,references,CATS
from .ranking import score,rates,duration,select,WEIGHTS
from .search import parse
from .subscriptions import grant,redeem,reward,quota,invite
from .routes import route
from .ui import page,profile,menu
from .video import calculator,promotion,change
from .discovery import suggest

NA='нет данных'
STATES=['Выполнено','На проверке','Одобрено','Доступно к выводу','Получено','Отказ']


def rub(n):
    if n is None:
        return NA
    return f'{n//100},{n%100:02d} ₽' if n%100 else f'{n//100} ₽'


def local(ts):
    return time.strftime('%d.%m %H:%M МСК',time.gmtime(ts+10800))


def card(j,q,now,weights,back,delta=None):
    n,e=rates(j)
    key=f"{j['id']}:{j['version']}"
    title=j['title']
    warning='Публикация из RSS. Условия и доступность сверяйте у автора. Не переводите деньги.' if not j.get('confirmed') else 'Проверка не гарантирует выплату.'
    text=(f"{title}\n{j['source']} · {j['category']} · {j['kind']}\n{warning}\n"
          f"{j.get('pay_type','Разовая оплата')} · {rub(j['amount'])}\n"
          f"Минуты с подготовкой · {duration(j) or NA}. Номинально за час · {rub(n)}, ожидаемо · {rub(e)}\n"
          f"Устройства · {', '.join(j.get('devices',[])) or NA}. Расходы · {rub(j.get('expense'))}\n"
          f"Минимум · {rub(j.get('minimum'))}. Комиссия · {rub(j.get('fee'))}. Вывод · {j.get('withdrawal',NA)}\n"
          "Регистрация, НПД, навыки, сложность, проверка и места · нет данных\n"
          f"Рейтинг {score(j,q,now,weights)}/100 · свежесть и известные параметры. Неизвестные дают 0.\n"
          f"Лента проверена {local(j['checked'])}. Откройте условия, уточните оплату и срок до отклика.")
    if delta is not None:
        text+=f'\nИзменение бюджета {delta:+d}% по двум версиям.'
    return page(text,[('Перейти',j['url'])]+[(name,f'{op}:{key}') for name,op in [
        ('⭐ Сохранить','save'),('Похожие','similar'),('Выполнил','result0'),('Получил оплату','result4'),
        ('Другой статус','result'),('Скрыть','hide'),('Пожаловаться','report')]],back)


def handle(db,uid,mid,cmd,owner,now=None):
    now=int(time.time()) if now is None else now
    with db:
        db.execute('begin immediate')
        old=db.execute('select * from users where uid=?',(uid,)).fetchone()
        if old and db.execute('select 1 from processed where uid=? and mid=?',(uid,str(mid))).fetchone():
            return None
        if db.execute('select count(*) from processed where uid=? and ts>?',(uid,now-10)).fetchone()[0]>=20:
            return page('Слишком часто. Подождите 10 секунд.')
        start=re.fullmatch(r'/start ref_(\d{1,18})',cmd)
        result=profile(db,uid,'/start' if start else cmd,now)
        if cmd=='erase':
            return result
        db.execute('insert into processed values(?,?,?)',(uid,str(mid),now))
        if start and not old:
            invite(db,uid,int(start[1]))
        if result:
            if cmd in ('menu','settings','/start'):
                db.execute("update users set state='' where uid=?",(uid,))
            return result
        u=db.execute('select * from users where uid=?',(uid,)).fetchone()
        p=json.loads(u['profile'])
        premium=u['premium']>now
        state=u['state']

        def remember(value):
            db.execute('update users set state=? where uid=?',(value,uid))

        def store_profile():
            db.execute('update users set profile=? where uid=?',(json.dumps(p),uid))

        if cmd.startswith(('/admin','/control ','adm:','yes:')):
            return admin(db,uid,owner,cmd,now)
        if cmd in ('adapt','adapton','adaptoff'):
            if cmd!='adapt':
                db.execute('insert into preferences(uid,adapt) values(?,?) on conflict(uid) do update set adapt=excluded.adapt',
                           (uid,int(cmd=='adapton')))
                if cmd=='adaptoff':
                    db.execute("delete from user_actions where uid=? and action='opened'",(uid,))
            return page('С согласия категории открытых и сохранённых карточек влияют на порядок ленты. Отключение стирает историю открытий.',
                        [('Разрешить','adapton'),('Отключить и очистить','adaptoff')])
        if cmd in ('/help','help'):
            return page('18+ · Только РФ. /search — поиск, /demo — учебный режим, /start — анкета. '
                        'Попробуйте «100 ₽ за 30 минут». Строгий поиск скрывает неизвестные расходы. '
                        'Лента показывает отдельные публикации без рекомендации. Об оплате договаривайтесь с площадкой. '
                        'Жалоба доступна в карточке. Для удаления откройте Настройки.')
        if cmd.startswith('/suggest '):
            return page('Домен в карантине.' if suggest(db,cmd[9:],'предложение',now) else 'Нужен новый домен без пути и параметров.')
        if cmd.startswith('/') and not cmd.startswith('/code '):
            return page('Команда не распознана. /menu — меню, /hot — проекты, /demo — учебный режим.')
        if cmd.startswith('refs'):
            return references(db,int(cmd[5:]) if cmd[5:].isdigit() and len(cmd)<10 else 0)
        if cmd=='premium':
            return page(('Тест активен до '+local(u['premium']) if premium else 'Только тест. Без оплаты и продления.')+
                        '\n3 дня однократно. Код — /code КОД. Базовый режим даёт 3 подбора и 3 запроса в день.',
                        [('Попробовать','trial')])
        if cmd=='trial':
            ok=grant(db,uid,f'trial:{uid}',3,now,'trial')
            return page('Активировано на 3 дня.' if ok else 'Пробный доступ уже использован.')
        if cmd.startswith('/code '):
            return page('Код принят.' if redeem(db,uid,cmd[6:].strip(),now) else 'Код недоступен.')
        if cmd=='stats':
            hours=intervals(db,now) if premium else []
            return page(stats(db,uid,now)+(' \nЧасы появления за 28 дней, МСК и число записей '+str(hours) if hours else ''))
        if cmd=='cats':
            return page('Категории в ленте. Возможны расходы, проверяйте условия.',[(k,'cat:'+k) for k in [*CATS,'прочее']])
        if cmd=='video':
            return page('Видео · Уточняйте права на материалы, разрешение на ИИ, маркировку, правила публикации и зачёта просмотров.',
                        [('Монтаж и видео в ленте','cat:видео'),('Калькулятор CPM','calc')])
        if cmd=='calc':
            remember('calc')
            return page('Введите ставку в рублях за тысячу просмотров.')
        if cmd=='ask':
            remember('ask')
            return page('Правила без облачной модели. Напишите цель, например «500 ₽ за два часа».')
        if cmd=='input' or cmd.startswith('text:'):
            text=cmd[5:].strip()[:500]
            if state in ('calc','amount'):
                if not re.fullmatch('[1-9][0-9]{0,6}',text):
                    return page('Введите целое положительное число.')
                remember('')
                if state=='calc':
                    return page('До комиссий и лимитов, без гарантии\n'+'\n'.join(f'{v} просмотров · {rub(n)}' for v,n in calculator(int(text)*100).items()))
                p['target_amount']=int(text)
                store_profile()
                return page('Цель сохранена.')
            context=json.loads(state[2:]) if state.startswith('q:') else p
            q=parse(text,context)
            if state=='watch' or 'уведом' in text.lower():
                if not premium:
                    return page('Радар доступен в тестовом Premium.',[('Premium','premium')])
                db.execute('insert or ignore into saved_searches(uid,query) values(?,?)',(uid,json.dumps(q,sort_keys=True)))
                remember('')
                return page('Запрос сохранён. Доставка в тесте отключена.',[('Мои запросы','radar')])
            if parse(text)==parse('') and not any(w in text.lower() for w in ('условия','выгод','лучше','заработ','подработ')):
                return page('Не удалось выделить условия. Укажите сумму, время или категорию.',[('Открыть проекты','hot'),('В меню','menu')])
            if not quota(db,uid,now,'ai'):
                return page('Лимит запросов на сегодня исчерпан.')
            remember('q:'+json.dumps(q))
            state='q:'+json.dumps(q)
            cmd='query'
        if cmd=='radar':
            rows=db.execute('select id,query from saved_searches where uid=?',(uid,)).fetchall()
            return page('Радар · Рассылки отключены.\n'+'\n'.join(f'№{i} · {describe(json.loads(v))}' for i,v in rows),
                        [('Добавить','watch')]+[(f'Удалить №{i}',f'drop:{i}') for i,v in rows])
        if cmd=='watch':
            remember('watch')
            return page('Напишите условия для постоянного поиска.')
        if re.fullmatch(r'drop:\d{1,15}',cmd):
            db.execute('delete from saved_searches where uid=? and id=?',(uid,int(cmd[5:])))
            db.execute("delete from notification_queue where uid=? and status='pending'",(uid,))
            return page('Запрос удалён.')
        q=json.loads(state[2:]) if state.startswith('q:') else p
        w=db.execute("select value from system_health where key='weights'").fetchone()
        weights=json.loads(w[0]) if w else WEIGHTS
        jobs=list(current(db,now))
        adapt=db.execute('select 1 from preferences where uid=? and adapt=1',(uid,)).fetchone()
        actions=db.execute('select job,action from user_actions where uid=?',(uid,)).fetchall()
        hidden={i for i,a in actions if a=='hide'}
        jobs=[j for j in jobs if j['id'] not in hidden]
        match=re.fullmatch(r'(open|save|hide|similar|report|result[0-5]?):(\d{1,15}):(\d{1,10})',cmd)
        if match:
            op,job,v=match.groups()
            j=next((x for x in jobs if x['id']==int(job) and x['version']==int(v)),None)
            if not j:
                return page('Карточка устарела. Обновите поиск.',[('Обновить','hot')])
            if op=='open':
                if adapt:
                    db.execute("insert or replace into user_actions values(?,?,'opened',?)",(uid,job,now))
                return card(j,q,now,weights,p.get('back','menu'),change(db,job) if premium else None)
            if op=='report':
                db.execute('insert or ignore into complaints values(?,?,?)',(uid,job,now))
                return page('Жалоба зарегистрирована.')
            if op=='result':
                return page('Ваш самоотчёт',[(s,f'result{i}:{job}:{v}') for i,s in enumerate(STATES)])
            if op.startswith('result'):
                db.execute('insert or replace into task_results(uid,job,status,ts) values(?,?,?,?)',(uid,job,STATES[int(op[-1])],now))
                return page('Сохранено как самоотчёт.')
            if op=='similar':
                cmd='cat:'+j['category']
            else:
                db.execute('insert or ignore into user_actions values(?,?,?,?)',(uid,job,op,now))
                if op=='save':
                    reward(db,uid,now)
                return page('Сохранено.' if op=='save' else 'Скрыто.',[('К выдаче',p.get('back','menu'))])
        if cmd=='route':
            if not premium:
                return page('Маршруты доступны в тестовом Premium.',[('Premium','premium')])
            minutes,total,gap,plan=route(jobs,q,now)
            return page(f'{minutes} мин · {rub(total)} после расходов · до цели {rub(gap)}\n'
                         +('\n'.join(f"{i}. {j['title']} · комиссия {rub(j['fee'])} · {j['url']}" for i,j in enumerate(plan,1))
                         or 'Нет подтверждённых данных о времени, расходах и выводе.'),[('Радар','radar')])
        key,_,offset=cmd.partition('|')
        start=int(offset) if offset.isdigit() and len(offset)<6 else 0
        heading='Публикации RSS · расходы, сроки и приём откликов не подтверждены. Это не рекомендации.'
        extra=[]
        if key in ('hot','vacancies','budgets','compare') or key.startswith('cat:'):
            jobs=[j for j in jobs if j['kind']==('вакансия' if key=='vacancies' else 'проект')]
            if key=='hot':
                extra=[('Сравнить бюджеты','budgets'),('По категории','cats')]
            if key in ('compare','budgets'):
                limit=q.get('target_amount',0) if key=='compare' else 0
                cats=q.get('category') if key=='compare' else None
                jobs=[j for j in jobs if j.get('amount') and j['amount']>=limit*100
                      and (not cats or j['category'] in cats)]
                heading=f'Только бюджеты от {limit} ₽. Это полная стоимость проекта. Время, устройство, вложения и выплата не проверены.'
            if key.startswith('cat:'):
                cats=[key[4:]]+(['монтаж'] if key=='cat:видео' else [])
                jobs=[j for j in jobs if j['category'] in cats]
            jobs.sort(key=lambda j:j.get('amount',0) if key in ('compare','budgets') else j['published'],reverse=True)
            if adapt and key=='hot':
                affinity=dict(db.execute("""select category,sum(case action when 'save' then 2 else 1 end)
                    from user_actions join opportunities on job=id where uid=? and action in ('opened','save')
                    group by category""",(uid,)))
                if affinity:
                    jobs.sort(key=lambda j:affinity.get(j['category'],0),reverse=True)
                    heading+='\nПорядок по категориям ваших открытий (+1) и сохранений (+2).'
        elif key=='saved':
            jobs=[j for j in jobs if j['id'] in {i for i,a in actions if a=='save'}]
        elif key=='promo':
            heading='Проверенные денежные акции'
            jobs=[j for j in jobs if promotion(j,now)]
        elif key in ('find','mobile','query'):
            if key!='query':
                q=dict(p)
                if key=='mobile':
                    q['device']='phone'
                remember('q:'+json.dumps(q))
            if q.get('new'):
                tried={i for i,a in actions}|{r[0] for r in db.execute('select job from task_results where uid=?',(uid,))}
                jobs=[j for j in jobs if j['id'] not in tried]
            jobs=select(jobs,q,now,weights)
            heading='Ваш запрос · '+describe(q)
            if not premium:
                jobs=jobs[:3]
                if jobs and not quota(db,uid,now,'personal'):
                    return page('Лимит подборок исчерпан.',[('Лента','hot')])
            extra=[('Маршрут','route'),('Радар','radar'),('Только категория и бюджет','compare'),('Лента без фильтров','hot')]
        else:
            return page('Кнопка устарела. Вернитесь в меню.')
        p['back']=cmd
        store_profile()
        buttons=[(((rub(j['amount'])+' · ') if j.get('amount') else '')+j['title'][:45],f"open:{j['id']}:{j['version']}") for j in jobs[start:start+5]]
        if len(jobs)>start+5:
            buttons.append(('Дальше',f'{key}|{start+5}'))
        return page(heading+('\nНайдено '+str(len(jobs)) if jobs else '\nПодтверждённых совпадений нет.'),
                    buttons+extra,f'{key}|{start-5}' if start else 'menu')


def describe(q):
    return (f"{q.get('target_amount','—')} ₽ · {q.get('available_minutes','—')} мин · "
            +{'phone':'телефон','pc':'ПК','android':'Android','ios':'iPhone'}.get(q.get('device'),'любое устройство')
            +' · без вложений '+', '.join(q.get('category',[])+q.get('filters',[])).replace('_',' '))
