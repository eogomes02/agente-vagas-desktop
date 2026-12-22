"""Controle local de envio e coleta. Nunca repetir cliques de resultado incerto."""
import politica
import time, json, hashlib
from datetime import datetime, timezone, timedelta
import motor as m, fluxo

SITES=('infojobs','catho','gupy')
FONTES=SITES+('indeed','linkedin')
META_SITE=30
METAS_DIARIAS=dict(infojobs=30,catho=40,gupy=30,indeed=30,linkedin=30)
TETO_SITE=45

def somente_busca(db):
    return str(politica.valor(db,'somente_busca'))=='1'

def automatico(site,config):
    return site in SITES and config.get('envio_automatico',{}).get(site,True) is True

def dia():
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()

def hoje(db):
    return db.execute("select count(distinct url) from provas where date(t,'unixepoch','-3 hours')=?",(dia(),)).fetchone()[0]

def usadas(db):
    # O painel também pode consultar uma base anterior à criação da fila.
    if not db.execute("select 1 from sqlite_master where type='table' and name='disparos'").fetchone():
        return 0
    return db.execute("select count(*) from disparos where dia=?",(dia(),)).fetchone()[0]

def resumo_diario(tentativas,confirmadas):
    return f"confirmadas {confirmadas} • tentativas {tentativas}"

def por_site(db):
    data=dia()
    inicio=db.execute("select v from controle where k='inicio_ciclos'").fetchone()
    inicio=inicio[0] if inicio else data
    totais={s:dict(confirmadas=0,tentativas=0,meta=METAS_DIARIAS[s],teto=TETO_SITE,
                   ciclo=1,progresso=0,tentativas_ciclo=0) for s in SITES}
    cortes={s:None for s in SITES}
    # Uma URL conta uma vez. O ciclo sobrevive à meia-noite e ao reinício.
    for url,t,quando in db.execute("""select url,min(t),date(min(t),'unixepoch','-3 hours')
            from provas where date(t,'unixepoch','-3 hours')>=?
            group by url order by min(t)""",(inicio,)):
        nome=fluxo.site(url)
        if nome not in totais:continue
        item=totais[nome]
        item['confirmadas']+=int(quando==data)
        item['progresso']+=1
        if item['progresso']==META_SITE:
            item['ciclo']+=1
            item['progresso']=0
            cortes[nome]=t
    if db.execute("select count(*) from sqlite_master where name in ('disparos','navegacao')").fetchone()[0]==2:
        for nome,reserva in db.execute("select z.site,z.inicio from disparos d join navegacao z using(id) where d.dia=?",(data,)):
            if nome not in totais:continue
            totais[nome]['tentativas']+=1
            if cortes[nome] is None or reserva>cortes[nome]:
                totais[nome]['tentativas_ciclo']+=1
    return totais

def fechado(total):
    return total['confirmadas']>=total['meta'] or total['tentativas']>=total['teto']

def limite(db,site=None):
    totais=por_site(db)
    return all(map(fechado,totais.values())) if site is None else site in SITES and fechado(totais[site])

def etapa_automatica(db,totais,config):
    if str(politica.valor(db,'ordem_estrita'))!='1':
        return None
    return next((s for s in SITES if automatico(s,config)
                 and totais[s]['confirmadas']<totais[s]['meta']),'')

def ordem_sites(db):
    return SITES


