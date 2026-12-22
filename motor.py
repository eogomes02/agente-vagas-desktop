import json, time, threading, urllib.request, urllib.parse, html, re, hashlib, sqlite3
from pathlib import Path
import nucleo as n, robo, ia

ROOT=n.PASTA
DATA=ROOT/'dados'
stop=threading.Event()
run=threading.Event()
run.set()
status={site:'Waterfox • sessão desconhecida' for site in robo.SITES}
status.update(linkedin='Candidatura nativa • sessão desconhecida',indeed='Candidatura nativa • sessão desconhecida')
last_ping=0
def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS origem(id INTEGER PRIMARY KEY,fonte,empresa,publicada,vence,link,revista DEFAULT 0,tentativas DEFAULT 0);
    CREATE TABLE IF NOT EXISTS preenchimentos(id INTEGER,t TEXT,respostas TEXT,cv TEXT,hash TEXT);
    CREATE TABLE IF NOT EXISTS evento(t,info);
    CREATE TABLE IF NOT EXISTS provas(id INTEGER PRIMARY KEY,t,url,arquivo,sha256,cv,respostas);
    CREATE TABLE IF NOT EXISTS agenda(fonte PRIMARY KEY,proxima,resultado);
    CREATE TABLE IF NOT EXISTS controle(k PRIMARY KEY,v);
    UPDATE vagas SET estado='incerto' WHERE estado IN ('preenchendo','envio_pendente');
    """)
    if not db.execute("SELECT 1 FROM controle WHERE k='v4' ").fetchone():
        db.execute("UPDATE vagas SET estado='nova' WHERE estado='analisada'")
        db.execute("INSERT INTO controle VALUES('v4',1)")
    for v in db.execute("SELECT * FROM vagas JOIN origem USING(id) WHERE estado='preparada'").fetchall():
        a=json.loads(v['analise'])
        pending=review(v,a)
        if pending:
            a['motivos']+=pending
            db.execute("UPDATE vagas SET estado='aguardando_resposta',analise=? WHERE id=?",(json.dumps(a),v['id']))
    if db.execute("SELECT 1 FROM controle WHERE k='pausa' AND v=1").fetchone(): run.clear()

def log(db,msg):
    import operacao
    texto=str(msg)
    site=next((s for s in ('catho','infojobs','gupy','indeed','linkedin') if s in texto.lower()),'local')
    match=re.search(r'#(\d+)',texto)
    vaga=int(match[1]) if match else 0
    etapa=next((s for s in ('comprovante','reservada','erro','incerto','revisao','autenticacao','verificacao','enviada','analisada','descartada','retomar','pausar','iniciado','novas','processadas','interrompida') if s in texto.lower()),'rotina')
    operacao.registro(DATA,'evento',site,etapa,vaga)
    msg=site+' • '+etapa+(' #'+str(vaga) if vaga else '')
    db.execute("INSERT INTO evento VALUES(?,?)",(n.agora(),str(msg)[:260]))
    db.execute("DELETE FROM evento WHERE rowid<(SELECT max(rowid)-1000 FROM evento)")

def catho(db,vid,path):
    raw=path.read_bytes()
    j=json.loads(raw)
    row=db.execute('SELECT url FROM vagas WHERE id=?',(vid,)).fetchone()
    if not row or row[0]!=j['url'] or not re.fullmatch(r'https://www\.catho\.com\.br/vagas/[^/]+/\d+/?',row[0]):return False
    if not any(x.get('tag')=='BUTTON' and x.get('texto','').strip()=='CV enviado!' for x in j['elementos']):return False
    db.execute("INSERT OR IGNORE INTO provas VALUES(?,?,?,?,?,?,?)",(vid,path.stat().st_mtime,row[0],str(path),hashlib.sha256(raw).hexdigest(),None,None))
    return True

def get(url):
    with urllib.request.urlopen(url,timeout=18) as r:
        return json.loads(r.read(12000000))

def plain(s):
    s=html.unescape(s)
    s=re.sub(r'</(?:p|li|div|h\d)>|<br\s*/?>','\n',s,flags=re.I)
    return n.limpar_descricao(html.unescape(re.sub('<[^>]+>',' ',s)))

def himalayas(page=1):
    for q in ['suporte','administrativo','atendimento','help desk','backoffice','assistente virtual','data entry']:
        if stop.is_set() or not run.is_set():return
        url='https://himalayas.app/jobs/api/search?country=BR&q='+urllib.parse.quote(q)
        if page>1:url+='&page='+str(page)
        for x in get(url)['jobs']:
            loc=x['locationRestrictions']
            if loc and not set(loc)&{'Brazil','Brasil','Worldwide','Latin America'}:continue
            if x['timezoneRestrictions'] and '-3' not in map(str,x['timezoneRestrictions']):continue
            if x['expiryDate']<=time.time():continue
            pay=f"R$ {x['minSalary']}" if x.get('currency')=='BRL' and x.get('salaryPeriod')=='monthly' else ''
            yield x['guid'],x['title'],'100% remoto • Brasil\n'+pay+'\n'+plain(x['description']),x['companyName'],x['pubDate'],x['expiryDate'],x['applicationLink']
        if stop.wait(3):return

def greenhouse(board):
    import datetime
    for x in get('https://boards-api.greenhouse.io/v1/boards/'+board+'/jobs?content=true')['jobs']:
        loc=x['location']['name']
        if not re.search('brasil|brazil|worldwide|latin america|latam',loc,re.I):continue
        remote='Remote\n' if re.search('remote|home based|remoto',loc,re.I) else ''
        dt=x.get('first_published')
        yield x['absolute_url'],x['title'],remote+loc+'\n'+plain(x['content']),board,datetime.datetime.fromisoformat(dt).timestamp() if dt else 0,0,x['absolute_url']

def collect(db,name,source):
    count=0
    cfg=n.config()
    for url,title,desc,company,pub,exp,link in source():
        if not run.is_set() or stop.is_set():break
        if not all(s.startswith('https://') for s in (url,link)):continue
        if not any(robo.norm(w) in robo.norm(title) for w in cfg['titulo_precisa_ter']+['support','operações administrativas','customer care','cadastro','assistente de relacionamento']):continue
        if re.search(r'log[ií]stic|moto\b|cnh|18\+',title,re.I):continue
        db.execute('BEGIN IMMEDIATE')
        try:
            vid=n.adicionar(db,url,title,desc[:30000])
            if vid:
                db.execute("INSERT INTO origem(id,fonte,empresa,publicada,vence,link) VALUES(?,?,?,?,?,?)",(vid,name,company,pub,exp,link))
                count+=1
            db.commit()
        except Exception:
            db.rollback()
            raise
    return f'{count} novas'

def schedule(name,source):
    db=n.banco(DATA)
    while not stop.wait(1):
        if not run.is_set():continue
        row=db.execute('SELECT * FROM agenda WHERE fonte=?',(name,)).fetchone()
        if row and row['proxima']>time.time():
            status[name]=row['resultado']
            stop.wait(30)
            continue
        status[name]='Buscando'
        delay=14400
        try:
            result=collect(db,name,source)
            if name=='Himalayas' and run.is_set() and not stop.is_set():
                page=db.execute("SELECT v FROM controle WHERE k='pagina'").fetchone()
                page=page[0] if page else 2
                result+=' • página '+str(page)+' • '+collect(db,name,lambda:himalayas(page))
                db.execute("INSERT OR REPLACE INTO controle VALUES('pagina',?)",(2 if page>=5 else page+1,))

        except urllib.error.HTTPError as e:
            result='Pausada • HTTP '+str(e.code)
            delay=max(delay,int(e.headers.get('Retry-After','0')) if e.headers.get('Retry-After','').isdigit() else 0)
        except Exception as e:result='Falha • '+str(e)[:90]
        status[name]=n.agora()+' • '+result
        log(db,name+' '+result)
        db.execute('INSERT OR REPLACE INTO agenda VALUES(?,?,?)',(name,time.time()+delay,status[name]))

def review(v,a):
    text=robo.norm(v['titulo']+' '+v['descricao'])
    motivo_perfil=n.revisar_perfil(v["titulo"],v["descricao"])
    doubts=[motivo_perfil] if motivo_perfil else []
    if v['descricao'].startswith('100% remoto • Brasil') and not re.search(r'\b(remot[oa]|home[ -]?office|teletrabalho|work from home|remote)\b',robo.norm(v['titulo']+' '+' '.join(v['descricao'].splitlines()[1:]))):
        doubts.append('trabalho remoto indicado só pela fonte, conferir modalidade com a empresa')
    if re.search(r'computador proprio|equipamento proprio|notebook proprio|internet de pelo menos|requisitos de equipamento|encontros? presenciais',text):
        doubts.append('conferir exigências de equipamento ou encontros presenciais')
    if re.search(r'\b(pcd|pcds|afirmativa|exclusiv[ao]|deficiencia|senior|n2|pleno|bilingue|aprendiz)\b',robo.norm(v['titulo'])):doubts.append('nível ou público específico')
    for line in v['descricao'].splitlines():
        l=robo.norm(line)
        if re.search('diferencial|desejavel|nice to have|preferred',l):continue
        l=re.sub(r'\b(?:parceria com open english|vale[ -]transporte\s*[-–:]?\s*auxilio para o deslocamento diario entre residencia e local de trabalho)\b','',l)
        l=re.sub(r'\bcurso tecnico em ti ou graduacao em andamento em areas relacionadas a ti\b','',l)

        if a.get('local_faixa'):l=re.sub(r'\blocalizado\b','',l)
        if a.get('local_faixa') in (1,2) and a.get('geografia')=='compativel':
            bairro=re.escape(robo.norm(a.get('bairro_detectado','')))
            if bairro:
                l=re.sub(r'\b(?:residir|morar|residencia obrigatoria|residentes?) (?:em|no|na|de) (?:rio de janeiro|rj|'+bairro+r')\b','',l)

        if re.search(r'\b(residir|residencia|morar|residentes|localizado|visitas|deslocamento|comparecer|encontros presenciais|disponibilidade para viagens|cnpj|mei|cnh|superior completo|graduacao completa|ingles (intermediario|avancado|fluente)|english|fluent|espanhol|[4-9]\+? anos|formacao completa|curso tecnico|ensino tecnico)\b',l):
            doubts.append(line.strip()[:130])
    if re.search(r'\b(fiscal|contabil|contable|contabilidade|protheus|cftv|manipulacao|departamento pessoal|asistente|nivel iii|tecnico iii|belo horizonte|sao paulo|campinas|curitiba|jaguariuna|porto alegre|fortaleza|recife)\b',robo.norm(v['titulo'])):
        doubts.append('verificar especialização ou local obrigatório')
    if re.search(r'\b(ingles (?:avancado|intermediario|fluente)|espanhol|bilingue)\b',robo.norm(v['titulo'])):doubts.append('idioma acima do nível informado')
    if re.search(r'\b(fintechs?|str/spi|ccb|backoffice financeiro|conciliacao bancaria|conciliacao financeira|experiencia em vendas|registro no conselho|certificacao obrigatoria)\b',robo.norm(' '.join(a['obrigatorios']))):
        doubts.append('experiência setorial obrigatória não comprovada')
    if any(x in a['falta'] for x in n.termos(' '.join(a['obrigatorios']))):doubts.append('requisito obrigatório não comprovado')
    if re.search(r'\b(engineer|manager|specialist|lead|head|director|expert|sr|especialista|bilngue)\b',robo.norm(v['titulo'])): doubts.append('revisar senioridade e idioma')
    if re.search(r'\b(requirements|responsibilities|qualifications|you will|what you.ll do)\b',text):doubts.append('conferir idioma de trabalho')
    return list(dict.fromkeys(doubts))[:5]

def local_para_envio_manual(db,v,a):
    import cinco,fluxo
    return (cinco.somente_busca(db)
        and fluxo.site(v['url']) in ('catho','indeed','linkedin')
        and a.get('modalidade')=='desconhecida'
        and a.get('geografia')=='compativel'
        and set(n.cidades_anuncio(v['descricao']))=={'rio de janeiro'}
        and not a.get('bloqueio') and a.get('nota',0)>=40
        and not n.destino_fora(v['titulo'],v['descricao'])
        and not review(v,a))

def reconsiderar_local_manual(db,vid):
    v=db.execute("select * from vagas where id=? and estado='conferir'",(vid,)).fetchone()
    if not v or db.execute("select 1 from controle where k=?",('vaga_pulada_'+str(vid),)).fetchone():return False
    if not local_para_envio_manual(db,v,json.loads(v['analise'])):return False
    r=db.execute('''update vagas set estado='analisada' where id=? and estado='conferir'
        and not exists(select 1 from provas where id=vagas.id or url=vagas.url)
        and not exists(select 1 from disparos where id=vagas.id)
        and not exists(select 1 from navegacao where id=vagas.id)''',(vid,))
    return r.rowcount==1

def step(db):
    import ponte
    db.create_function('permitida',1,ponte.job_url)
    db.execute("""UPDATE vagas SET estado='expirada' WHERE estado IN ('nova','analisada','elegivel','preparada','aguardando_resposta')
      AND id IN (SELECT id FROM origem WHERE vence>0 AND vence<=?)""",(time.time(),))
    v=db.execute("""SELECT v.*,o.publicada FROM vagas v LEFT JOIN origem o USING(id)
      WHERE permitida(v.url) AND estado IN ('nova','analisada','elegivel') ORDER BY estado='nova' DESC,estado='elegivel' DESC,prioridade DESC,id LIMIT 1""").fetchone()
    if not v:return False
    i=v['id']
    try:
        if v['estado']=='nova':
            n.processar(db,n.config(),False,aviso=lambda x:log(db,x),somente=i)
            reconsiderar_local_manual(db,i)
            db.execute("UPDATE vagas SET prioridade=nota+? WHERE id=?",(max(0,10-int((time.time()-(v['publicada'] or 0))/86400)),i))
        elif v['estado']=='analisada':
            preliminary=n.analisar(v['titulo'],v['descricao'],n.config(),False)
            a=preliminary
            issues=review(v,a)
            a['motivos']+=issues
            dest='descartada' if a['bloqueio'] else 'aguardando_resposta' if issues or a['nota']<40 or not (n.local_elegivel(a) or local_para_envio_manual(db,v,a)) else 'elegivel'
            db.execute("UPDATE vagas SET estado=?,prioridade=prioridade-nota+?,nota=?,analise=?,atualizada=? WHERE id=? AND estado='analisada'",(dest,a['nota'],a['nota'],json.dumps(a),n.agora(),i))
            log(db,f'#{i} {dest} • IA {a["ia"]}')
        else:
            out=n.preparar(db,i,DATA,False)
            log(db,f'#{i} PDF, DOCX e carta validados em {out.name}')
            import cinco,fluxo,operacao
            site=fluxo.site(v['url'])
            if cinco.somente_busca(db) and site in ('indeed','linkedin') and (out/'curriculo.pdf').is_file():
                operacao.aviso(db,'vaga_com_pdf',site)
    except Exception as e:
        log(db,f'#{i} {type(e).__name__} {e}')
        db.execute("INSERT OR IGNORE INTO origem(id) VALUES(?)",(i,))
        db.execute("UPDATE origem SET tentativas=tentativas+1 WHERE id=?",(i,))
        if db.execute('SELECT tentativas FROM origem WHERE id=?',(i,)).fetchone()[0]>=3:n.mudar(db,i,'erro')
        stop.wait(5)
    return True

def work():
    db=n.banco(DATA)
    while not stop.wait(.2):
        try:
            if not run.is_set() or not step(db):stop.wait(3)
        except Exception as e:
            log(db,'erro processamento '+type(e).__name__)
            stop.wait(10)

def reavaliar_rio(db):
    import fluxo
    cfg=n.config()
    rows=db.execute("""select v.* from vagas v join origem o using(id)
        where v.estado in ('descartada','conferir','aguardando_resposta') and o.fonte in ('catho','gupy','infojobs')
        and (o.vence is null or o.vence=0 or o.vence>?)
        and not exists(select 1 from navegacao z where z.id=v.id or z.url=v.url)
        and not exists(select 1 from disparos d where d.id=v.id)
        and not exists(select 1 from provas p where p.id=v.id or p.url=v.url)""",(time.time(),)).fetchall()
    for v in rows:
        if db.execute('select 1 from controle where k=?',('vaga_pulada_'+str(v['id']),)).fetchone():continue
        antigo=json.loads(v['analise'])
        if v['estado']=='descartada' and antigo.get('bloqueio')!=['modalidade presencial ou hibrida'] and not n.inventario_compativel(v['titulo'],v['descricao']):continue
        if v['estado']!='descartada' and antigo.get('modalidade')==n.modalidade(v['titulo'],v['descricao']) and n.proximidade(v['titulo'],v['descricao'])[0] not in (1,2):continue
        if not fluxo.site(v['url']):continue
        if not n.inventario_compativel(v['titulo'],v['descricao']) and not n.area_ampla(v['titulo']) and n.ordem_area(v['titulo'])>=len(n.AREAS) and not any(robo.norm(t) in robo.norm(v['titulo']) for t in cfg['titulo_precisa_ter']):continue
        desc=v['descricao'].split('Vagas similares')[0].strip()
        a=n.analisar(v['titulo'],desc,cfg,False)
        if not a['local_faixa'] or not n.local_elegivel(a) or a['bloqueio'] or a['nota']<40:continue
        if review(dict(v,descricao=desc),a):continue
        db.execute("update vagas set estado='nova',descricao=? where id=? and estado=?",(desc,v['id'],v['estado']))
        log(db,f"#{v['id']} reavaliar localização • faixa {a['local_faixa']}")

def start():
    db=n.banco(DATA)
    init(db)
    path=ROOT/'diagnosticos/catho-58.json'
    if path.exists():catho(db,58,path)
    reavaliar_rio(db)
    import cinco
    if cinco.somente_busca(db):
        for (i,) in db.execute("select id from vagas where estado='conferir' and criada>=? order by id desc limit 120",
                                (n.agora()[:10]+'T00:00:00',)).fetchall():
            reconsiderar_local_manual(db,i)
    log(db,'Controlador iniciado')
    db.close()
    import busca
    busca.iniciar()
    threading.Thread(target=work,daemon=True).start()


