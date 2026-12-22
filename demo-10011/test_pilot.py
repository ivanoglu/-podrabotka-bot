import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
import bot
import launcher as app


class Pilot(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'demo.sqlite'
            db=bot.connect(path)
            mid=0
            def send(text,user=101):
                nonlocal mid
                mid+=1
                return bot.handle(db,user,mid,text,202)[0]
            for text in ['/start','Найти задание','30']:
                send(text)
            found=send('100')
            self.assertIn('№2',found)
            for i in [1,3,4]:
                self.assertNotIn(f'№{i}',found)
            send('Взять №2')
            send('Сдать работу')
            send('Когда заканчивается подписка?')
            self.assertIn('Только',send('/accept 2'))
            self.assertIn('Когда',send('/queue',202))
            send('/return 2',202)
            send('Сдать работу')
            send('Когда и сколько спишется за подписку?')
            db.close()
            db=bot.connect(path)
            self.assertIn('сколько',send('/queue',202))
            send('/accept 2',202)
            result=send('Мои результаты')
            self.assertIn('Принято работ — 1. Условная сумма — 150 ₽.',result)
            self.assertIn('Нет такой',send('/accept 2',202))
            db.close()
            db=bot.connect(path)
            self.assertEqual(send('Мои результаты'),result)
            db.close()

    def test_webhook(self):
        api=Mock(side_effect=[{'is_bot':True},{'url':'enabled'}])
        with self.assertRaises(app.Conflict):
            app.preflight('fake',api)
        self.assertEqual(api.call_count,2)

    def test_conflict(self):
        api=Mock(side_effect=[{'is_bot':True},{'url':''},HTTPError('',409,'',{},None)])
        with self.assertRaises(app.Conflict):
            app.poll('fake',202,None,lambda:False,api,Mock())
        self.assertEqual(api.call_args.kwargs['offset'],0)

    def test_incoming_only(self):
        api=Mock(side_effect=[{'is_bot':True},{'url':''},[
            {'update_id':5,'message':{'chat':{'type':'group'}}},
            {'update_id':6,'message':{'chat':{'type':'private','id':101},'text':'/start','message_id':7}}],
            True,KeyboardInterrupt()])
        db=bot.connect(':memory:')
        with self.assertRaises(KeyboardInterrupt):
            app.poll('fake',202,db,lambda:False,api,Mock())
        db.close()
        self.assertEqual([x.args[1] for x in api.call_args_list],
                         ['getMe','getWebhookInfo','getUpdates','sendMessage','getUpdates'])
        self.assertEqual(api.call_args_list[3].kwargs['chat_id'],101)
        self.assertEqual(api.call_args.kwargs['offset'],7)

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'lock'
            with app.acquire(path):
                self.assertIsNone(app.acquire(path))
            with app.acquire(path) as lock:
                self.assertFalse(lock.closed)
