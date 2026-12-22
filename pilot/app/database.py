import csv
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


def connect(path):
    if Path(path).name in {'pilot.sqlite', 'history.sqlite', 'bot.db'}:
        raise ValueError('Выберите отдельную базу')
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('pragma foreign_keys=on')
    if not db.execute('pragma user_version').fetchone()[0]:
        if db.execute('select count(*) from sqlite_master').fetchone()[0]:
            raise ValueError('Чужая база')
        db.executescript((ROOT/'migrations/001.sql').read_text('utf8'))
    if db.execute('pragma user_version').fetchone()[0]==1:
        db.executescript((ROOT/'migrations/002.sql').read_text('utf8'))
    if db.execute('pragma user_version').fetchone()[0]!=2:
        raise ValueError('Неподдерживаемая версия базы')
    db.execute('pragma journal_mode=WAL')
    with db, (ROOT/'sources.psv').open(encoding='utf8') as file:
        for r in csv.DictReader(file, delimiter='|'):
            db.execute('''insert into sources(id,name,level,status,details) values(?,?,?,?,?)
                       on conflict(id) do update set details=excluded.details,name=excluded.name
                       where sources.details!=excluded.details''',
                       (r['id'], r['название'], int(r['уровень']), 'reference' if r['уровень']=='1' else 'quarantine', json.dumps(r,ensure_ascii=False)))
    return db


def backup(db, directory, day):
    path = Path(directory)/f'search-{int(day)}.bak'
    tmp = path.with_suffix('.partial')
    dest = sqlite3.connect(tmp)
    try:
        db.backup(dest)
        if dest.execute('pragma integrity_check').fetchone()[0]!='ok':
            raise ValueError('Ошибка копии')
    finally:
        dest.close()
    tmp.replace(path)
    return path
