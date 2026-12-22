import politica
import os,sys,json,time,threading,secrets,webbrowser,urllib.request,contextlib,subprocess
import psutil,ponte,motor as m,nucleo as n
from http.server import ThreadingHTTPServer
class ServidorUnico(ThreadingHTTPServer):
    allow_reuse_address=False
    allow_reuse_port=False
    def server_bind(self):
        import socket
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

BASE='http://127.0.0.1:8766'
KEY=m.DATA/'painel.key'
secret=secrets.token_urlsafe(32)
renewal=secrets.token_urlsafe(32)
proc=psutil.Process()
pair_lock=threading.Lock()
pair_nonce=None
pair_deadline=0
def pairing():
    global pair_nonce,pair_deadline
    pair_nonce=secrets.token_urlsafe(36)
    pair_deadline=time.monotonic()+900
    (m.ROOT/'extensao'/'local.js').write_text('const localPair='+json.dumps(pair_nonce)+';',encoding='utf8')

def health():
    try:
        tags=m.get('http://127.0.0.1:11434/api/tags')
        return any(x['name']=='qwen2.5:7b' for x in tags['models'])
    except Exception:return False

def init_envios_manuais(db):
    db.execute("""create table if not exists envios_manuais(
        url text primary key, id integer not null, t real not null
    )""")


def marcar_envio_manual(db, vaga_id):
    db.execute('begin immediate')
    try:
        vaga=db.execute('select url,estado from vagas where id=?',(vaga_id,)).fetchone()
        if not vaga or not ponte.job_url(vaga['url']):
            raise ValueError('Vaga indisponível')
        url=vaga['url']
        registrado=db.execute("""select url from envios_manuais where url=?
            union select url from provas where url=?""",(url,url)).fetchone()
        if vaga['estado'] in ('enviada','entrevista') and registrado:
            db.commit()
            return
        if vaga['estado'] not in ('preparada','incerto','conferir','aguardando_resposta'):
            raise ValueError('A vaga não está pendente')
        reserva=db.execute("""select 1 from navegacao where situacao in ('reservada','em_formulario')
            and (id=? or url=?)""",(vaga_id,url)).fetchone()
        if reserva:
            raise ValueError('Há uma tentativa do robô em andamento')
        if not registrado:
            db.execute('insert into envios_manuais(url,id,t) values(?,?,?)',(url,vaga_id,time.time()))
        db.execute("update vagas set estado='enviada',atualizada=? where id=?",(n.agora(),vaga_id))
        db.execute("""update navegacao set situacao='enviada',ultimo=?,detalhe='Envio informado pelo usuário'
            where id=?""",(time.time(),vaga_id))
        db.commit()
    except Exception:
        db.rollback()
        raise


def totais_de_envio(db, dia):
    init_envios_manuais(db)
    return db.execute("""with envios as (
        select url,t from provas union all select url,t from envios_manuais
    ) select count(distinct url),count(distinct case when date(t,'unixepoch','-3 hours')=? then url end)
    from envios""",(dia,)).fetchone()


