"""One local health check. Explicit stop flags always win."""
import subprocess
import sys
from pathlib import Path
from manage import HOME,ENABLE,STOP,bot,running


def check():
    if not ENABLE.is_file() or not bot.KEY.is_file():
        return
    lock=bot.acquire(HOME/'switch.lock')
    if not lock:
        return
    with lock:
        if not ENABLE.is_file():
            return
        if not bot.STOP.exists() and not running(bot.LOCK):
            bot.main('start')
        if not STOP.exists() and not running(HOME/'search-worker.lock'):
            subprocess.Popen([sys.executable,'-B',str(Path(__file__).with_name('monitor.py'))],
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)


if __name__=='__main__':
    check()
