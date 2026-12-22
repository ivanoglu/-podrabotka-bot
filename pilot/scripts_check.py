import asyncio
from app.database import connect
from app.sources import FEEDS,refresh


async def main():
    db=connect(':memory:')
    for source in FEEDS:
        print(source,await refresh(db,source))
    print('rows, prices',tuple(db.execute('select count(*),count(amount) from opportunities').fetchone()))
    db.close()


if __name__=='__main__':
    asyncio.run(main())
