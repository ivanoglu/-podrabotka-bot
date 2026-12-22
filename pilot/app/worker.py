import asyncio
import time
from .database import connect,backup
from .sources import FEEDS,refresh
from .notifications import enqueue
from .discovery import inspect
from .admin import dashboard


async def run(home,acquire,once=False):
    lock=acquire(home/'search-worker.lock')
    if not lock:
        return
    with lock:
        db=connect(home/'search.sqlite')
        try:
            while not (home/'search-stop.flag').exists():
                await asyncio.gather(*(refresh(db,s) for s in FEEDS))
                now=int(time.time())
                inspect(db,now)
                enqueue(db,now)
                with db:
                    if db.execute('select 1 from preferences where owner_report=1').fetchone():
                        day=(now+10800)//86400
                        db.execute('insert or ignore into reports values(?,?)',(day,dashboard(db,now)))
                    db.execute("insert or replace into system_health values('heartbeat',?)",(now,))
                    db.execute('delete from processed where ts<?',(now-86400*2,))
                    db.execute('delete from usage where day<?',(now//86400-7,))
                if not (home/f'search-{now//86400}.bak').exists():
                    backup(db,home,now//86400)
                if once:
                    return
                for _ in range(60):
                    if (home/'search-stop.flag').exists():
                        return
                    await asyncio.sleep(5)
        finally:
            db.close()
