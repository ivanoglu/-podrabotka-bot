WEIGHTS=(25,20,15,10,10,10,5,5)


def duration(j):
    if not j.get('minutes'):
        return None
    return sum(j.get(k,0) for k in ('minutes','registration','training','report','transition'))


def rates(j):
    t=duration(j)
    if not t or t<1 or j.get('amount') is None or j.get('kind')=='вакансия':
        return None,None
    p=j['amount']
    nominal=60*p//t
    if not j.get('confirmed') or any(j.get(k) is None for k in ('fee','expense','approval_bp')) or j.get('samples',0)<30:
        return nominal,None
    return nominal,60*((p-j['fee'])*j['approval_bp']-10000*j['expense'])//(10000*t)


def compatible(j,q,now):
    if not j.get('confirmed') or j['expires']<=now or j.get('blocked') or q.get('country','RU')!='RU' or q.get('currency','RUB')!='RUB':
        return False
    if not q.get('investment_allowed') and j.get('expense')!=0:
        return False
    if q.get('kind','проект')!=j.get('kind','проект'):
        return False
    if q.get('category') and j['category'] not in q['category']:
        return False
    if q.get('source') and q['source']!=j['source'] or j['source'] in q.get('exclude',[]):
        return False
    if q.get('target_amount') and (j.get('amount') or 0)<100*q['target_amount']:
        return False
    if q.get('available_minutes') and (not duration(j) or duration(j)>q['available_minutes']):
        return False
    device=q.get('device','any')
    if device!='any' and not set(j.get('devices',[])).intersection(['android','ios'] if device=='phone' else [device]):
        return False
    return set(q.get('filters',[]))<=set(j.get('flags',[]))


def score(j,q,now,weights=WEIGHTS):
    if len(weights)!=8 or sum(weights)!=100 or min(weights)<0:
        raise ValueError('Веса')
    nominal,expected=rates(j)
    income=expected if expected is not None else nominal
    fit=100 if j['category'].lower() in [s.lower() for s in q.get('skills',[])] else 0
    values=[(income or 0)//1000,j.get('reliability',0),fit,
            j.get('approval_bp',0)//100 if j.get('samples',0)>=30 else 0,
            100-j.get('payout_hours',168)*100//168,100-(now-j['checked'])*100//2100,
            j.get('ease',0),100-j.get('minimum',100000)//1000]
    return sum(w*max(0,min(100,v)) for w,v in zip(weights,values))//100


def select(rows,q,now,weights=WEIGHTS):
    return sorted((j for j in rows if compatible(j,q,now)),
                  key=lambda j:(score(j,q,now,weights),j.get('published',0)),reverse=True)
