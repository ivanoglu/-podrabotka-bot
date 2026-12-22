"""Windows-only private Telegram pilot. No credentials in arguments or logs."""
import ctypes as ct
from ctypes import wintypes as wt
import getpass
import json
import msvcrt
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import warnings
import bot

HOME=Path(os.environ['LOCALAPPDATA'])/'PodrabotkaUSJT'/'demo-10011'
KEY=HOME/'settings.dpapi'
LOCK=HOME/'poll.lock'
STOP=HOME/'stop.flag'
STATE=HOME/'status.txt'
READY='Демо запущено. getMe и опрос подтверждены.'


class Blob(ct.Structure):
    _fields_=[('size',wt.DWORD),('ptr',ct.c_void_p)]


def protect(data,encrypt):
    buf=ct.create_string_buffer(data)
    source=Blob(len(data),ct.addressof(buf))
    target=Blob()
    fn=ct.windll.crypt32.CryptProtectData if encrypt else ct.windll.crypt32.CryptUnprotectData
    if not fn(ct.byref(source),None,None,None,None,1,ct.byref(target)):
        raise RuntimeError('DPAPI')
    try:
        return ct.string_at(target.ptr,target.size)
    finally:
        ct.memset(target.ptr,0,target.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(target.ptr))


def acquire(path):
    handle=path.open('a+b')
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        handle.close()
        return None
    return handle


def status():
    handle=acquire(LOCK)
    if handle:
        handle.close()
    print('Процесс остановлен.' if handle else 'Процесс работает.')
    if STATE.exists():
        print('Последнее событие:',STATE.read_text(encoding='utf8'))
    if not KEY.exists():
        print('Сначала откройте BOT_SETUP.bat.')


def note(text):
    STATE.write_text(time.strftime('%Y-%m-%d %H:%M:%S ')+text,encoding='utf8')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def request(token,method,**params):
    req=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,
            json.dumps(params).encode(),{'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect).open(req,timeout=22) as r:
        return json.load(r)['result']


class Conflict(Exception):
    pass


def preflight(token,call=request):
    if not call(token,'getMe').get('is_bot'):
        raise ValueError()
    if call(token,'getWebhookInfo')['url']:
        raise Conflict()


def poll(token,admin,db,stop,call=request,notify=note,bridge=None):
    offset=0
    ready=False
    while not stop():
        try:
            if not ready:
                preflight(token,call)
            updates=call(token,'getUpdates',offset=offset,timeout=5,
                         allowed_updates=['message','callback_query'])
            if not ready:
                notify(('Закрытый поиск + ' if bridge else '')+READY)
                ready=True
            for update in updates:
                if stop():
                    return
                if bridge:
                    try:
                        if bridge.dispatch(update,lambda method,**params:call(token,method,**params)):
                            offset=update['update_id']+1
                            continue
                    except urllib.error.HTTPError as e:
                        bridge.health('telegram '+str(e.code))
                        if e.code not in (400,403):
                            raise
                        offset=update['update_id']+1
                        continue
                msg=update.get('message',{})
                chat=msg.get('chat',{})
                if chat.get('type')=='private' and 'text' in msg and not msg.get('from',{}).get('is_bot'):
                    uid=chat['id']
                    body,keys=bot.handle(db,uid,msg['message_id'],msg['text'],admin)
                    try:
                        call(token,'sendMessage',chat_id=uid,text=body,
                             reply_markup={'keyboard':keys,'resize_keyboard':True})
                    except urllib.error.HTTPError as e:
                        if e.code not in (400,403):
                            raise
                offset=update['update_id']+1
        except urllib.error.HTTPError as e:
            if e.code==409:
                raise Conflict() from None
            if e.code in (400,401,403,404):
                raise ValueError() from None
            ready=False
            notify('Ошибка Telegram. Повтор подключения.')
            time.sleep(30 if e.code==429 else 5)
        except OSError:
            ready=False
            notify('Нет соединения. Повтор через 5 секунд.')
            time.sleep(5)


def serve():
    handle=acquire(LOCK)
    if handle is None:
        return
    with handle:
        try:
            token,admin=json.loads(protect(KEY.read_bytes(),False))
            note('Проверка Telegram.')
            db=bot.connect(HOME/'pilot.sqlite')
            bridge=None
            try:
                if (HOME/'search.enabled').exists():
                    root=Path(__file__).resolve().parents[1]/'pilot'
                    sys.path.insert(0,str(root))
                    from app.bridge import Bridge
                    bridge=Bridge(HOME/'search.sqlite',admin)
                    if not (HOME/'search-stop.flag').exists():
                        lock=acquire(HOME/'search-worker.lock')
                        if lock:
                            lock.close()
                            subprocess.Popen([sys.executable,'-B',str(root/'monitor.py')],cwd=root,
                                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
                poll(token,admin,db,STOP.exists,bridge=bridge)
            finally:
                if bridge:
                    bridge.close()
                db.close()
            note('Остановлен по команде владельца.')
        except Conflict:
            note('Остановлен. Конфликт другого подключения или активный webhook.')
        except Exception:
            note('Остановлен. Проверьте настройки и доступ к Telegram.')


def main(action):
    HOME.mkdir(exist_ok=True,parents=True)
    if action=='serve':
        return serve()
    if action=='status':
        return status()
    if action=='stop':
        STOP.touch()
        print('Остановка запрошена. Проверьте BOT_STATUS.bat.')
        return
    if action not in ('setup','start'):
        raise ValueError()
    lock=acquire(LOCK)
    if not lock:
        return status()
    with lock:
        if action=='setup':
            warnings.simplefilter('error',getpass.GetPassWarning)
            token=getpass.getpass('Токен BotFather (скрыт): ').strip()
            admin=getpass.getpass('Числовой Telegram ID проверяющего (скрыт): ').strip()
            if not re.fullmatch(r'[0-9]+:[\w-]{25,}',token,re.ASCII) or not re.fullmatch('[1-9][0-9]{0,17}',admin):
                sys.exit('Неверный формат токена или числового Telegram ID.')
            data=json.dumps([token,int(admin)]).encode()
            sealed=protect(data,True)
            if protect(sealed,False)!=data:
                raise RuntimeError('DPAPI')
            temp=KEY.with_suffix('.tmp')
            temp.write_bytes(sealed)
            os.replace(temp,KEY)
        if not KEY.exists():
            print('Откройте BOT_SETUP.bat.')
            return
        STOP.unlink(missing_ok=True)
        note('Запуск.')
    child=subprocess.Popen([sys.executable,'-B',__file__,'serve'],cwd=Path(__file__).parent,
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
    for _ in range(90):
        if child.poll() is not None:
            status()
            sys.exit(1)
        if STATE.read_text(encoding='utf8').endswith(READY):
            break
        time.sleep(0.5)
    else:
        status()
        sys.exit('Подключение пока не подтверждено. Проверьте BOT_STATUS.bat.')
    status()


if __name__=='__main__':
    try:
        main(sys.argv[1])
    except PermissionError:
        sys.exit('Нет доступа к локальному хранилищу. Проверьте права на '+str(HOME))
    except RuntimeError:
        sys.exit('Ошибка DPAPI. Проверьте профиль пользователя Windows.')
    except (Exception,KeyboardInterrupt):
        print('Не удалось выполнить команду. Проверьте ввод и доступ к локальному хранилищу.')
        sys.exit(1)
