def stats(db,uid,now):
    lines=['Самоотчёты за 7 дней. Последний статус каждой работы.']
    for state in ('Выполнено','На проверке','Одобрено','Доступно к выводу','Получено','Отказ'):
        n=db.execute('select count(*) from task_results where uid=? and status=? and ts>=?',(uid,state,now-604800)).fetchone()[0]
        lines.append(f'{state} · {n}')
    lines.append('Подтверждённых выплат нет. Для прогноза доходности данных недостаточно.')
    return '\n'.join(lines)


def intervals(db,now):
    rows=db.execute("""select ((ts/3600+3)%24) h,count(*) n,count(distinct ts/86400) days
                       from opportunity_versions where version=1 and ts>=? group by h
                       having days>=14 and n>=30 order by n desc limit 3""",(now-28*86400,)).fetchall()
    return [(r['h'],r['n']) for r in rows]
