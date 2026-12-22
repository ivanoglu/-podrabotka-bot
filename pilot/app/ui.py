import json

HELLO = 'Привет! Я твой персональный помощник по заработку. Пока ты занимаешься своими делами, я ищу подходящие задания, выгодные предложения и новые возможности. Давай настроим поиск под тебя'
MENU = [('🔥 Горячие задания','hot'),('💰 Заработать сейчас','find'),('🤖 Спросить ИИ','ask'),
        ('📱 Работа с телефона','mobile'),('🎬 Заработок на видео','video'),('🎁 Акции и бонусы','promo'),
        ('🔍 Все категории','cats'),('📡 Радар заработка','radar'),('⭐ Избранное','saved'),
        ('📊 Моя статистика','stats'),('💎 Premium','premium'),('⚙️ Настройки','settings'),
        ('🆘 Поддержка','help'),('Справочник','refs'),('Вакансии','vacancies'),('Демо','demo')]
OPTIONS = {
    'target_amount': ('Цель в день, ₽','100 300 500 1000 2000'),
    'available_minutes': ('Время, мин','15 30 60 120 180'),
    'device': ('Устройство','Android iPhone ПК Все'),
    'skills': ('Навыки','Новичок Соцсети Съёмка Монтаж Тексты Изображения ИИ Техника'),
    'filters': ('Обязательные условия','Без_НПД Без_публикаций Без_установки Без_ID Карта_РФ Сегодня'),
    'schedule': ('Уведомления по Москве','Выкл Утро День Вечер Сразу')}
DEFAULT = dict(country='RU',currency='RUB',investment_allowed=False)


def page(text, buttons=(), back='menu'):
    keys = [[{'text': label, 'url' if value.startswith('https://') else 'callback_data': value}]
            for label,value in buttons]
    if back:
        keys.append([{'text':'← Назад','callback_data':back}])
    return text[:4000], {'inline_keyboard':keys}


def menu():
    return page('ПОДРАБОТКА · 18+\nПлатит площадка. Доход не гарантирован. /help', MENU, None)


def settings(p):
    return page('Поиск без вложений. Измените любой пункт.',
                [(label+' · '+str(p.get(k) or '—'),'set:'+k) for k,(label,_) in OPTIONS.items()]
                + [('Своя сумма','custom'),('Персонализация','adapt'),('Пропустить','menu'),('Удалить профиль','delete')])


def profile(db, uid, action, now):
    db.execute('insert or ignore into users(uid,created,seen,profile) values(?,?,?,?)',
               (uid,now,now,json.dumps(DEFAULT)))
    db.execute('update users set seen=? where uid=?',(now,uid))
    p = json.loads(db.execute('select profile from users where uid=?',(uid,)).fetchone()[0])
    if action=='/start':
        return page(HELLO+'\n\n18+ · Закрытый тест. Фоновая доставка отключена.',
                    [('Настроить','settings'),('Пропустить','menu')],None)
    if action=='menu':
        return menu()
    if action=='settings':
        return settings(p)
    if action=='delete':
        return page('Удалить профиль поиска со всей историей? Демо хранится отдельно.', [('Да, удалить','erase')])
    if action=='erase':
        db.execute('delete from users where uid=?',(uid,))
        return page('Профиль поиска удалён. /start',(),None)
    if action=='custom':
        db.execute("update users set state='amount' where uid=?",(uid,))
        return page('Введите целую сумму в рублях.',back='settings')
    if action.startswith(('set:','pick:')):
        parts=action.split(':')
        key=parts[1]
        if key not in OPTIONS:
            return menu()
        label,values=OPTIONS[key]
        options=values.split()
        if len(parts)==2:
            return page(label,[(v.replace('_',' '),f'pick:{key}:{i}') for i,v in enumerate(options)],'settings')
        if not parts[2].isdigit() or int(parts[2])>=len(options):
            return menu()
        value=options[int(parts[2])]
        if key in ('skills','filters'):
            group=set(p.get(key,[]))
            p[key]=sorted(group ^ {value})
        elif key=='device':
            p[key]=['android','ios','pc','any'][int(parts[2])]
        else:
            p[key]=int(value) if value.isdigit() else value
        db.execute('update users set profile=? where uid=?',(json.dumps(p),uid))
        return settings(p)
