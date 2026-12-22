import time,urllib.error
import motor as m

def aberta(url):
    if not url.startswith('https://himalayas.app/companies/'):raise ValueError('Origem inválida')
    try:
        x=m.get(url.replace('.app/','.app/jobs/api/',1))['job']
    except urllib.error.HTTPError as e:
        if e.code in (404,410):return False
        raise
    if x['guid']!=url:raise ValueError('Identificador divergente')
    return x['expiryDate']>time.time()

def monitor():
    db=m.n.banco(m.DATA)
    retry={}
    while not m.stop.wait(5):
        if not m.run.is_set():continue
        row=None
        try:
            now=time.time()
            rows=db.execute("""SELECT id,url FROM vagas JOIN origem USING(id) WHERE fonte='Himalayas'
            AND estado IN ('elegivel','preparada') AND coalesce(revista,0)<? ORDER BY estado='preparada' DESC,revista""",(now-86400,))
            row=next((r for r in rows if retry.get(r['id'],0)<=now),None)
            if not row:
                m.stop.wait(30)
                continue
            ok=aberta(row['url'])
            retry.pop(row["id"],None)
            db.execute("update origem set revista=? where id=?",(time.time(),row['id']))
            if not ok:
                db.execute("update vagas set estado='expirada' where id=? and estado in ('elegivel','preparada')",(row['id'],))
            m.log(db,f"#{row['id']} • "+('aberta na API Himalayas' if ok else 'retirada da API Himalayas'))
        except Exception as e:
            if row is None or getattr(e,'code',None) in (403,429):
                m.log(db,'Consulta de validade suspensa • '+str(e)[:80])
                m.stop.wait(3600)
            else:
                retry[row['id']]=time.time()+3600
                m.log(db,f"#{row['id']} • Nova consulta em 1 h • "+str(e)[:80])


