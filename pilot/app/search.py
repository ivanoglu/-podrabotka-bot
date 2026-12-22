import re
from .catalog import category
from .ui import DEFAULT

RULES={'Без_НПД':'без самозан|без нпд','Без_публикаций':'без публикац','Без_установки':'без установ',
       'Без_ID':'без (?:паспорта|идентиф|подтверждения личности)','Карта_РФ':'карт','Сегодня':'сегодня',
       'Без_опыта':'без опыта|нович','Без_регистрации':'без .*регистрац|без регистрац',
       'Без_блога':'без блога','Без_лица':'без лица|без показа лица','Без_подписчиков':'без .*подписчик',
       'ИИ_разрешён':'разреш.*ии','Материалы':'готов.*материал','CPM':'cpm|за просмотры','Фикс':'фикс',
       'Просмотр':'смотреть видео|просмотр видео'}


def parse(text,profile=None):
    q={**DEFAULT,**(profile or {})}
    s=text.lower().replace('ё','е').replace('монтажж','монтаж').replace('телефна','телефона').replace('айфна','айфона')
    s=re.sub(r'\bдва часа','2 часа',s)
    s=re.sub(r'\bчас\b','60 мин',s) if not re.search(r'\d\s*час',s) else s
    amount=re.search(r'(\d{1,8})\s*(?:₽|руб|р\b)',s) or re.search(r'(?:хотя бы|от|дороже)\s*(\d{1,8})',s)
    if amount:
        q['target_amount']=int(amount[1])+int('дороже' in s)
    duration=re.search(r'(\d{1,4})\s*(мин|час|ч\b)',s)
    if duration:
        q['available_minutes']=int(duration[1])*(60 if duration[2].startswith('ч') else 1)
    for token,value in [('айфон|iphone|ios','ios'),('андроид|android','android'),('телефон|смартфон','phone'),('пк|компьют','pc')]:
        if re.search(token,s):
            q['device']=value
            break
    c=category(s)
    if c!='прочее':
        q['category']=[c] if c!='видео' else ['видео','монтаж']
    if 'ваканси' in s:
        q['kind']='вакансия'
    if 'не пробовал' in s:
        q['new']=True
    if 'вложен' in s:
        q['investment_allowed']=False
    if re.search(r'доллар|евро|[$€]|usd',s):
        q['currency']='other'
    if re.search(r'казахстан|беларус|украин',s):
        q['country']='other'
    flags=set(q.get('filters',[]))
    flags.update(k for k,v in RULES.items() if re.search(v,s))
    if flags:
        q['filters']=sorted(flags)
    for name in ('www.fl.ru','career.habr.com'):
        if name.removeprefix('www.') in s:
            if 'кроме' in s:
                q['exclude']=[name]
            else:
                q['source']=name
    return q
