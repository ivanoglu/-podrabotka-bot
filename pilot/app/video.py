def calculator(cpm_kopecks):
    if not 0<cpm_kopecks<=10**9:
        raise ValueError('Ставка вне диапазона')
    return {views:views*cpm_kopecks//1000 for views in (10000,100000,500000,1000000,5000000)}


def promotion(j,now):
    return bool(j.get('confirmed') and j.get('promo_type')=='money' and
                j.get('conditions') and j.get('deadline',0)>now and j['expires']>now)


def change(db,job):
    prices=db.execute('select amount from price_history where job=? order by version desc limit 2',(job,)).fetchall()
    if len(prices)==2 and prices[1][0] and prices[0][0] is not None:
        return (prices[0][0]-prices[1][0])*100//prices[1][0]
