"""Local Windows control. Never compete for Telegram updates."""
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'demo-10011'))
import launcher as bot
from app.database import backup
from app.bridge import Bridge

HOME=bot.HOME
ENABLE=HOME/'search.enabled'
STOP=HOME/'search-stop.flag'
DB=HOME/'search.sqlite'


def running(path):
    handle=bot.acquire(path)
    if handle:
        handle.close()
    return handle is None


def info():
    bot.status()
    print('Сборщик',running(HOME/'search-worker.lock'))
    if DB.exists():
        db=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True)
        try:
            print('База',db.execute('pragma quick_check').fetchone()[0])
            print('Проверки',db.execute('select source,state,count from source_checks order by ts desc limit 4').fetchall())
            print('Активные записи и бюджеты',db.execute("""select source,count(*),count(amount) from opportunities
                  join sources on sources.id=source where expires>unixepoch() and active=1 and error='' and status!='blocked'
                  group by source""").fetchall())
        finally:
            db.close()


def stop_worker():
    STOP.touch()
    for _ in range(110):
        if not running(HOME/'search-worker.lock'):
            return
        time.sleep(.5)
    STOP.unlink(missing_ok=True)
    sys.exit('Сборщик ещё завершает запрос.')


def switch(enable,upgrade=False):
    if not bot.KEY.exists():
        sys.exit('Нужна локальная настройка BOT_SETUP.bat')
    if enable:
        if upgrade:
            stop_worker()
            if DB.exists():
                db=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True)
                try:
                    backup(db,HOME,int(time.time()))
                finally:
                    db.close()
        bridge=Bridge(DB,1)
        bridge.close()
    if running(bot.LOCK):
        bot.STOP.touch()
        for _ in range(90):
            if not running(bot.LOCK):
                break
            time.sleep(.5)
        else:
            bot.STOP.unlink(missing_ok=True)
            sys.exit('Процесс ещё занят. Второй запуск отменён.')
    if enable:
        ENABLE.touch()
        STOP.unlink(missing_ok=True)
    else:
        ENABLE.unlink(missing_ok=True)
        STOP.touch()
    try:
        bot.main('start')
    except (Exception,SystemExit):
        if enable and not running(bot.LOCK):
            ENABLE.unlink(missing_ok=True)
            STOP.touch()
            bot.main('start')
            sys.exit('Восстановлен режим демо.')
        raise


if __name__=='__main__':
    HOME.mkdir(exist_ok=True,parents=True)
    action=sys.argv[1]
    if action=='status':
        info()
    elif action in ('enable','demo','upgrade','stop'):
        lock=bot.acquire(HOME/'switch.lock')
        if not lock:
            sys.exit('Переключение уже запущено.')
        with lock:
            if action=='stop':
                bot.main('stop')
                stop_worker()
            else:
                switch(action!='demo',action=='upgrade')
        info()
    else:
        sys.exit('enable | demo | status | upgrade | stop')
