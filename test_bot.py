import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from unittest.mock import Mock
from bot import connect, handle, run


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "test.db")
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        self.ids = count(1)

    def send(self, *messages, uid=1):
        for text in messages:
            reply = handle(self.db, uid, next(self.ids), text, 9)
        return reply[0]

    def submit(self):
        self.send("Взять №2", "Сдать работу", "Когда и сколько спишут?")

    def test_help_before_task(self):
        help_text = self.send("/help")
        for phrase in ("Найти задание", "Взять №", "Сдать работу", "Мои результаты",
                       "ДЕМО", "Условные суммы", "без выплат"):
            self.assertIn(phrase, help_text)
        self.assertIn("Сколько минут", self.send("Найти задание"))

    def test_help_while_entering_answer(self):
        reply = self.send("Взять №2", "Сдать работу", "/help")
        self.assertIn("Сдать работу", reply)
        answer = "Готовый результат работы"
        self.assertIn("Отправлено", self.send(answer))
        queued = self.send("/queue", uid=9)
        self.assertIn("№2", queued)
        self.assertIn(answer, queued)

    def test_filter(self):
        r = self.send("/start", "Найти задание", "30", "100")
        self.assertIn("№2", r)
        for i in [1, 3, 4]:
            self.assertNotIn(f"№{i}", r)

    def test_invalid_and_empty(self):
        self.assertIn("Выберите", self.send("Найти задание", "999"))
        self.assertIn("целое", self.send("15", "-1"))
        self.assertIn("Нет подходящих", self.send("500"))

    def test_race(self):
        def take(n):
            db = connect(self.path)
            try:
                return handle(db, n, 42, "Взять №3", 9)[0]
            finally:
                db.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum("№3" in t for t in pool.map(take, (1, 2))), 1)

    def test_one_active_and_release(self):
        self.send("Взять №2", "Взять №3")
        self.assertIn("№2", self.send("Моё задание"))
        self.send("Освободить")
        self.assertIn("№2", self.send("Взять №2", uid=3))

    def test_admin_only(self):
        self.submit()
        for cmd in ("/queue", "/accept 2", "/return 2"):
            self.assertIn("Только", self.send(cmd))
        self.assertIn("На проверке", self.send("Моё задание"))

    def test_return_and_retry(self):
        self.submit()
        self.assertIn("Когда", self.send("/queue", uid=9))
        self.send("/return 2", uid=9)
        self.assertIn("10 до", self.send("Сдать работу", "ок"))
        self.assertIn("Отправлено", self.send("Исправил описание"))

    def test_idempotent(self):
        self.submit()
        for _ in range(2):
            handle(self.db, 9, 100, "/accept 2", 9)
        self.assertIn("Нет такой", self.send("/accept 2", uid=9))
        self.assertIn("1. Условная сумма — 150", self.send("Мои результаты"))

    def test_restart(self):
        self.submit()
        db = connect(self.path)
        self.addCleanup(db.close)
        self.assertIn("На проверке", handle(db, 1, 123, "Моё задание", 9)[0])

    def test_delete(self):
        self.submit()
        self.send("/queue", uid=9)
        self.send("/delete")
        self.assertIn("нет работ", self.send("/queue", uid=9))
        self.assertFalse(self.db.execute("SELECT answer FROM jobs WHERE answer IS NOT NULL").fetchall())
        self.assertIn("№2", self.send("Взять №2", uid=3))

    def test_transport(self):
        updates = [{"update_id": i, "message": {"chat":{"id":1, "type":kind},
                    "text":"/start", "message_id":i}} for i, kind in enumerate(("group", "private"), 5)]
        call = Mock(side_effect=[updates, {}, KeyboardInterrupt()])
        with self.assertRaises(KeyboardInterrupt):
            run("fake", self.db, 9, call)
        self.assertEqual(call.call_args_list[1].args[1], "sendMessage")
        self.assertEqual(call.call_args.kwargs["offset"], 7)
        self.assertEqual(call.call_count, 3)
