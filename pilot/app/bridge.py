import re
import time
import urllib.error
from .database import connect
from .handlers import handle
from .ui import MENU,page


def command(text):
    cleaned=text.strip().strip('`').strip().lstrip('\u200b\ufeff')
    cleaned=re.sub(r'^(/[A-Za-z_]+)@[A-Za-z0-9_]+(?=\s|$)',r'\1',cleaned)
    if cleaned.startswith('/'):
        name,space,rest=cleaned.partition(' ')
        return name.lower()+space+rest
    name=re.sub(r'^[^а-яa-z0-9]+','',cleaned.lower()).strip()
    aliases={'пропустить':'menu','меню':'menu','настроить':'settings','помощь':'help',
             'поиск':'/search','search':'/search','старт':'/start','назад':'menu',
             'найти задание':'find','мои результаты':'stats','сравнить бюджеты':'budgets'}
    aliases.update({re.sub(r'^[^а-яa-z0-9]+','',title.lower()).strip():code for title,code in MENU})
    return aliases.get(name,'text:'+cleaned)


class Bridge:
    def __init__(self,path,owner):
        self.db=connect(path)
        self.owner=owner
        self.pending={}

    def health(self,value):
        with self.db:
            self.db.execute("insert or replace into system_health values('last_response',?)",
                            (str(int(time.time()))+' '+value,))

    def close(self):
        self.db.close()

    def dispatch(self,update,call):
        cb=update.get('callback_query')
        msg=cb.get('message',{}) if cb else update.get('message',{})
        chat=msg.get('chat',{})
        sender=(cb or msg).get('from',{})
        if chat.get('type')!='private' or chat.get('id')!=self.owner or sender.get('id')!=self.owner or sender.get('is_bot'):
            return False
        uid=self.owner
        text=msg.get('text','')
        mid=msg.get('message_id')
        if cb:
            try:
                call('answerCallbackQuery',callback_query_id=cb['id'])
            except urllib.error.HTTPError as ex:
                if ex.code!=400:
                    raise
            action=cb.get('data','')
        else:
            if not text:
                return False
            action=command(text)
        demo=self.db.execute("select 1 from system_health where key='demo'").fetchone()
        if action in ('demo','/demo'):
            with self.db:
                self.db.execute("insert or replace into system_health values('demo','1')")
            call('sendMessage',chat_id=uid,text='ДЕМО · Введите /start. Для возврата в поиск — /search.')
            return True
        if action in ('/search','/pilot','/menu','/hot') or cb:
            with self.db:
                self.db.execute("delete from system_health where key='demo'")
            if not cb:
                action={'/menu':'menu','/hot':'hot'}.get(action,'/start')
        elif demo or action.startswith(('/queue','/accept ','/return ')):
            return False
        if action=='/delete':
            action='delete'
        event=update['update_id']
        if event in self.pending:
            result=self.pending[event]
        elif action=='/invite':
            result=page('Доступ ограничен владельцем. Приглашения пока закрыты.')
        else:
            try:
                result=handle(self.db,uid,str(update['update_id']),action,self.owner)
            except Exception as exc:
                self.health(type(exc).__name__)
                result=page('Не удалось обработать запрос. Попробуйте снова из меню.')
        if result:
            if len(self.pending)>20:
                self.pending.clear()
            self.pending[event]=result
            body,markup=result
            params=dict(chat_id=uid,text=body,reply_markup=markup,link_preview_options={'is_disabled':True})
            if cb:
                try:
                    call('editMessageText',message_id=mid,**params)
                    self.pending.pop(event,None)
                    self.health('edited')
                    return True
                except urllib.error.HTTPError as ex:
                    if ex.code!=400:
                        raise
            call('sendMessage',**params)
            self.pending.pop(event,None)
            self.health('sent')
        return True
