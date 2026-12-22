import asyncio
from email.utils import parsedate_to_datetime
import html
import os
import re
import subprocess
import time
import urllib.request
import urllib.error
from xml.etree import ElementTree as ET
from .catalog import BAD, CONTACT, valid, category, publish

FEEDS={'www.fl.ru':'https://www.fl.ru/rss/all.xml',
       'career.habr.com':'https://career.habr.com/vacancies/rss?page=1&per_page=25'}
LIMIT=2_000_000


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class Wait(Exception):
    pass


def retry_delay(value, now):
    if str(value).isdigit():
        return int(value)
    try:
        return max(0,int(parsedate_to_datetime(value).timestamp()-now))
    except (ValueError,TypeError,OverflowError):
        return 600


def download(source):
    url=FEEDS[source]
    if os.name=='nt':
        # Windows chain validation also resolves intermediate certificates.
        script="""$ErrorActionPreference='Stop'
$r=[Net.HttpWebRequest]::Create($env:PILOT_RSS)
$r.AllowAutoRedirect=$false
$r.Timeout=20000
$r.ReadWriteTimeout=10000
$r.UserAgent='PodrabotkaReader/1.0'
try {$res=$r.GetResponse()} catch [Net.WebException] {
 if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 429) {
 [Console]::Error.Write($_.Exception.Response.Headers['Retry-After'])
 exit 29 }
 exit 1 }
if ([int]$res.StatusCode -ne 200) { exit 1 }
$s=$res.GetResponseStream()
$b=New-Object byte[] 16384
$o=[Console]::OpenStandardOutput()
$total=0
while (($n=$s.Read($b,0,$b.Length)) -gt 0) {
 $total+=$n
 if ($total -gt 2000000) {exit 2}
 $o.Write($b,0,$n)
}"""
        result=subprocess.run([os.path.join(os.environ['SystemRoot'],'System32','WindowsPowerShell','v1.0','powershell.exe'),
            '-NoProfile','-NonInteractive','-Command',script],env=dict(os.environ,PILOT_RSS=url),
            capture_output=True,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode==29:
            raise Wait(retry_delay(result.stderr.decode('ascii','ignore'),time.time()))
        result.check_returncode()
        return result.stdout
    try:
        with urllib.request.build_opener(NoRedirect).open(url,timeout=20) as r:
            return r.read(LIMIT+1)
    except urllib.error.HTTPError as ex:
        if ex.code==429:
            raise Wait(retry_delay(ex.headers.get('Retry-After'),time.time())) from None
        raise


def parse(source,raw,now):
    if len(raw)>LIMIT or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper() or b'\0' in raw:
        raise ValueError('Недопустимый XML')
    entries=[]
    for item in ET.fromstring(raw).findall('./channel/item')[:150]:
        url=item.findtext('link') or ''
        title=' '.join(html.unescape(item.findtext('title') or '').split())
        detail=html.unescape(item.findtext('description') or '')
        if not valid(source,url) or not 3<=len(title)<=230 or BAD.search(title+' '+detail) or CONTACT.search(title):
            continue
        try:
            ts=int(parsedate_to_datetime(item.findtext('pubDate')).timestamp())
        except (ValueError,TypeError,OverflowError,AttributeError):
            continue
        if not -300<=now-ts<=7*86400:
            continue
        vacancy=source=='career.habr.com'
        price=re.search(r'\(Бюджет:\s*([\d ]+)\s*₽\)',title,re.I)
        data=dict(url=url,title=title,category=category(title),published=ts,
                  kind='вакансия' if vacancy else 'проект',confirmed=False)
        if price and not vacancy:
            data.update(amount=int(price[1].replace(' ',''))*100,pay_type='бюджет заказчика')
        entries.append(data)
    return entries


class SourceAdapter:
    def __init__(self,source):
        self.source=source
        self.entries=[]

    async def health_check(self):
        return bool(await self.fetch_opportunities())

    async def normalize(self,raw_data):
        return parse(self.source,raw_data,int(time.time()))

    async def fetch_opportunities(self):
        self.entries=await self.normalize(await asyncio.to_thread(download,self.source))
        return self.entries

    async def fetch_promotions(self):
        raise NotImplementedError('Нет ленты акций')

    async def fetch_terms(self):
        raise NotImplementedError('Только ручная проверка')

    async def validate_opportunity(self,external_id):
        return any(valid(self.source,e['url'])[1]==str(external_id) for e in await self.fetch_opportunities())


async def refresh(db,source):
    row=db.execute('select * from sources where id=?',(source,)).fetchone()
    if row['status']=='blocked' or row['retry']>time.time():
        return 'skip'
    try:
        items=await SourceAdapter(source).fetch_opportunities()
        publish(db,source,items,int(time.time()))
        return len(items)
    except Exception as exc:
        now=int(time.time())
        delay=max(120*2**min(6,row['failures']),exc.args[0] if isinstance(exc,Wait) else 0)
        error=type(exc).__name__
        with db:
            db.execute('update sources set error=?,retry=?,failures=failures+1 where id=?',(error,now+delay,source))
            db.execute('insert into source_checks values(?,?,?,0)',(source,now,error))
        return error
