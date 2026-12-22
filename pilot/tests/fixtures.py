def example():
    return [dict(url=str(i),minutes=t,amount=p*100,fee=0,expense=0,minimum=0,payout_hours=0,
                 expires=999999,source='fixture',confirmed=True)
            for i,(t,p) in enumerate([(25,150),(20,80),(30,120),(25,100),(15,50)])]