def operar(db,path,x):
    fluxo.init(db)
    if somente_busca(db):
        if path=='/disparo':raise ValueError('Envio automático desativado')
        if path=='/coleta':
            if x.get('assistida'):return {}
            if x.get('autorizar_abertura'):return {'permitido':False}
    if path=='/coleta':
        site=x['site']
        if site not in FONTES:raise ValueError()
        if x.get('falha_extensao'):
            import operacao
            etapa=x['falha_extensao']
            operacao.registro(m.DATA,'extensao',site,etapa if etapa in ('leitura','envio','coleta','sessao','assistida','prova') else 'rotina',x.get('id',0))
            return {}
        if x.get('sessao') is True:
            politica.sessao(db,site)
            return {'ok':True}
        if x.get('assistida') and site in ('linkedin','indeed'):
            if politica.bloqueado(db,site):return {}
            row=db.execute("delete from controle where k=? returning v",('preencher_'+site,)).fetchone()
            if not row:return {}
            v=db.execute("select id,url from vagas where id=? and estado='preparada' and id not in(select id from disparos) and id not in(select id from provas)",(row[0],)).fetchone()
            return dict(v) if v and fluxo.site(v['url'])==site else {}
        if x.get('blocked'):
            politica.evento(db,site,'autenticacao' if x.get('reason')=='autenticacao' else 'verificacao')
            return {'pause':True}
        if x.get('failure'):
            politica.evento(db,site,str(x['failure']) if str(x['failure']) in ('403','429') else 'erro')
            return {'pause':politica.bloqueado(db,site)}
        if not politica.janela():return {'pause':True}
        if db.execute('select 1 from bloqueios where site=? and ate>?',(site,time.time())).fetchone():
            return {'pause':True}
        if x.get('conferir_prova') and site in SITES:
            # Consulta independente da fila. Nunca autoriza um novo disparo.
            rows=db.execute('''select z.id,z.url,z.nonce,v.titulo from navegacao z
                join disparos d on d.id=z.id and d.nonce=z.nonce join vagas v on v.id=z.id
                where z.site=? and v.url=z.url and v.estado='incerto' and z.nonce=d.nonce
                and z.situacao in ('incerto','interrompida','erro') and z.ultimo<=?
                and not exists(select 1 from provas p where p.id=z.id or p.url=z.url)''',(site,time.time()-60))
            return {'pendentes':[dict(r) for r in rows if fluxo.site(r['url'])==site]}
        if x.get('autorizar_abertura'):
            v=db.execute("select v.*,o.empresa from navegacao z join vagas v using(id) left join origem o using(id) where z.nonce=? and z.site='infojobs' and z.situacao in ('reservada','em_formulario') and v.estado='preparada' and v.id not in(select id from disparos) and v.id not in(select id from provas)",(x['autorizar_abertura'],)).fetchone()
            return {'permitido':bool(v and politica.liberado(db) and not limite(db,'infojobs') and not fluxo.repetida(v,fluxo.historico_empresas(db)))}
        if 'cursor' in x:
            import busca
            if site in ('linkedin','indeed'):
                return busca.consulta_nativa(site,int(x['cursor']))
            cursor=int(x['cursor'])
            key='inicio_catho_'+dia()
            db.execute("insert or ignore into controle values(?,?)",(key,cursor))
            base=int(db.execute('select v from controle where k=?',(key,)).fetchone()[0])
            return busca.consulta_catho(max(0,cursor-base))
        if 'message' in x:
            politica.evento(db,site,'ok')
            m.status[site]=m.n.agora()+' • '+str(x['message'])[:120]
            m.log(db,site+' '+m.status[site])
        urls=[url for url in x.get('urls',[])[:80] if fluxo.site(url)==site and not db.execute(
            "select 1 from vagas where chave=? or url=?",(m.robo.chave_vaga(url),url)).fetchone()][:8]
        if site in ('linkedin','indeed') and 'urls' in x:
            politica.gravar(db,'diagnostico_links_'+site,json.dumps(urls))
        return {'urls':urls}
    db.execute('BEGIN IMMEDIATE')
    try:
        v=db.execute("""select v.*,o.empresa,z.site,z.situacao,o.vence from vagas v join navegacao z using(id)
            left join origem o using(id) where z.nonce=? and v.url=? and z.url=v.url""",(x['nonce'],x['url'])).fetchone()
        if not v or not fluxo.site(v['url']) or fluxo.site(v['url'])!=v['site']:raise ValueError('Reserva inválida')
        i=v['id']
        if path=='/disparo':
            if (not politica.liberado(db) or fluxo.repetida(v,fluxo.historico_empresas(db)) or not automatico(v['site'],m.n.config()) or not m.run.is_set() or m.stop.is_set() or v['estado']!='preparada' or v['situacao'] not in ('reservada','em_formulario')
                or (v['vence'] and v['vence']<time.time()) or limite(db,v['site']) or not fluxo.valid(v)
                or db.execute('select 1 from provas where id=? or url=?',(i,v['url'])).fetchone()
                or db.execute('select 1 from bloqueios where site=? and ate>?',(v['site'],time.time())).fetchone()):
                raise ValueError('Envio bloqueado')
            db.execute('insert into disparos values(?,?,?)',(i,dia(),x['nonce']))
            db.execute("update vagas set estado='incerto',atualizada=? where id=?",(m.n.agora(),i))
            politica.intervalo(db)
            fluxo.record(db,i,'incerto','Reservado para um único envio')
        else:
            labels={'catho':('CV enviado!',),'infojobs':('Candidatura realizada','Você já se candidatou','Inscrito na vaga','Candidatura enviada com sucesso!'),
                    'gupy':('Candidatura finalizada!','Inscrição realizada','Inscrição realizada com sucesso!','Candidatura realizada com sucesso!','Você já se candidatou')}
            labels['linkedin']=('Candidatura enviada','Sua candidatura foi enviada','Application sent','Application submitted')
            labels['indeed']=('Candidatura enviada','Sua candidatura foi enviada','Candidatura enviada com sucesso','Application submitted','Your application has been submitted')
            if v['site']=='infojobs' and v['titulo'].strip():
                labels['infojobs']+=('Você se candidatou à vaga '+v['titulo'].strip(),)
            if x.get('label') not in labels[v['site']]:raise ValueError('Sem comprovante')
            if db.execute('select 1 from provas where id=? or url=?',(i,v['url'])).fetchone():
                db.commit()
                return {'ok':True}
            abertura=(x.get('abertura') is True and v['site']=='infojobs'
                      and x['label']=='Você se candidatou à vaga '+v['titulo'].strip()
                      and v['situacao'] in ('reservada','em_formulario'))
            if (abertura or x.get('manual') is True and v['situacao']=='revisao') and v['estado']=='preparada':
                db.execute('insert into disparos values(?,?,?)',(i,dia(),x['nonce']))
                politica.intervalo(db)
            if not db.execute('select 1 from disparos where id=? and nonce=?',(i,x['nonce'])).fetchone():
                raise ValueError('Sem comprovante')
            posterior=v['estado']=='incerto' and v['situacao'] in ('incerto','interrompida','erro')
            origem='verificação posterior' if posterior else 'confirmação imediata'
            p=m.DATA/f"recibo-{i}.json"
            raw=json.dumps(dict(url=v['url'],texto=x['label'],origem=origem,hora=m.n.agora()),ensure_ascii=False).encode()
            p.write_bytes(raw)
            db.execute('insert into provas values(?,?,?,?,?,?,?)',(i,time.time(),v['url'],str(p),hashlib.sha256(raw).hexdigest(),None,None))
            db.execute("update vagas set estado='enviada',atualizada=? where id=?",(m.n.agora(),i))
            if posterior or v['situacao']=='revisao':
                db.execute("update navegacao set situacao='enviada',ultimo=?,detalhe=? where id=?",
                           (time.time(),origem,i))
            fluxo.record(db,i,'comprovante',origem)
        db.commit()
        return {'ok':True}
    except Exception:
        db.rollback()
        raise

