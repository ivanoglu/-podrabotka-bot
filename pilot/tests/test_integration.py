from unittest import TestCase
from unittest.mock import Mock,patch,AsyncMock
from pathlib import Path
import tempfile
import json
import urllib.error
import subprocess
from app import sources,worker
from app.bridge import Bridge,command
from app.database import connect
from app.catalog import current,publish
from app.ranking import compatible,score
from app.handlers import handle
from app.routes import route
from app.search import parse
from app.subscriptions import grant,redeem,reward,refund,invite
from app.video import calculator
from app.models import Campaign
from tests.test_search import NOW,OWNER,SOURCE,item
from tests.fixtures import example

RSS=b"""<rss><channel><item><title>Video (&#1041;&#1102;&#1076;&#1078;&#1077;&#1090;: 12 500 &#8381;)</title>
<link>https://www.fl.ru/projects/34/sample.html</link>
<pubDate>Tue, 22 Dec 2026 13:24:52 GMT</pubDate></item></channel></rss>"""


def immediate(coro):
    try:
        coro.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError('unexpected suspension')


class Integration(TestCase):
    def setUp(self):
        self.b=Bridge(':memory:',OWNER)
        self.db=self.b.db
        self.i=0
        self.call=Mock()
        self.msg={'chat':{'type':'private','id':OWNER},'from':{'id':OWNER},'message_id':55}
        self.event('/search')

    def tearDown(self):
        self.b.close()

    def event(self,text,tap=False):
        self.i+=1
        if tap:
            data=dict(callback_query={'id':'ok','data':text,'message':self.msg,'from':self.msg['from']})
        else:
            data=dict(message=dict(self.msg,text=text))
        return self.b.dispatch(dict(update_id=120+self.i,**data),self.call)

    def send(self,s):
        self.i+=1
        return handle(self.db,OWNER,self.i,s,OWNER,NOW+self.i)

    def test_skip(self):
        for text in ('Пропустить','/menu','/search@ExampleTestBot',' /SEARCH ','🔥 Горячие задания','/hot'):
            self.event(text)
        self.event('/search')
        button=self.call.call_args.kwargs['reply_markup']['inline_keyboard'][1][0]
        self.assertEqual(button['text'],'Пропустить')
        self.event(button['callback_data'],True)
        self.assertEqual(self.call.call_args.args[0],'editMessageText')
        first=self.call.call_args.kwargs['reply_markup']['inline_keyboard'][0][0]
        self.assertEqual(first['callback_data'],'hot')
        self.event('hot',True)
        self.assertEqual(self.db.execute('select count(*) from usage').fetchone()[0],0)

    def test_resend(self):
        self.call.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            self.event('/menu')
        self.i-=1
        self.call.side_effect=None
        self.event('/menu')
        self.assertFalse(self.b.pending)
        self.assertIn('ПОДРАБОТКА',self.call.call_args.kwargs['text'])

    def test_old_edit(self):
        ex=urllib.error.HTTPError('',400,'',{},None)
        self.call.side_effect=[True,ex,True]
        self.event('menu',True)
        self.assertEqual(self.call.call_args.args[0],'sendMessage')
        ex.close()

    def test_demo(self):
        self.event('/demo')
        self.assertFalse(self.event('/help'))
        self.event('/search')
        self.assertTrue(self.event('/help'))
        self.assertTrue(self.event('/invite'))
        self.assertTrue(self.event('/delete'))
        self.assertFalse(self.event(''))

    def test_menu(self):
        for s in ('settings','custom','text:abc','text:333','set:filters','pick:filters:1',
                  'pick:skills:0','pick:available_minutes:2','delete','menu','/help','refs','refs:5',
                  'refs:10','hot','cats','cat:видео','compare','mobile','promo','video','calc',
                  'text:10','radar','watch','text:монтаж','route','premium','trial','stats','watch',
                  'text:видео','radar','drop:1','ask','text:непонятно','text:что я ещё не пробовал',
                  'text:500 рублей за два часа','route','/other','/code Bad','unknown'):
            self.assertTrue(self.send(s)[0])
            self.i+=10

    def test_card_actions(self):
        publish(self.db,SOURCE,[item(i) for i in range(10)],NOW)
        for s in ('hot','hot|5','budgets','open:1:1','save:1:1','similar:1:1','saved','result:1:1','hide:1:1'):
            self.assertTrue(self.send(s)[0])

    def test_control(self):
        self.send('/admin')
        self.send('adm:reports')
        for s in ('code test 3','gift 9000000001 3 abc','undo abc','weights 25 20 15 10 10 10 5 5','pause','resume'):
            key=self.send('/control '+s)[1]['inline_keyboard'][0][0]['callback_data']
            self.assertEqual(self.send(key)[0],'Готово.')
        self.assertIn('принят',self.send('/code test')[0])
        self.assertIn('устарела',self.send(key)[0])

    def test_referrals(self):
        handle(self.db,1,1,'/start ref_'+str(OWNER),OWNER,NOW)
        with self.db:
            invite(self.db,OWNER,OWNER)
            for i in (1,2):
                self.db.execute("insert into user_actions values(1,?,'save',1)",(i,))
            reward(self.db,1,NOW)
            reward(self.db,1,NOW)
            self.assertEqual(self.db.execute('select count(*) from payments').fetchone()[0],1)
            self.assertFalse(grant(self.db,1,'bad',0,1))
            self.assertFalse(refund(self.db,'bad',1))

    def test_scanner(self):
        from app.discovery import inspect
        self.assertIn('карантине',self.send('/suggest example.org')[0])
        self.assertNotIn('карантине',self.send('/suggest file:///etc')[0])
        publish(self.db,SOURCE,[dict(item(),title='UGC для example.com')],NOW)
        inspect(self.db,NOW+10)
        inspect(self.db,NOW+30)
        self.assertEqual(self.db.execute('select count(*) from source_candidates').fetchone()[0],2)
        self.assertIn('кампания',self.send('adm:scan')[0])
        self.assertIn('снимки',self.send('adm:daily')[0])
        key=self.send('adm:dailyon')[1]['inline_keyboard'][0][0]['callback_data']
        self.assertEqual(self.send(key)[0],'Готово.')

    def test_consent(self):
        publish(self.db,SOURCE,[item()],NOW)
        self.send('open:1:1')
        self.assertEqual(self.db.execute('select count(*) from user_actions').fetchone()[0],0)
        self.send('adapton')
        self.send('open:1:1')
        self.assertIn('категориям',self.send('hot')[0])
        self.send('adaptoff')
        self.assertEqual(self.db.execute('select count(*) from user_actions').fetchone()[0],0)

    def test_filters(self):
        for s in ('вакансии кроме fl.ru','с android на карту','в Беларуси 20 долларов','без опыта','без вложений fl.ru'):
            self.assertTrue(parse(s))
        j=dict(item(),expires=NOW+1,source=SOURCE)
        for q in ({'category':['ИИ']},{'source':'other'},{'filters':['Сегодня']},{'kind':'вакансия'},{'country':'other'}):
            self.assertFalse(compatible(j,q,NOW))
        with self.assertRaises(ValueError):
            score(j,{},NOW,[1])
        with self.assertRaises(ValueError):
            calculator(-1)
        self.assertEqual(route([dict(example()[0],minimum=99999),dict(example()[1],minutes=None)],{},0)[1],0)
        self.assertEqual(Campaign('a',100,200,2,'',()).participants,2)

    def test_source(self):
        ts=1797946000
        adapter=sources.SourceAdapter(SOURCE)
        with patch('app.sources.time.time',return_value=ts),patch('app.sources.asyncio.to_thread',new=AsyncMock(return_value=RSS)):
            self.assertTrue(immediate(adapter.health_check()))
            self.assertTrue(immediate(adapter.validate_opportunity(34)))
            self.assertEqual(immediate(sources.refresh(self.db,SOURCE)),1)
            self.assertEqual(immediate(sources.refresh(self.db,SOURCE)),'skip')
            self.assertEqual(next(current(self.db,ts))['amount'],1250000)
            for op in (adapter.fetch_terms,adapter.fetch_promotions):
                with self.assertRaises(NotImplementedError):
                    immediate(op())
        self.assertEqual(sources.parse(SOURCE,RSS,ts+864000),[])
        self.assertEqual(sources.parse(SOURCE,RSS.replace(b'Video',b'APK'),ts),[])
        self.assertEqual(sources.retry_delay('bad',0),600)

    def test_windows_transport(self):
        with patch('app.sources.subprocess.run') as run:
            run.return_value=subprocess.CompletedProcess([],0,RSS)
            self.assertEqual(sources.download(SOURCE),RSS)
            run.return_value=subprocess.CompletedProcess([],29,b'',b'300')
            with self.assertRaises(sources.Wait):
                sources.download(SOURCE)

    def test_worker(self):
        def gather(*tasks):
            for task in tasks:
                task.close()
            async def ready():
                return None
            return ready()
        with tempfile.TemporaryDirectory() as tmp,patch('app.worker.asyncio.gather',side_effect=gather):
            home=Path(tmp)
            immediate(worker.run(home,lambda p:p.open('wb'),True))
            self.assertTrue(list(home.glob('*.bak')))
            immediate(worker.run(home,lambda p:None,True))
