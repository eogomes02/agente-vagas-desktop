"""Fila de navegação. Nenhuma reserva autoriza envio por si só."""
import politica
import hashlib,json,re,secrets,time
from urllib.parse import urlsplit
import nucleo as n
import motor as m

HOSTS={'www.catho.com.br':'catho','www.infojobs.com.br':'infojobs'}
def site(url):
    if not isinstance(url,str) or re.search(r'[\\\s\x00-\x1f]',url):return ''
    try:u=urlsplit(url)
    except ValueError:return ''
    if u.scheme!='https' or u.netloc!=u.hostname:return ''
    if u.hostname=='www.linkedin.com':
        return 'linkedin' if re.fullmatch(r'/jobs/view/[0-9]+/?',u.path) and not u.query and not u.fragment else ''
    if u.hostname=='br.indeed.com':
        return 'indeed' if u.path=='/viewjob' and re.fullmatch(r'jk=[a-zA-Z0-9_-]{6,64}',u.query) and not u.fragment else ''
    if u.hostname and u.hostname.endswith('.gupy.io') and re.fullmatch(r'/jobs/\d+/?',u.path):return 'gupy'
    name=HOSTS.get(u.hostname)
    rx={'catho':r'/vagas/[^/]+/\d+/?','infojobs':r'/vaga-de-[^/]+__\d+\.aspx'}
    return name if name and re.fullmatch(rx[name],u.path) else ''

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS disparos(id INTEGER PRIMARY KEY, dia TEXT, nonce TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS navegacao(id INTEGER PRIMARY KEY,site TEXT,url TEXT,nonce TEXT UNIQUE,
       inicio REAL,ultimo REAL,situacao TEXT,etapa INTEGER DEFAULT 0,detalhe TEXT);
    CREATE TABLE IF NOT EXISTS historico_fluxo(id INTEGER,horario TEXT,situacao TEXT,detalhe TEXT);
    CREATE TABLE IF NOT EXISTS bloqueios(site TEXT PRIMARY KEY,ate REAL);
    """)

def valid(row):
    f=m.DATA/'gerados'/str(row['id'])
    try:
        v=json.loads((f/'versao.json').read_text('utf8'))
        return v['id']==row['id'] and v['url']==row['url'] and hashlib.sha256((f/'curriculo.pdf').read_bytes()).hexdigest()==v['sha256']['curriculo.pdf']
    except (OSError,KeyError,ValueError):return False

def record(db,i,state,detail):
    db.execute("insert into historico_fluxo values(?,?,?,?)",(i,n.agora(),state,detail))
    m.log(db,f'Waterfox #{i} {state} {detail}')

def impedimento(v,now):
    url=v['link'] or v['url']
    try:
        name=site(url)
        if not name or site(v['url'])!=name or urlsplit(url).path!=urlsplit(v['url']).path or urlsplit(url).hostname!=urlsplit(v['url']).hostname or (name=='indeed' and urlsplit(url).query!=urlsplit(v['url']).query):
            return 'Link externo exige abertura manual'
    except ValueError:return 'Link inválido'
    a=json.loads(v['analise'])
    if not n.local_elegivel(a) or a.get('bloqueio'):return 'Revisar requisitos ou localização'
    motivo=n.revisar_perfil(v['titulo'],v['descricao'])
    if motivo:return motivo
    if not valid(v):return 'Currículo ausente ou divergente'
    return ''

def identidade(v):
    host=urlsplit(v['url']).hostname or ''
    titulo=n.norm(v['titulo'])
    dados='\n'.join(n.norm(l) for l in v['descricao'].splitlines())
    empresa=re.search(r'(?m)^(?:empresa|empregador|contratante)\s*[:\-]\s*([^\n|;]+)',dados)
    partes=re.split(r'\s+(?:@|na empresa|empresa:|\||–|—|-)\s+',titulo,maxsplit=1)
    if len(partes)>1 and re.search(r'\b(?:rio de janeiro|remot[oa]|presencial|rj|hibrid[oa]|n1|jr|home office)\b',partes[1]):
        partes=partes[:1]
    nome=empresa[1] if empresa else host.split('.')[0] if host.endswith('.gupy.io') else partes[1] if len(partes)>1 else host
    if host=='www.infojobs.com.br' and 'empresa' in v.keys() and v['empresa']:nome=n.norm(v['empresa'])
    if host=='www.infojobs.com.br' and (nome==host or re.search(r'\b(?:confidencial|sigilosa|nao divulgada)\b',nome)):
        # O portal não identifica o empregador. A URL ainda protege contra reenvio.
        nome='infojobs-sem-empresa-'+urlsplit(v['url']).path

    normal=lambda s:re.sub('[^a-z0-9]','',s)
    # Na Gupy, os sufixos distinguem unidades e setores do mesmo empregador.
    cargo=titulo if host.endswith('.gupy.io') and '|' in titulo else partes[0]
    return normal(re.sub(r'\b(?:ltda|s\.?a\.?)$','',nome.strip())) or host,normal(cargo)

def historico_empresas(db):
    import cinco
    enviados=set()
    contagem={}
    for v in db.execute("""select v.url,v.titulo,v.descricao,o.empresa,d.dia,date(p.t,'unixepoch','-3 hours') as prova
          from vagas v left join origem o using(id) left join disparos d using(id) left join provas p using(id)
          where d.id is not null or p.id is not null or v.estado in ('enviada','incerto','ja_candidatado')"""):
        chave=identidade(v)
        enviados.add(chave)
        if (v['dia'] or v['prova'])==cinco.dia():contagem[chave[0]]=contagem.get(chave[0],0)+1
    return enviados,contagem

def repetida(v,historico):
    chave=identidade(v)
    return chave in historico[0] or historico[1].get(chave[0],0)>=2

def ordem_vaga(v):
    a=json.loads(v['analise'] or '{}')
    faixa=a.get('local_faixa') or 4
    d=n.norm(v['descricao'])
    util=bool(re.search(r'segunda(?:-feira)?\s+(?:a|ate)\s+sexta|2[ªa]?\s+a\s+6[ªa]?',d)) and not re.search(r'6\s*x\s*1|aos sabados|segunda a sabado',d)
    area=n.area_ampla(v['titulo']) or n.ordem_area(v['titulo'])<8
    return (faixa,not area,not util,-(v['publicada'] or 0),-v['nota'])

def dispatch(db,op,x):
    init(db)
    db.execute('BEGIN IMMEDIATE')
    try:
        now=time.time()
        if op=='/next':
            import cinco
            if cinco.somente_busca(db):return {}
            db.execute("insert or ignore into controle(k,v) values('inicio_ciclos',?)",(cinco.dia(),))
            for row in db.execute("select id,situacao from navegacao where situacao in ('reservada','em_formulario') and ultimo<?",(now-360,)).fetchall():
                db.execute("update navegacao set situacao='interrompida' where id=?",(row[0],))
                record(db,row[0],'interrompida','conferir antes de retomar')
            if not politica.liberado(db):return {}
            if db.execute("select 1 from navegacao where situacao in ('reservada','em_formulario')").fetchone():return {}
            # Retomar uma vez etapas de abertura da versão antiga, nunca um envio.
            db.execute('''update navegacao set situacao='retomar'
              where ((site='infojobs' and situacao='sem_formulario' and detalhe like 'Ação nativa necessária%')
                or (site='gupy' and (situacao='destino_externo' or (situacao='revisao' and detalhe like 'Gupy • dados adicionais pendentes%'))))
              and id in (select id from vagas where estado='preparada')
              and not exists(select 1 from historico_fluxo h where h.id=navegacao.id and h.situacao='retomada')
              and not exists(select 1 from disparos d where d.id=navegacao.id)
              and not exists(select 1 from provas p where p.id=navegacao.id or p.url=navegacao.url)''')
            rows=db.execute("""select v.*,o.empresa,o.link,o.vence,o.revista,o.publicada from vagas v left join origem o using(id)
              where estado='preparada' and not exists(select 1 from navegacao z where z.id=v.id and z.situacao!='retomar')
              and not exists(select 1 from disparos d where d.id=v.id)
              and not exists(select 1 from provas p where p.id=v.id or p.url=v.url)
              and (o.vence is null or o.vence=0 or o.vence>?) """,(now,)).fetchall()
            totais=cinco.por_site(db)
            cfg=n.config()
            etapa=cinco.etapa_automatica(db,totais,cfg)
            ordem={name:i for i,name in enumerate(cinco.ordem_sites(db))
                   if (etapa is None or etapa==name) and cinco.automatico(name,cfg) and not cinco.fechado(totais[name])
                   and not db.execute('select 1 from bloqueios where site=? and ate>?',(name,now)).fetchone()}
            rows=[v for v in rows if site(v['link'] or v['url']) in ordem]
            rows.sort(key=lambda v:(ordem[site(v['link'] or v['url'])],ordem_vaga(v),-v['id']))
            historico=historico_empresas(db)
            for v in rows:
                if repetida(v,historico):continue
                url=v['link'] or v['url']
                name=site(url)
                if impedimento(v,now):continue
                nonce=secrets.token_urlsafe(24)
                resumed=db.execute("update navegacao set nonce=?,inicio=?,ultimo=?,situacao='reservada',etapa=0,detalhe='' where id=? and site=? and url=? and situacao='retomar'",(nonce,now,now,v['id'],name,url)).rowcount
                if resumed:record(db,v['id'],'retomada',name)
                else:db.execute("insert into navegacao values(?,?,?,?,?,?,'reservada',0,'')",(v['id'],name,url,nonce,now,now))
                db.execute("insert or replace into controle(k,v) values('lote_atual',?)",(cinco.dia()+'|'+name,))
                record(db,v['id'],'reservada',name)
                return dict(id=v['id'],url=url,site=name,nonce=nonce,titulo=v['titulo'],envio_automatico=True)
            return {}
        if x.get('status')=='login_concluido':
            row=db.execute("""select z.* from navegacao z join vagas v using(id)
                where z.nonce=? and z.situacao='autenticacao' and v.estado='preparada'
                and z.url=v.url and z.site in ('gupy','infojobs','catho')
                and not exists(select 1 from disparos d where d.id=z.id)
                and not exists(select 1 from provas p where p.id=z.id or p.url=z.url)""",(x['nonce'],)).fetchone()
            if not row:raise ValueError('Retomada inválida')
            db.execute("update navegacao set situacao='retomar' where id=?",(row['id'],))
            politica.sessao(db,row['site'])
            record(db,row['id'],'login_concluido',row['site'])
            return {'ok':True}
        row=db.execute("select * from navegacao where nonce=? and situacao in ('reservada','em_formulario')",(x['nonce'],)).fetchone()
        if not row:raise ValueError('reserva encerrada')
        status=x['status']
        if status not in ('em_formulario','revisao','autenticacao','verificacao','expirada','sem_formulario','ja_candidatado','erro','destino_externo','incerto','enviada'):raise ValueError('estado')
        i=row['id']
        detail=str(x.get('detail',''))[:240]
        if status=='enviada' and not db.execute('select 1 from provas where id=?',(i,)).fetchone():raise ValueError('sem prova')
        if status in ('verificacao','autenticacao'):
            politica.evento(db,row['site'],status)
        elif status in ('erro','sem_formulario','incerto'):
            politica.evento(db,row['site'],status)
        elif status in ('enviada','ja_candidatado','revisao'):
            politica.evento(db,row['site'],'ok')
        if status in ('incerto','ja_candidatado','expirada'):
            db.execute("update vagas set estado=?,atualizada=? where id=? and estado='preparada'",(status,n.agora(),i))
        db.execute("update navegacao set ultimo=?,situacao=?,etapa=etapa+?,detalhe=? where id=?",(now,status,int(status=='em_formulario'),detail,i))
        record(db,i,status,detail)
        return {'ok':True}
    except Exception:
        db.rollback()
        raise
    finally:
        db.commit()


