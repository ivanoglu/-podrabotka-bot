DAY=86400
PLANS={7:9900,30:29900,90:74900,365:249000}


def grant(db,uid,event,days,now,kind='test'):
    if not 1<=days<=365 or kind not in ('trial','test','gift','promo','referral'):
        return False
    row=db.execute('select premium,trial from users where uid=?',(uid,)).fetchone()
    if not row or kind=='trial' and row['trial']:
        return False
    end=max(now,row['premium'])+days*DAY
    if not db.execute('insert or ignore into payments values(?,?,?,?,?,?,?)',
                      (event,uid,days,now,kind,row['premium'],end)).rowcount:
        return False
    db.execute('update users set premium=?,trial=max(trial,?) where uid=?',(end,int(kind=='trial'),uid))
    return True


def refund(db,event,now):
    row=db.execute('select * from payments where event=?',(event,)).fetchone()
    if not row or row['days']<=0:
        return False
    uid=row['uid']
    current=db.execute('select premium from users where uid=?',(uid,)).fetchone()[0]
    if current!=row['until_ts']:
        return False
    if not db.execute('insert or ignore into payments values(?,?,?,?,?,?,?)',
                      ('refund:'+event,uid,-row['days'],now,'refund',current,row['before'])).rowcount:
        return False
    db.execute('update users set premium=? where uid=?',(row['before'],uid))
    return True


def redeem(db,uid,code,now):
    row=db.execute('select days from codes where code=? and used=0',(code,)).fetchone()
    if row and grant(db,uid,'promo:'+code,row[0],now,'promo'):
        db.execute('update codes set used=1 where code=?',(code,))
        return True
    return False


def quota(db,uid,now,kind):
    premium=db.execute('select premium from users where uid=?',(uid,)).fetchone()[0]>now
    n=db.execute("""insert into usage values(?,?,?,1) on conflict(uid,day,kind)
                  do update set n=n+1 returning n""",(uid,(now+10800)//DAY,kind)).fetchone()[0]
    return n<=3 or premium and (kind!='ai' or n<=50)


def invite(db,uid,inviter):
    if uid!=inviter and db.execute('select 1 from users where uid=?',(inviter,)).fetchone():
        db.execute('insert or ignore into referrals(uid,inviter) values(?,?)',(uid,inviter))


def reward(db,uid,now):
    if db.execute('select count(*) from favorites where uid=?',(uid,)).fetchone()[0]<2:
        return
    row=db.execute('update referrals set awarded=1 where uid=? and awarded=0 returning inviter',(uid,)).fetchone()
    if row:
        grant(db,row[0],'invite:'+str(uid),1,now,'referral')