def snapshot(db):
    import cinco
    db.create_function('permitida',1,ponte.job_url)
    db.create_function('chave_pergunta',1,n.chave_pergunta)
    db.create_function('pessoal',1,n.pessoal)
    tabelas={r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    states=dict(db.execute('select estado,count(*) from vagas where permitida(url) group by estado'))
    jobs=[dict(v) for v in db.execute("""select id,titulo,estado,nota,vagas.url as url,fonte,empresa,analise,publicada,revista,exists(select 1 from controle where k='vaga_pulada_'||vagas.id) as pulada from vagas left join origem using(id)
    where permitida(vagas.url) and estado!='expirada' and (vence is null or vence=0 or vence>?) order by estado='preparada' desc,estado='elegivel' desc,estado='aguardando_resposta' desc,publicada desc,nota desc,id desc limit 1500""",(time.time(),))]
    import fluxo
    now=time.time()
    ready={}
    if db.execute("select 1 from sqlite_master where type='table' and name='navegacao'").fetchone():
        historico=fluxo.historico_empresas(db)
        for v in db.execute('''select v.*,o.empresa,o.link,o.revista,z.situacao,
            exists(select 1 from provas p where p.id=v.id or p.url=v.url) as prova
            from vagas v left join origem o using(id) left join navegacao z using(id)
            where permitida(v.url) and estado='preparada' '''):
            reason='Já tem comprovante' if v['prova'] else v['situacao'] or fluxo.impedimento(v,now)
            if not reason and db.execute('select 1 from bloqueios where site=? and ate>?',(fluxo.site(v['url']),now)).fetchone():
                reason='Plataforma em pausa temporária'
            if reason in ('retomar','') and fluxo.repetida(v,historico):reason='Empresa no limite ou vaga duplicada'
            ready[v['id']]=reason or 'Na fila do Waterfox'
    modo_busca=cinco.somente_busca(db)
    for j in jobs:
        j['fila']=ready.get(j['id'],'')
        if fluxo.site(j['url']) in ('linkedin','indeed') and j['estado'] in ('nova','analisada','elegivel','aguardando_resposta','conferir','preparada'):
            j['fila']='enviar manualmente'
        if modo_busca and j['estado']=='preparada' and not j['pulada']:
            j['fila']='enviar manualmente'
        a=json.loads(j.pop('analise'))
        j['modalidade']=a.get('modalidade','desconhecida')
        j['local_faixa']=a.get('local_faixa',0)
        j['bairro_detectado']=a.get('bairro_detectado','')
        j['motivo']=' • '.join(a.get('bloqueio',[])+a.get('motivos',[]))
        j['tem']=', '.join(a.get('tem',[]))
        j['falta']=', '.join(a.get('falta',[]))
    docs=0
    for j in jobs:
        cv=m.DATA/'gerados'/str(j['id'])/'curriculo.pdf'
        if cv.is_file():
            docs+=1
            j['curriculo']=str(cv.resolve())
            if (modo_busca and j['estado'] in ('conferir','aguardando_resposta') and not j['pulada']
                and politica.valor(db,'revisada_para_envio_manual_'+str(j['id']))==1):
                j['fila']='enviar manualmente'
                j['revisada_manual']=True


    tentativas=cinco.usadas(db)
    confirmadas,confirmadas_hoje=totais_de_envio(db,cinco.dia())
    totais=cinco.por_site(db)
    for nome,t in totais.items():
        bloqueada='bloqueios' in tabelas and db.execute('select 1 from bloqueios where site=? and ate>?',(nome,now)).fetchone()
        t['prontas']=sum(1 for j in jobs if fluxo.site(j['url'])==nome and j['fila'] in ('Na fila do Waterfox','retomar'))
        if bloqueada or cinco.fechado(t):t['prontas']=0
        t['ativa']=any(j['fila'] in ('reservada','em_formulario') and fluxo.site(j['url'])==nome for j in jobs)
    manuais=[] if not {'pergunta_vaga','navegacao'}<=tabelas else [dict(r) for r in db.execute("""
        select chave_pergunta(pv.pergunta) as pergunta, group_concat(distinct pv.id) as vagas from pergunta_vaga pv
        join navegacao z using(id) join vagas v using(id)
        where pessoal(pv.pergunta) and z.situacao='revisao' and v.estado='preparada'
        group by chave_pergunta(pv.pergunta)""")]
    revisoes=[] if "navegacao" not in tabelas else [dict(r) for r in db.execute("select z.id,v.titulo,z.detalhe,v.url from navegacao z join vagas v using(id) where z.situacao='revisao' and v.estado='preparada' and permitida(v.url) order by z.ultimo desc")]
    if 'caixas_pendentes' in tabelas:
        for review in revisoes:
            review['caixas']=[r[0] for r in db.execute('select rotulo from caixas_pendentes where id=? order by rowid',(review['id'],))]
    etapa=cinco.etapa_automatica(db,totais,n.config())
    return dict(somente_busca=modo_busca,etapa_automatica=etapa,janela=politica.janela(),espera=max(0,int(float(politica.valor(db,'proximo_envio'))-time.time())),metricas=cinco.metricas(db),manuais=manuais,revisoes=revisoes,por_site=totais,hoje=confirmadas_hoje,tentativas=tentativas,resumo_diario=cinco.resumo_diario(tentativas,confirmadas_hoje),
        documentos=docs,rodando=m.run.is_set(),estados=states,plataformas=m.status,ponte=time.time()-m.last_ping<100,
        vagas=jobs,confirmadas=confirmadas,
        salvas=db.execute('select count(distinct chave_pergunta(pergunta)) from perguntas where aprovada is not null and not pessoal(pergunta)').fetchone()[0],
        perguntas=[] if not {"pergunta_vaga","navegacao"}<=tabelas else [dict(x) for x in db.execute("select min(p.rowid) as id,chave_pergunta(p.pergunta) as pergunta,max(sugestao) as sugestao,count(distinct pv.id) as repeticoes,group_concat(distinct pv.id) as vagas from perguntas p join pergunta_vaga pv on chave_pergunta(pv.pergunta)=chave_pergunta(p.pergunta) join navegacao z on z.id=pv.id and z.situacao='revisao' join vagas v on v.id=pv.id and v.estado='preparada' where not pessoal(p.pergunta) and p.pergunta not in ('digite sua resposta aqui','escreva a sua resposta aqui') group by chave_pergunta(p.pergunta) having count(aprovada)=0 order by count(*) desc,min(p.rowid)")],
        logs=[x[0]+' '+x[1] for x in db.execute("select * from evento where rowid>(select coalesce(max(v),0) from controle where k='inicio_log_v6') order by rowid desc limit 25")],
        recursos=f'{proc.memory_info().rss//1048576} MB • CPU do agente {proc.cpu_percent()}%',
        perfil=n.sugestoes_perfil(db))

class Handler(ponte.Handler):
    def log_message(self,*args):pass
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        super().end_headers()
    def reply(self,data):
        if isinstance(data,dict) and ('vagas' in data or 'texto' in data):
            def proteger(v):
                if isinstance(v,list):return [proteger(i) for i in v]
                if isinstance(v,dict):return {k:proteger(i) for k,i in v.items()}
                if not isinstance(v,str) or v.startswith('https://'):return v
                return m.re.sub(r'(?i)\S+@\S+|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|\b\d{5}-\d{3}\b|\b\d{2}/\d{2}/\d{4}\b|(?:\+55\s*)?\(?\d\d\)?\s*9?\d{4}-?\d{4}\b','[oculto]',v)
            data=proteger(data)
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(200)
        if self.path=='/control':self.send_header('X-Renovacao',renewal)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        if self.path=='/status' and self.headers.get('Host')=='127.0.0.1:8766':
            return self.reply(dict(rodando=m.run.is_set(),ponte=time.time()-m.last_ping<100,janela=politica.janela(),versao=6))
        if self.path!='/' or self.headers.get('Host')!='127.0.0.1:8766':return self.send_error(403)
        self.send_response(200)
        self.send_header('Content-Type','text/html;charset=utf-8')
        self.end_headers()
        self.wfile.write((m.ROOT/'painel.html').read_bytes())
    def do_POST(self):
        if self.headers.get('Host')!='127.0.0.1:8766':return self.send_error(403)
        if self.path=='/sessao':
            if (self.headers.get('Origin')!=BASE or self.headers.get('Sec-Fetch-Site')!='same-origin'
                or self.headers.get('X-Painel')!=renewal):return self.send_error(403)
            return self.reply(secret)
        auth=self.headers.get('Authorization','')
        if self.path=='/pair':
            global pair_nonce
            with pair_lock:
                if not pair_nonce or time.monotonic()>pair_deadline or auth!='Bearer '+pair_nonce:return self.send_error(403)
                pair_nonce=None
                (m.ROOT/'extensao'/'local.js').write_text('const localPair=null;',encoding='utf8')
                return self.reply({'token':ponte.TOKEN})
        if self.path!='/control':
            if auth=='Bearer '+ponte.TOKEN:
                m.last_ping=time.time()
                if not m.run.is_set() and self.path!='/ping':return self.send_error(409)
            return super().do_POST()
        if auth!='Bearer '+secret:return self.send_error(403)
        origin=self.headers.get('Origin',BASE)
        if origin!=BASE and not m.re.fullmatch(r'moz-extension://[0-9a-f-]{36}',origin):return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<10000:raise ValueError
            x=json.loads(self.rfile.read(size))
            op=x['op']
            if origin!=BASE and op!='token':return self.send_error(403)
            with contextlib.closing(n.banco(m.DATA)) as db:
                if op=='status':return self.reply(snapshot(db))
                if op=='pular_vaga':
                    i=int(x['id'])
                    incerta=db.execute("select 1 from vagas where id=? and estado='incerto'",(i,)).fetchone()
                    if incerta:
                        db.execute("insert or replace into controle values(?,1)",('vaga_pulada_'+str(i),))
                        m.log(db,'Pendência de envio incerto ignorada #'+str(i))
                        return self.reply(True)
                    r=db.execute('''update vagas set estado='descartada',atualizada=?
                        where id=? and estado in ('preparada','conferir','aguardando_resposta')
                        and not exists(select 1 from navegacao where id=vagas.id and situacao in ('reservada','em_formulario','incerto'))
                        and not exists(select 1 from disparos where id=vagas.id)
                        and not exists(select 1 from provas where id=vagas.id or url=vagas.url)''',(n.agora(),i))
                    if r.rowcount!=1:raise ValueError('Vaga indisponível para pular')
                    db.execute("insert or replace into controle values(?,1)",('vaga_pulada_'+str(i),))
                    m.log(db,'Vaga pulada pelo usuário #'+str(i))
                    return self.reply(True)
                if op=='concluir_manual':
                    marcar_envio_manual(db,int(x['id']))
                    return self.reply(True)
                if op=='detalhes':
                    v=db.execute("SELECT titulo,descricao,analise FROM vagas WHERE id=? AND estado!='expirada'",(int(x['id']),)).fetchone()
                    if not v:raise ValueError
                    a=json.loads(v['analise'])
                    return self.reply(dict(titulo=v['titulo'],texto=n.limpar_descricao(v['descricao']),obrigatorios=a.get('obrigatorios',[]),desejaveis=a.get('desejaveis',[])))
                if op=='token':return self.reply(ponte.TOKEN)
                if op in ('pausar','retomar'):
                    db.execute("INSERT OR REPLACE INTO controle VALUES('pausa',?)",(int(op=='pausar'),))
                    (m.run.clear if op=='pausar' else m.run.set)()
                elif op=='encerrar':
                    (m.DATA/'parado.flag').write_text('1','utf8')
                    m.stop.set()
                    threading.Thread(target=self.server.shutdown).start()
                elif op=='preencher':
                    import fluxo,cinco
                    if cinco.somente_busca(db):raise ValueError('Modo somente busca')
                    v=db.execute("select * from vagas where id=? and estado='preparada' and id not in(select id from disparos) and id not in(select id from provas)",(int(x['id']),)).fetchone()
                    if not v or fluxo.site(v['url']) not in ('linkedin','indeed') or not fluxo.valid(v):raise ValueError
                    politica.gravar(db,'preencher_'+fluxo.site(v['url']),v['id'])
                elif op=='pasta':
                    p=m.DATA/'gerados'/str(int(x['id']))
                    if p.is_dir():os.startfile(p)
                elif op=='sugerir_gemini':
                    import gemini
                    i=int(x['id'])
                    row=db.execute("""select p.pergunta,p.sugestao from perguntas p
                        join pergunta_vaga pv on pv.pergunta=p.pergunta
                        join navegacao z using(id) join vagas v using(id)
                        where p.rowid=? and p.aprovada is null and z.situacao='revisao'
                        and v.estado='preparada' limit 1""",(i,)).fetchone()
                    if not row or n.pessoal(row[0]):raise ValueError
                    return self.reply(gemini.sugerir(db,i,row[0]))
                elif op=='aprovar':
                    row=db.execute('select pergunta from perguntas where rowid=?',(int(x['id']),)).fetchone()
                    if not row or n.pessoal(row[0]) or not x['texto'].strip():raise ValueError
                    db.create_function('chave_pergunta',1,n.chave_pergunta)
                    db.execute('update perguntas set aprovada=? where chave_pergunta(pergunta)=? and aprovada is null',(x['texto'].strip()[:600],n.chave_pergunta(row[0])))
                    if db.execute("select 1 from sqlite_master where name='pergunta_vaga'").fetchone():
                        db.execute("""update navegacao set situacao='retomar',detalhe='Resposta aprovada'
                            where situacao='revisao' and site in ('gupy','infojobs','catho')
                            and id in (select id from pergunta_vaga where chave_pergunta(pergunta)=?)
                            and id in (select id from vagas where estado='preparada')
                            and id not in (select id from disparos) and id not in (select id from provas)
                            """,(n.chave_pergunta(row[0]),))
                elif op in ('entrevista','recusada','ja_candidatado','incerto'):
                    db.execute("update vagas set estado=?,atualizada=? where id=? and estado in ('preparada','incerto','enviada','entrevista','ja_candidatado')",(op,n.agora(),int(x['id'])))
                else:raise ValueError
                m.log(db,op+' '+str(x.get('id','')))
                self.reply(True)
        except (ValueError,TypeError,KeyError):self.send_error(400)

def call(op,**params):
    req=urllib.request.Request(BASE+'/control',json.dumps(dict(op=op,**params)).encode(),{'Authorization':'Bearer '+KEY.read_text().strip()})
    return json.load(urllib.request.urlopen(req,timeout=5))

def abrir_painel():
    call('retomar')
    url=BASE+'/#'+KEY.read_text().strip()
    from pathlib import Path
    waterfox=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Waterfox'/'waterfox.exe'
    gupy='https://portal.gupy.io/my/applications'
    if waterfox.is_file():
        subprocess.Popen([str(waterfox),'-new-tab',url,'-new-tab',gupy])
    else:
        webbrowser.open(url)
        webbrowser.open(gupy)

if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'start'
    if mode not in ('start','silent','diag','status','stop'):sys.exit('Modo inválido')
    if mode=='status':
        try:
            state=call('status')
            print(state['resumo_diario'])
            print({k:state[k] for k in ('rodando','ponte','estados')})
        except OSError:sys.exit('Controlador indisponível')
    elif mode=='stop':
        try:call('encerrar')
        except OSError:print('Servidor indisponível ou já encerrado')
    elif mode=='diag':
        print('Ollama qwen2.5:7b:',health())
        print('SQLite:',n.banco(m.DATA).execute('pragma quick_check').fetchone()[0])
        try:
            s=call('status')
            print(s['resumo_diario'])
            for k in ('rodando','ponte','estados','plataformas','recursos'):print(k,s[k])
            print(s['por_site'])
            print('Confirmações históricas',s['confirmadas'])
        except OSError:print('Controlador indisponível')
    else:
        m.DATA.mkdir(exist_ok=True)
        try:srv=ServidorUnico(('127.0.0.1',8766),Handler)
        except OSError:
            call('status')
            if mode!='silent':abrir_painel()
            sys.exit()
        renewal_file=m.DATA/'renovacao.key'
        if renewal_file.exists() and len(renewal_file.read_text().strip())==43:
            renewal=renewal_file.read_text().strip()
        else:renewal_file.write_text(renewal)
        KEY.write_text(secret)
        file=m.DATA/'extensao.key'
        if file.exists():ponte.TOKEN=file.read_text().strip()
        else:file.write_text(ponte.TOKEN)
        m.status['Processamento']='Regras locais • sem chamadas de IA'
        pairing()
        import fluxo
        with contextlib.closing(n.banco(m.DATA)) as db:
            fluxo.init(db)
            init_envios_manuais(db)
        import operacao
        (m.DATA/'parado.flag').write_text('0','utf8')
        m.start()
        with contextlib.closing(n.banco(m.DATA)) as db:
            db.execute("insert or ignore into controle select 'inicio_log_v6',coalesce(max(rowid),0) from evento")
            db.execute("insert or ignore into controle values('inicio_ciclos',?)",(politica.hora().date().isoformat(),))
        threading.Thread(target=operacao.rotina,daemon=True).start()

        if mode!='silent':threading.Timer(1,abrir_painel).start()
        try:srv.serve_forever()
        finally:srv.server_close()


