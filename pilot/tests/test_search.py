from pathlib import Path
import tempfile
import unittest
import json
import time
from unittest.mock import Mock,patch
from app.database import backup,connect
from app.handlers import handle
from app.catalog import current,publish,valid
from app.sources import parse as feed,refresh,retry_delay
from app.search import parse
from app.ranking import compatible,rates,score
from app.routes import route
from app.notifications import enqueue,deliver,allowed
from app.subscriptions import grant,refund,quota
from app.video import calculator,promotion,change
from app.bridge import Bridge
from tests.fixtures import example

OWNER=9000000001
NOW=36000
SOURCE='www.fl.ru'


def item(i=1):
    return dict(url=f'https://www.fl.ru/projects/{i}/sample.html',title='Монтаж видео',kind='проект',
                category='монтаж',published=NOW,amount=15000,minutes=30,expense=0,devices=['ios'],confirmed=True)


class Search(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'test.sqlite'
        self.db=connect(self.path)
        self.mid=0
        self.send('/start')

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def send(self,s,uid=OWNER,now=NOW):
        self.mid+=1
        return handle(self.db,uid,self.mid,s,OWNER,now)

    def one(self,sql):
        return self.db.execute(sql).fetchone()[0]

    def seed(self):
        publish(self.db,SOURCE,[item()],NOW)
        return next(current(self.db,NOW))

    def test_registration(self):
        self.assertIn('помощник',self.send('/start')[0])
    def test_repeat(self):
        self.send('/start')
        self.assertEqual(self.one('select count(*) from users'),1)
    def test_saved(self):
        self.send('pick:device:1')
        self.db.close()
        self.db=connect(self.path)
        self.assertEqual(json.loads(self.one('select profile from users'))['device'],'ios')
    def test_change(self):
        self.send('pick:device:0')
        self.send('pick:device:1')
        self.assertIn('ios',self.one('select profile from users'))
    def test_device(self):
        self.assertFalse(compatible(self.seed(),{'device':'android'},NOW))
    def test_minutes(self):
        self.assertFalse(compatible(self.seed(),{'available_minutes':20},NOW))
    def test_money(self):
        self.assertFalse(compatible(self.seed(),{'target_amount':151},NOW))
    def test_no_cost(self):
        j=self.seed()
        j.pop('expense')
        self.assertFalse(compatible(j,{},NOW))
    def test_expired(self):
        self.seed()
        self.assertFalse(list(current(self.db,NOW+2100)))
    def test_same(self):
        self.seed()
        self.seed()
        self.assertEqual(self.one('select count(*) from price_history'),1)
    def test_price(self):
        self.seed()
        publish(self.db,SOURCE,[dict(item(),amount=22500)],NOW+1)
        self.assertEqual(change(self.db,1),50)
        self.assertIn('устарела',self.send('open:1:1')[0])
    def test_promo(self):
        j=dict(self.seed(),promo_type='money',deadline=NOW+1,conditions='test')
        self.assertTrue(promotion(j,NOW))
        self.assertFalse(promotion(dict(j,promo_type='points'),NOW))
    def test_offline(self):
        self.seed()
        # AsyncMock completes immediately, without a Windows loopback socket.
        with patch('app.sources.time.time',return_value=NOW+1300),patch('app.sources.SourceAdapter.fetch_opportunities',side_effect=TimeoutError()):
            with self.assertRaises(StopIteration) as done:
                refresh(self.db,SOURCE).send(None)
            self.assertEqual(done.exception.value,'TimeoutError')
        self.assertFalse(list(current(self.db,NOW+1300)))
    def queue(self):
        self.seed()
        self.send('trial')
        self.send('pick:schedule:4')
        self.send('watch')
        self.send('text:монтаж')
        enqueue(self.db,NOW)
    def test_network(self):
        self.queue()
        deliver(self.db,NOW,lambda j:True,Mock(side_effect=OSError()))
        self.assertEqual(self.one('select status from notification_queue'),'pending')
    def test_restart_simulated(self):
        self.queue()
        self.db.close()
        self.db=connect(self.path)
        self.assertEqual(self.one('select status from notification_queue'),'pending')
    def test_no_duplicates(self):
        self.queue()
        out=Mock()
        for _ in range(2):
            enqueue(self.db,NOW)
            deliver(self.db,NOW,lambda j:True,out)
        self.assertEqual(out.call_count,1)
    def test_quiet(self):
        self.assertFalse(allowed('Сразу',0))
    def test_blocked(self):
        self.queue()
        deliver(self.db,NOW,lambda j:True,Mock(side_effect=PermissionError()))
        self.assertEqual(self.one('select status from notification_queue'),'blocked')
    def test_trial(self):
        self.send('trial')
        self.assertEqual(self.one('select premium from users'),NOW+3*86400)
    def test_end(self):
        self.send('trial')
        self.assertIn('Без оплаты',self.send('premium',now=NOW+3*86400)[0])
    def test_idempotent(self):
        self.assertTrue(grant(self.db,OWNER,'t',7,NOW))
        self.assertFalse(grant(self.db,OWNER,'t',7,NOW))
        self.assertTrue(refund(self.db,'t',NOW))
        self.assertFalse(refund(self.db,'t',NOW))
    def test_admin(self):
        self.assertIn('владелец',self.send('/admin',88)[0])
        self.assertIn('владелец',self.send('adm:pause',88)[0])
    def test_link(self):
        for url in ('https://www.fl.ru@localhost/projects/1/test.html','http://www.fl.ru/projects/1/test.html','https://www.fl.ru/projects/1/test.html?url=x'):
            self.assertFalse(valid(SOURCE,url))
    def test_invalid(self):
        with self.assertRaises(ValueError):
            feed(SOURCE,b'<!DOCTYPE xml>',NOW)
    def test_empty(self):
        self.assertIn('нет',self.send('find')[0])
    def test_short(self):
        self.assertEqual(route(example(),dict(target_amount=600),0)[2],10000)
    def test_route(self):
        self.assertEqual(route(example(),dict(target_amount=500),0)[:3],(115,50000,0))
    def test_backup(self):
        path=backup(self.db,self.temp.name,1)
        restored=connect(path)
        self.assertEqual(restored.execute('select uid from users').fetchone()[0],OWNER)
        restored.close()
    def test_no_ai(self):
        self.assertEqual(parse('40 минут, хотя бы 150 рублей с айфона без вложений'),
                         dict(target_amount=150,available_minutes=40,device='ios',investment_allowed=False,currency='RUB',country='RU'))
    def test_big(self):
        self.assertEqual(self.one('select uid from users'),OWNER)
    def test_calc(self):
        self.assertEqual([calculator(n*100)[1000000] for n in (5,20,50)],[500000,2000000,5000000])
    def test_rates(self):
        j=dict(self.seed(),fee=1000,approval_bp=8000,samples=30)
        self.assertEqual(rates(j),(30000,22400))
        self.assertTrue(0<=score(j,{},NOW)<=100)
    def test_user_flow(self):
        self.seed()
        self.assertIn('Найдено',self.send('text:150 ₽ за 30 минут')[0])
        self.assertIn('Монтаж',self.send('open:1:1')[0])
        for cmd in ('save','report','result0','result4'):
            self.send(cmd+':1:1')
        self.assertIn('Получено · 1',self.send('stats')[0])
        self.assertEqual(self.one('select count(*) from complaints'),1)
        self.send('erase')
        self.assertEqual(self.one('select count(*) from favorites'),0)
    def test_limit(self):
        self.assertEqual([quota(self.db,OWNER,NOW,'ai') for i in range(4)],[True,True,True,False])
    def test_confirmation(self):
        self.seed()
        button=self.send('adm:block www.fl.ru')[1]['inline_keyboard'][0][0]['callback_data']
        self.assertTrue(list(current(self.db,NOW)))
        self.send(button)
        self.assertFalse(list(current(self.db,NOW)))
    def test_telegram(self):
        b=Bridge(':memory:',OWNER)
        call=Mock()
        msg={'chat':{'type':'private','id':OWNER},'from':{'id':OWNER},'text':'/start','message_id':9}
        self.assertTrue(b.dispatch(dict(update_id=88,message=msg),call))
        self.assertEqual(call.call_args.args[0],'sendMessage')
        self.assertTrue(b.dispatch(dict(update_id=89,callback_query={'id':'p','from':msg['from'],'message':msg,'data':'menu'}),call))
        self.assertEqual(call.call_args.args[0],'editMessageText')
        msg['from']={'id':10}
        self.assertFalse(b.dispatch(dict(update_id=90,message=msg),call))
        b.close()
    def test_retry(self):
        self.assertEqual(retry_delay('321',0),321)
    def test_load(self):
        publish(self.db,SOURCE,[item(i) for i in range(110)],NOW)
        times=[]
        for i in range(100):
            t=time.perf_counter()
            self.send('hot',now=NOW+i)
            times.append(time.perf_counter()-t)
        print('p95 ms',round(sorted(times)[94]*1000,2))
        self.assertLess(sorted(times)[94],2)
