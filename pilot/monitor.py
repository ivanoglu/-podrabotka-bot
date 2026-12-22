import asyncio
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'demo-10011'))
from launcher import HOME,acquire
from app.worker import run

if __name__=='__main__':
    while not (HOME/'search-stop.flag').exists():
        try:
            asyncio.run(run(HOME,acquire))
            break
        except Exception as exc:
            (HOME/'search-error.txt').write_text(type(exc).__name__,encoding='ascii')
            time.sleep(60)
