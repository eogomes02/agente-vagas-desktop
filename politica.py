"""Controles locais persistidos. Sem rede, credenciais ou IA."""
import datetime as dt, time
try:
    from zoneinfo import ZoneInfo
    FUSO=ZoneInfo('America/Sao_Paulo')
except (ImportError, KeyError):
    FUSO=dt.timezone(dt.timedelta(hours=-3))

def hora(ts=None):
    return dt.datetime.fromtimestamp(ts if ts is not None else time.time(),FUSO)

def janela(ts=None):
    # Operação contínua, inclusive domingos e madrugada.
    return True

def valor(db,k,padrao=0):
    r=db.execute("select v from controle where k=?",(k,)).fetchone()
    return r[0] if r else padrao

def gravar(db,k,v):
    db.execute("insert or replace into controle values(?,?)",(k,v))

def liberado(db):
    return janela() and float(valor(db,'proximo_envio'))<=time.time()

def intervalo(db):
    gravar(db,'proximo_envio',time.time()+60)

def bloqueado(db,site):
    return bool(db.execute('select 1 from bloqueios where site=? and ate>?',(site,time.time())).fetchone())

def evento(db,site,motivo):
    if bloqueado(db,site):return
    k='falhas_'+site
    if motivo=='ok':
        gravar(db,k,0)
        return
    if motivo not in ('403','429','autenticacao','verificacao'):
        n=int(valor(db,k))+1
        gravar(db,k,n)
        if n<3:return
        motivo='falhas'
    gravar(db,k,0)
    dia=hora().date().isoformat()
    repetiu=valor(db,'bloqueio_dia_'+site)==dia
    gravar(db,'bloqueio_dia_'+site,dia)
    gravar(db,'motivo_'+site,motivo)
    ate=time.time()+(10800 if repetiu else 3600)
    db.execute("insert or replace into bloqueios values(?,?)",(site,ate))
    import motor
    motor.status[site]=motivo+' • pausa até '+hora(ate).strftime('%H:%M')
    motor.log(db,site+' '+motor.status[site])
    import operacao
    operacao.aviso(db,motivo,site)

def sessao(db,site):
    if valor(db,'motivo_'+site)=='autenticacao':
        db.execute("delete from bloqueios where site=?",(site,))
        gravar(db,'motivo_'+site,'')
        db.execute('update agenda set proxima=0 where fonte=?',(site,))
        db.execute('''update navegacao set situacao='retomar',detalhe='Sessão confirmada'
            where site=? and situacao='autenticacao'
            and exists(select 1 from vagas v where v.id=navegacao.id and v.url=navegacao.url and v.estado='preparada')
            and not exists(select 1 from disparos d where d.id=navegacao.id)
            and not exists(select 1 from provas p where p.id=navegacao.id or p.url=navegacao.url)''',(site,))
        import motor
        motor.status[site]='Sessão confirmada'

