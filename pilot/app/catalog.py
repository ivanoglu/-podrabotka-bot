import json
import re
from .ui import page

LINKS = {'www.fl.ru':r'https://www\.fl\.ru/projects/([0-9]+)/[a-zA-Z0-9_-]+\.html',
         'career.habr.com':r'https://career\.habr\.com/vacancies/([0-9]+)'}
BAD = re.compile(r'казино|ставки на|букмек|пирамид|перевод денег|аренд.{0,15}аккаунт|депозит|предоплат|залог|кредит|займ|крипт|обнал|карт[уы] банка|(?:смс|sms)[- ]?код|apk\b|накрутк|спам|рассылк|отзыв|лайк|подписчик|выкуп|переда.{0,15}паспорт|18\+|беттинг|гемблинг|обход блокиров|оплат.{0,10}доступ',re.I)
CONTACT = re.compile(r'@|(?:https?://|t\.me/|www\.)|(?:\d\D?){10}|[\u202a-\u202e\u2066-\u2069]',re.I)
CATS = {'монтаж':'монтаж|нарезк|видеоредак','видео':'видео|ролик|баннер|ugc|озвуч|reels','опросы':'опрос|анкет|интервью',
        'тестирование':'тестир|тестиров|qa\\b','тексты':'текст|копирайт|редактор|стать[яи]|переводчик',
        'дизайн':'дизайн|лого|макет|иллюстрац','ИИ':'нейросет|разметк|gpt|\\bии\\b',
        'программирование':'программ|разработ|python|developer|сайт|backend|frontend',
        'данные':'таблиц|ввод данных|поиск информац','аудио':'аудио|расшифров|диктор','фото':'фото|ретуш'}


def category(text):
    return next((k for k,v in CATS.items() if re.search(v,text,re.I)),'прочее')


def valid(source,url):
    return re.fullmatch(LINKS.get(source,r'(?!)'),url)


def references(db, offset):
    rows=db.execute("select * from sources where status='reference' and level>=1 order by name limit 6 offset ?",(offset,)).fetchall()
    buttons=[]
    lines=['Справочник 18+ · Только условия площадок. Наличие работы и выплата не подтверждены.']
    for row in rows[:5]:
        r=json.loads(row['details'])
        lines.append(f"{row['name']} · {r['категории']}\n{r['условия']}. Вывод — {r['вывод']}. Сверка {r['дата']}")
        buttons.append((row['name'],r['подтверждение']))
    if len(rows)>5:
        buttons.append(('Дальше',f'refs:{offset+5}'))
    return page('\n\n'.join(lines),buttons, f'refs:{offset-5}' if offset else 'menu')


def publish(db,source,items,now):
    if not items:
        raise ValueError('Пустой ответ')
    with db:
        db.execute('begin immediate')
        for data in items:
            link=data['url']
            match=valid(source,link)
            if not match or BAD.search(data['title']) or CONTACT.search(data['title']):
                raise ValueError('Неверные данные')
            raw=json.dumps(data,sort_keys=True,ensure_ascii=False)
            job,version=db.execute("""insert into opportunities(source,ext,title,url,category,amount,minutes,checked,expires,data)
            values(?,?,?,?,?,?,?,?,?,?) on conflict(source,ext) do update set
            version=version+(data!=excluded.data or active=0 or expires<=excluded.checked),
            title=excluded.title,url=excluded.url,category=excluded.category,amount=excluded.amount,
            minutes=excluded.minutes,checked=excluded.checked,expires=excluded.expires,data=excluded.data,active=1
            returning id,version""",(source,match[1],data['title'],link,data['category'],data.get('amount'),
            data.get('minutes'),now,min(now+2100,data.get('deadline',now+2100)),raw)).fetchone()
            db.execute('insert or ignore into opportunity_versions values(?,?,?,?,?)',(job,version,now,data.get('amount'),raw))
        db.execute('update opportunities set active=0 where source=? and checked<?',(source,now))
        db.execute("update sources set level=3,checked=?,error='',retry=?,failures=0 where id=?",(now,now+1200,source))
        db.execute("insert into source_checks values(?,?,'ok',?)",(source,now,len(items)))


def current(db,now):
    for r in db.execute("""select o.* from opportunities o join sources s on s.id=o.source
        where s.status!='blocked' and s.level>=3 and s.error='' and active=1 and expires>? order by checked desc,id desc""",(now,)):
        if valid(r['source'],r['url']) and not BAD.search(r['title']) and not CONTACT.search(r['title']):
            yield dict(json.loads(r['data']),**dict(r))
