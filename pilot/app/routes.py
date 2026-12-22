from .ranking import compatible,duration


def route(rows,q,now):
    budget=min(q.get('available_minutes',120),1440)
    target=100*q.get('target_amount',0)
    states={0:(0,[])}
    seen=set()
    for j in rows:
        if j['url'] in seen or not j.get('confirmed') or j.get('limit',1)<1:
            continue
        if not compatible(j,dict(q,target_amount=0,kind='проект'),now):
            continue
        t=duration(j)
        if not t or t<1 or any(j.get(k) is None for k in ('amount','fee','expense','minimum','payout_hours')):
            continue
        net=j['amount']-j['fee']-j['expense']
        if net<=0 or net<j['minimum'] or 'Сегодня' in q.get('filters',[]) and j['payout_hours']*60+budget>1440-((now//60+180)%1440):
            continue
        seen.add(j['url'])
        for spent,(value,plan) in list(states.items()):
            if spent+t<=budget and states.get(spent+t,(-1,))[0]<value+net:
                states[spent+t]=(value+net,plan+[j])
    best=min(states,key=lambda t:(max(0,target-states[t][0]),t,-states[t][0]) if target else (-states[t][0],t))
    total,plan=states[best]
    return best,total,max(0,target-total),plan