def metricas(db):
    db.create_function('site_metrica',1,fluxo.site)
    dados={}
    for site in FONTES:
        dados[site]=dict(coletadas=0,elegiveis=0,tentativas=0,confirmadas=0,incertas=0,perguntas=0,sessao=0)
    tabelas={x[0] for x in db.execute('select name from sqlite_master where type="table"')}
    for site,n,ok,inc in db.execute('''select site_metrica(url),count(*),sum(estado in ('elegivel','preparada','enviada','incerto')),sum(estado='incerto')
            from vagas where substr(criada,1,10)=? group by 1''',(dia(),)):
        if site in dados:dados[site].update(coletadas=n,elegiveis=ok,incertas=inc)
    for site,n in db.execute("select site_metrica(url),count(distinct url) from provas where date(t,'unixepoch','-3 hours')=? group by 1",(dia(),)):
        if site in dados:dados[site]['confirmadas']=n
    if {'disparos','navegacao'}<=tabelas:
        for site,n in db.execute('select z.site,count(*) from disparos d join navegacao z using(id) where dia=? group by 1',(dia(),)):
            if site in dados:dados[site]['tentativas']=n
        for site,n in db.execute("select site,count(*) from navegacao where situacao in ('autenticacao','verificacao') and date(ultimo,'unixepoch','-3 hours')=? group by 1",(dia(),)):
            if site in dados:dados[site]['sessao']=n
        if 'pergunta_vaga' in tabelas:
            for site,n in db.execute("select site,count(distinct z.id) from navegacao z join pergunta_vaga using(id) where situacao='revisao' and date(ultimo,'unixepoch','-3 hours')=? group by 1",(dia(),)):
                if site in dados:dados[site]['perguntas']=n
    return dados

