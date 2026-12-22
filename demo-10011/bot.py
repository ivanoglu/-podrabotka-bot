"""Private-chat demo. Python 3.11+, no third-party dependencies."""
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request

HOME = [["Найти задание", "Моё задание"], ["Мои результаты", "Помощь"]]
BACK = [["Меню"]]
DEMO = "ДЕМО · Условные суммы, без выплат\n\n"
JOBS = [
    ("Проверить форму", 15, 80, "Поле города принимает только цифры. Опишите ожидаемое и фактическое поведение."),
    ("Проверить подписку", 30, 150, "Экран обещает бесплатный период, но не показывает дату списания. Напишите два вопроса к описанию тарифа."),
    ("Придумать ролик", 60, 350, "Придумайте сценарий 15-секундного видео о поиске подработки. Пришлите план трёх кадров."),
    ("Подготовить публикацию", 120, 600, "Для ролика о выборе удалённой работы напишите два заголовка и описание. Публиковать ничего не нужно."),
]


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, title TEXT, minutes INTEGER, price INTEGER,
        brief TEXT, owner INTEGER, state TEXT DEFAULT 'open', answer TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS one_active ON jobs(owner)
        WHERE state IN ('taken','review');
    CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, step TEXT, minutes INTEGER);
    CREATE TABLE IF NOT EXISTS replies(uid INTEGER, mid INTEGER, payload TEXT,
        PRIMARY KEY(uid,mid));
    """)
    with db:
        db.executemany("INSERT OR IGNORE INTO jobs(id,title,minutes,price,brief) VALUES(?,?,?,?,?)",
                       [(i, *job) for i, job in enumerate(JOBS, 1)])
    return db


def handle(db, uid, mid, text, admin=None):
    # A Telegram retry must never claim a second job or repeat a decision.
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM replies WHERE uid=? AND mid=?", (uid, mid)).fetchone()
        if row:
            return json.loads(row[0])
        db.execute("INSERT OR IGNORE INTO users VALUES(?, 'home', 120)", (uid,))
        body, keys = route(db, uid, text.strip(), admin)
        result = [DEMO + body, keys]
        if uid == admin and text.strip() == "/queue":
            return result  # Do not cache another person’s answer.
        db.execute("INSERT INTO replies VALUES(?,?,?)", (uid, mid, json.dumps(result)))
        return result


def route(db, uid, text, admin):
    def step(value):
        db.execute("UPDATE users SET step=? WHERE uid=?", (value, uid))

    def card(j):
        return f"№{j['id']} • {j['title']}\n{j['minutes']} мин · {j['price']} ₽\n{j['brief']}"

    user = db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()
    job = db.execute("SELECT * FROM jobs WHERE owner=? AND state IN ('taken','review')", (uid,)).fetchone()
    if text in ("/start", "Меню", "/cancel"):
        step("home")
        return "Сколько времени у вас есть? Подберём короткое онлайн-задание. Работает из любого города России.", HOME
    if text in ("Помощь", "/help"):
        return ("Выберите время и сумму, возьмите задание и отправьте текст на проверку. "
                "Работа проверяется вручную. Не присылайте личные данные, пароли или реквизиты. "
                "Кнопка «Меню» сохраняет взятое задание. /delete удаляет ваши ответы и историю.", HOME)
    if text == "/delete":
        db.execute("UPDATE jobs SET owner=NULL,answer=NULL,state='open' WHERE owner=?", (uid,))
        db.execute("DELETE FROM replies WHERE uid=?", (uid,))
        db.execute("DELETE FROM users WHERE uid=?", (uid,))
        return "Локальная история и ответы удалены. Сообщения в Telegram остаются.", HOME
    if text.startswith(("/queue", "/accept", "/return")):
        if uid != admin:
            return "Только для проверяющего.", HOME
        if text == "/queue":
            j = db.execute("SELECT * FROM jobs WHERE state='review' ORDER BY id LIMIT 1").fetchone()
            if not j:
                return "Пока нет работ на проверке.", HOME
            return card(j) + "\n\nОтвет участника ниже.\n" + j["answer"], [
                [f"/accept {j['id']}", f"/return {j['id']}"], ["Меню"]]
        cmd, _, number = text.partition(" ")
        if cmd not in ("/accept", "/return"):
            return "Используйте /queue", HOME
        state = "done" if cmd == "/accept" else "taken"
        changed = db.execute("UPDATE jobs SET state=?, answer=NULL WHERE id=? AND state='review'",
                             (state, number)).rowcount
        return ("Решение сохранено." if changed else "Нет такой работы на проверке."), HOME
    if text == "Мои результаты":
        n, total = db.execute("SELECT count(*),coalesce(sum(price),0) FROM jobs WHERE owner=? AND state='done'",
                              (uid,)).fetchone()
        return f"Принято работ — {n}. Условная сумма — {total} ₽.", HOME
    if text == "Моё задание" or (text == "Найти задание" and job):
        step("home")
        if not job:
            return "Нет активного задания. Проверьте «Мои результаты».", HOME
        if job["state"] == "review":
            return card(job) + "\n\nНа проверке.", HOME
        return card(job), [["Сдать работу", "Освободить"], ["Меню"]]
    if text == "Найти задание":
        step("time")
        return "Сколько минут есть на работу?", [["15", "30", "60", "120"], ["Меню"]]
    if text == "Освободить" and job and job["state"] == "taken":
        db.execute("UPDATE jobs SET state='open',owner=NULL WHERE id=?", (job["id"],))
        step("home")
        return "Задание снова доступно.", HOME
    if text == "Сдать работу" and job and job["state"] == "taken":
        step("answer")
        return "Пришлите результат одним текстом (10–1500 символов). Его увидит проверяющий. Не указывайте личные данные.", BACK
    if user["step"] == "answer" and job and job["state"] == "taken":
        if not 10 <= len(text) <= 1500 or text.startswith("/"):
            return "Нужен текст от 10 до 1500 символов.", BACK
        db.execute("UPDATE jobs SET state='review',answer=? WHERE id=?", (text, job["id"]))
        step("home")
        return "Отправлено. Статус можно проверить в «Моё задание», принятые работы — в «Мои результаты».", HOME
    if user["step"] == "time":
        if text not in ("15", "30", "60", "120"):
            return "Выберите 15, 30, 60 или 120 минут.", [["15", "30", "60", "120"], ["Меню"]]
        db.execute("UPDATE users SET minutes=?,step='price' WHERE uid=?", (int(text), uid))
        return "Минимальная сумма за задание в рублях?", [["0", "100", "300", "500"], ["Меню"]]
    if user["step"] == "price":
        if not (text.isascii() and text.isdigit() and len(text) <= 6):
            return "Введите целое число от 0 до 999999.", BACK
        rows = db.execute("""SELECT * FROM jobs WHERE minutes<=? AND price>=? AND state='open'
                            ORDER BY price DESC LIMIT 5""", (user["minutes"], int(text))).fetchall()
        step("home")
        if not rows:
            return "Нет подходящих заданий. Попробуйте увеличить время или снизить сумму.", HOME
        return "\n\n".join(map(card, rows)), [[f"Взять №{j['id']}"] for j in rows] + BACK
    if text.startswith("Взять №") and not job:
        number = text.removeprefix("Взять №")
        if db.execute("UPDATE jobs SET owner=?, state='taken' WHERE id=? AND state='open'",
                      (uid, number)).rowcount:
            step("home")
            return route(db, uid, "Моё задание", admin)
        return "Задание уже недоступно. Запустите поиск ещё раз.", HOME
    return "Выберите действие в меню.", HOME


def api(token, method, **params):
    url = f"https://api.telegram.org/bot{token}/{method}"
    req = urllib.request.Request(url, json.dumps(params).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as res:
        return json.load(res)["result"]


def run(token, db, admin, call=api):
    offset = 0
    while True:
        update = None
        try:
            for update in call(token, "getUpdates", offset=offset, timeout=25, allowed_updates=["message"]):
                msg = update.get("message", {})
                if msg.get("chat", {}).get("type") == "private" and "text" in msg:
                    uid = msg["chat"]["id"]
                    body, keys = handle(db, uid, msg["message_id"], msg["text"], admin)
                    call(token, "sendMessage", chat_id=uid, text=body,
                         reply_markup={"keyboard": keys, "resize_keyboard": True})
                offset = update["update_id"] + 1
        except urllib.error.HTTPError as error:
            if error.code in (400, 403) and update is not None:
                offset = update["update_id"] + 1
            elif error.code in (400, 401, 403, 404, 409):
                raise SystemExit("Проверьте токен и отсутствие второго экземпляра бота.") from None
            else:
                time.sleep(30 if error.code == 429 else 5)
        except (OSError, ValueError):
            time.sleep(5)


if __name__ == "__main__":
    import sys
    if "--demo" in sys.argv:
        db = connect(":memory:")
        uid = 1
        for i in range(10000):
            try:
                line = "/start" if not i else input("> ")
            except EOFError:
                break
            if line in ("/admin", "/user"):
                uid = 2 if line == "/admin" else 1
                line = "/queue" if uid == 2 else "Меню"
            body, keys = handle(db, uid, i, line, 2)
            print(body, "\n", " | ".join(k for row in keys for k in row))
    else:
        if not os.getenv("BOT_TOKEN") or not os.getenv("ADMIN_ID", "").isdigit():
            sys.exit("Задайте BOT_TOKEN и ADMIN_ID или запустите python bot.py --demo")
        run(os.environ["BOT_TOKEN"], connect("bot.db"), int(os.environ["ADMIN_ID"]))
