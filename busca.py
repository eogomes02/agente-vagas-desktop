"""Buscas públicas. Não usa cookies, credenciais ou serviços de IA."""
import politica
import html, json, re, time, threading, urllib.request, urllib.error
from urllib.parse import quote,urlsplit
import motor as m, fluxo

TERMOS=m.n.AREAS[:8]+('backoffice administrativo','atendimento de chamados','entrada de dados','assistente de cadastro')
AMPLIADAS=('auxiliar de TI','técnico de suporte','assistente de TI','administrativo','informática','auxiliar de escritório','infraestrutura de TI','assistente de documentação','assistente de inventário','analista de sistemas júnior')
BUSCAS=tuple(x for par in zip(TERMOS,AMPLIADAS+('assistente de suporte','assistente de atendimento')) for x in par)
BAIRROS=m.n.BAIRROS[1]+m.n.BAIRROS[2]

def consulta(cursor):
    # Para cada cargo: remoto, município, bairro. Rodar bairros e páginas.
    rodada,pos=divmod(cursor,3*len(BUSCAS))
    indice,modo=divmod(pos,3)
    bairro=BAIRROS[(rodada+indice)%len(BAIRROS)] if modo==2 else ''
    pagina=1 if bairro or rodada%2==0 else 2+(rodada//2)%7
    return BUSCAS[indice],pagina,modo!=0,bairro

def consulta_nativa(site,cursor):
    from urllib.parse import urlencode
    termos=('suporte técnico','auxiliar administrativo','assistente administrativo',
           'help desk','assistente de TI','suporte ao cliente','auxiliar de escritório','cadastro')
    rodada,pos=divmod(cursor,len(termos)*2)
    termo=termos[pos//2]
    pagina=0 if rodada%2==0 else 1+(rodada//2)%2
    local='Rio de Janeiro, RJ' if pos%2 else 'Brasil'
    if site=='linkedin':
        params=dict(keywords=termo,location=local,sortBy='DD',start=25*pagina,f_AL='true',f_TPR='r604800')
        if not pos%2:params['f_WT']='2'
        else:params['geoId']='90009575'
        url='https://www.linkedin.com/jobs/search/?'
    elif site=='indeed':
        params=dict(q=termo,l=local if pos%2 else 'Remoto',sort='date',start=10*pagina,fromage=7)
        url='https://br.indeed.com/jobs?'
    else:raise ValueError('Fonte inválida')
    return dict(termo=termo+' • '+local,url=url+urlencode(params))

def consulta_catho(cursor):
    termo,pagina,local,bairro=consulta(cursor)
    q=m.robo.norm(termo+' '+bairro)
    slug=q.replace(' ','-')
    if local:slug+='/rio-de-janeiro-rj'
    else:slug+='-home-office'
    return dict(termo=q,url=f'https://www.catho.com.br/vagas/{slug}/?page={pagina}')

class MesmoSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if urlsplit(req.full_url).netloc!=urlsplit(newurl).netloc or not newurl.startswith('https://'):
            raise ValueError('Destino externo ignorado')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def ler(url):
    with urllib.request.build_opener(MesmoSite).open(url,timeout=15) as r:
        return r.read(4000000).decode('utf8','replace')

def texto(t):
    return html.unescape(re.sub('<[^>]*>',' ',re.sub(r'(?i)<br\s*/?>|</(?:p|li)>','\n',t))).strip()

def gupy(q,pagina,local=False):
    filtro='city=Rio de Janeiro' if local else 'workplaceTypes=remote'
    page=ler('https://portal.gupy.io/job-search/'+quote(f'term={q}&{filtro}&page={pagina}'))
    data=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',page,re.S)
    if not data:raise ValueError('Lista Gupy não localizada')
    for x in json.loads(data[1])['props']['pageProps']['initialJobList']['data']:
        host=urlsplit(x['jobUrl']).hostname
        url=f"https://{host}/jobs/{int(x['id'])}"
        if fluxo.site(url)!='gupy':continue
        tipo=x.get('workplaceType')
        if local and x.get('city') and m.robo.norm(x['city'])!='rio de janeiro':continue
        if not local and tipo not in ('remote','remote_work'):continue
        modalidade={'on-site':'Presencial','hybrid':'Híbrido','remote':'Remoto','remote_work':'Remoto'}.get(tipo,'')
        yield url,x['name'],modalidade,x.get('city') or '',x.get('publishedDate')

def infojobs(q,pagina,local=False):
    filtro='-em-rio-janeiro' if local else '-trabalho-home-office'
    page=ler('https://www.infojobs.com.br/vagas-de-emprego-'+quote(q.replace(' ','+'))+f'{filtro}.aspx?Page={pagina}')
    found=set()
    for a in re.finditer(r'<a\b[^>]*href="(/vaga-de-[^"?]+__\d+\.aspx)[^"]*"[^>]*>(.*?)</a>',page,re.S|re.I):
        url='https://www.infojobs.com.br'+a[1]
        if url not in found and fluxo.site(url)=='infojobs':
            found.add(url)
            yield url,texto(a[2])[:300] or a[1].replace('-',' '),'','',None

def data_publicacao(data):
    from datetime import datetime,timezone,timedelta
    if not data:return None
    try:
        dt=datetime.fromisoformat(data)
        if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone(timedelta(hours=-3)))
        return dt.timestamp()
    except (ValueError,TypeError):return None

def data_catho(descricao,criada):
    from datetime import datetime,timedelta
    m=re.search(r'(?im)^\s*publicada\s+(?:em\s+)?(hoje|ontem|\d{1,2}/\d{1,2}(?:/\d{4})?)\b',descricao[:1200])
    if not m:return None
    dia=datetime.fromisoformat(criada).date()
    texto=m[1].lower()
    if texto in ('hoje','ontem'):return data_publicacao((dia-timedelta(days=int(texto=='ontem'))).isoformat())
    partes=list(map(int,texto.split('/')))
    try:
        data=dia.replace(year=partes[2] if len(partes)==3 else dia.year,month=partes[1],day=partes[0])
        if len(partes)==2 and data>dia:data=data.replace(year=dia.year-1)
        return data_publicacao(data.isoformat()) if data<=dia else None
    except ValueError:return None

def empresa_infojobs(page):
    item=re.search(r'"hiringOrganization"\s*:\s*\{[^{}]*?"name"\s*:\s*("(?:\\.|[^"\\])*")',page,re.S)
    if not item:return ''
    try:nome=' '.join(html.unescape(json.loads(item[1])).split())
    except ValueError:return ''
    if not 2<=len(nome)<=160 or re.search(r'confidencial|sigilosa|nao divulgad|privad[ao]$',m.robo.norm(nome)):return ''
    return nome

def detalhes(site,url):
    page=ler(url)
    if site=='gupy':
        for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',page,re.S):
            j=json.loads(raw)
            if isinstance(j,dict) and j.get('@type')=='JobPosting':
                loc=j.get('applicantLocationRequirements') or {}
                remote='Remoto' if j.get('jobLocationType')=='TELECOMMUTE' else ''
                country='Brasil' if isinstance(loc,dict) and loc.get('name') in ('Brazil','Brasil','BR') else ''
                local=j.get('jobLocation') or {}
                endereco=local.get('address',{}) if isinstance(local,dict) else {}
                cidade=endereco.get('addressLocality','') if isinstance(endereco,dict) else ''
                if cidade:cidade='Cidade: '+cidade
                return j['title'],'\n'.join(filter(None,[remote,country,cidade,texto(j['description'])])),j.get('datePosted')
    else:
        title=re.search('<h2[^>]*js_vacancyHeaderTitle[^>]*>(.*?)</h2>',page,re.S)
        desc=re.search('<p[^>]*white-space-pre-line[^>]*>(.*?)</p>',page,re.S)
        if title and desc:
            region='Todo Brasil' if 'Todo Brasil' in page.split('</title>')[0] else ''
            main=page[:desc.start()]
            cidade=re.search(r'\bem ([^<>]+?),?\s*[-,]\s*([A-Z]{2})\s*</title>',main)
            if cidade:region='Cidade: '+cidade[1]+' - '+cidade[2]
            regime='Home office' if re.search(r'#user-home[^<]*.*?</svg>\s*Home office',main,re.S|re.I) else ''
            if not regime:
                tipo=re.search(r'>\s*(Presencial|Híbrido)\s*</',main,re.I)
                if tipo:regime=tipo[1]
            data=re.search(r'"datePosted"\s*:\s*"([^"]+)"',page)
            empresa=empresa_infojobs(page)
            return texto(title[1]),('Empresa: '+empresa+'\n' if empresa else '')+region+'\n'+regime+'\n'+texto(desc[1]),data[1] if data else None
    raise ValueError('Detalhes não identificados')

def consulta_gupy(cursor):
    # O portal já restringe a cidade. O bairro é avaliado ao ler cada anúncio.
    termos=tuple(dict.fromkeys(('suporte','administrativo','TI','cadastro','backoffice')+BUSCAS))
    rodada,pos=divmod(cursor,2*len(termos))
    indice=pos//2
    pagina=1 if rodada%2==0 else 2+(rodada//2)%2
    return termos[indice],pagina,bool(pos%2)

def ciclo(db,site,cursor):
    import cinco
    from datetime import datetime
    termo,pagina,local,bairro=consulta(cursor)
    q=(termo+' '+bairro).strip()
    if site=='infojobs' and not local and pagina==1:
        alternativas={'suporte técnico':'suporte ao cliente','backoffice administrativo':'backoffice'}
        q=alternativas.get(q,q)
    if site=='gupy':q,pagina,local=consulta_gupy(cursor)
    items=list((gupy if site=='gupy' else infojobs)(q,pagina,local))
    if not items:
        termos_locais=('suporte','administrativo','auxiliar administrativo','assistente administrativo')
        q=termos_locais[(cursor//2)%len(termos_locais)]
        pagina,local=1,True
        items=list((gupy if site=='gupy' else infojobs)(q,pagina,local))
    novas=tentativas=recuperadas=0
    conhecidas=filtradas=0
    db.execute('create table if not exists busca_local_revista(id integer primary key)')
    items.sort(key=lambda item:data_publicacao(item[4]) or 0,reverse=True)
    for url,title,modo,cidade,data in items:
        if not politica.janela() or politica.bloqueado(db,site) or not m.run.is_set() or m.stop.is_set() or tentativas>=10:break
        anterior=db.execute("select id,estado,analise from vagas where chave=? or url=?",(m.robo.chave_vaga(url),url)).fetchone()
        if anterior:
            conhecidas+=1
            if anterior['estado'] not in ('conferir','aguardando_resposta'):continue
            if json.loads(anterior['analise'] or '{}').get('local_faixa'):continue
            if tentativas>=3 or db.execute('select 1 from busca_local_revista where id=?',(anterior['id'],)).fetchone():continue
            if any(db.execute(sql,(anterior['id'],)).fetchone() for sql in (
                'select 1 from navegacao where id=?','select 1 from disparos where id=?','select 1 from provas where id=?',
            )):continue
        if not m.n.area_ampla(title) and not re.search(r"estagi|auxiliar (?:de )?(?:estoque|logistica|almoxarifado)",m.robo.norm(title)) and m.n.ordem_area(title)>=len(TERMOS) and not any(m.robo.norm(t) in m.robo.norm(title) for t in m.n.config()['titulo_precisa_ter']):continue
        if m.stop.wait(3) or not m.run.is_set():break
        tentativas+=1
        try:t,d,publicacao=detalhes(site,url)
        except urllib.error.HTTPError as e:
            if e.code in (404,410):continue
            raise
        except urllib.error.URLError as e:
            if 'getaddrinfo' not in str(e):raise
            m.log(db,site+' • endereço de vaga indisponível')
            continue
        except (ValueError,KeyError):continue
        d='\n'.join(filter(None,[modo,'Cidade: '+cidade if cidade else '',d]))
        if anterior:
            db.execute('insert or ignore into busca_local_revista values(?)',(anterior['id'],))
        if len(d)<100 or m.n.revisar_perfil(t,d) or m.n.fora_da_cidade(t,d):
            filtradas+=1
            continue
        if anterior:
            analise=m.n.analisar(t,d,m.n.config(),False)
            if analise['local_faixa'] not in (1,2) or not m.n.local_elegivel(analise) or analise['bloqueio'] or analise['nota']<40 or m.review(dict(titulo=t,descricao=d),analise):
                continue
            recuperadas+=db.execute("update vagas set estado='nova',descricao=?,titulo=? where id=? and estado in ('conferir','aguardando_resposta')",(d[:30000],t[:300],anterior['id'])).rowcount
            continue
        publicada=data_publicacao(data) or data_publicacao(publicacao)
        i=m.n.adicionar(db,url,t[:300],d[:30000])
        if i:
            db.execute('insert or ignore into origem(id,fonte,link,publicada,empresa) values(?,?,?,?,?)',(i,site,url,publicada,next((l[9:] for l in d.splitlines()[:3] if site=='infojobs' and l.startswith('Empresa: ')),None)))
            novas+=1
    return f'{q} • página {pagina} • {len(items)} links • {novas} novas • {recuperadas} recuperadas • {conhecidas} conhecidas • {filtradas} fora dos filtros'

def monitor(site):
    import cinco
    db=m.n.banco(m.DATA)
    while not m.stop.wait(2):
        if not m.run.is_set() or not politica.janela() or politica.bloqueado(db,site):continue
        row=db.execute('select proxima from agenda where fonte=?',(site,)).fetchone()
        if row and row[0]>time.time():
            if 'desconhecida' in m.status.get(site,''):
                anterior=db.execute('select * from agenda where fonte=?',(site,)).fetchone()
                m.status[site]=str(anterior[2])[:95]+' • próxima busca '+time.strftime('%H:%M',time.localtime(row[0]))
            continue
        key='pagina_gupy_curta' if site=='gupy' else 'pagina_'+site
        if not db.execute("select 1 from controle where k=? and v=?",(key+'_dia',cinco.dia())).fetchone():
            db.execute("insert or replace into controle values(?,0)",(key,))
            db.execute("insert or replace into controle values(?,?)",(key+'_dia',cinco.dia()))
        cursor=(db.execute('select v from controle where k=?',(key,)).fetchone() or [0])[0]
        delay=45 if site=='infojobs' else 90
        try:
            result=ciclo(db,site,cursor)
            politica.evento(db,site,'ok')
            if " • 0 novas • 0 recuperadas" in result:delay=30 if site=='infojobs' else 45
            db.execute('insert or replace into controle values(?,?)',(key,cursor+1))
        except Exception as e:
            politica.evento(db,site,str(getattr(e,'code','erro')))
            delay=120
            result=m.status[site] if politica.bloqueado(db,site) else 'Falha na busca • '+type(e).__name__
        m.status[site]=m.n.agora()+' • '+result
        m.log(db,site+' '+result)
        db.execute('insert or replace into agenda values(?,?,?)',(site,time.time()+delay,result))
    db.close()

def iniciar():
    for site in ('gupy','infojobs'):
        threading.Thread(target=monitor,args=(site,),daemon=True).start()

