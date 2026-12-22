import json, secrets, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import nucleo, robo
ROOT=Path(__file__).resolve().parent
TOKEN=secrets.token_urlsafe(24)

def allowed(url):
    u=urlparse(url); h=u.hostname or ''
    return not u.username and not u.password and u.netloc==h and u.scheme=='https' and any(h==d or h.endswith('.'+d) for d,_ in robo.SITES.values())

def answer(db,q,opts,url=''):
    """Use only answers explicitly approved in the local profile."""
    if nucleo.restrita(q):
        return {'manual': True}
    key = nucleo.chave_pergunta(q)
    approved = nucleo.perfil().get('respostas_aprovadas', {})
    value = approved.get(key)
    if not value:
        return {'manual': True}
    matches = [option for option in opts if robo.norm(option) == robo.norm(value)]
    if opts and len(matches) != 1:
        return {'manual': True}
    return {'answer': matches[0] if opts else value, 'perfil_aprovado': True}


def job_url(url):
    u=urlparse(url)
    return allowed(url) and any((u.hostname==d or u.hostname.endswith('.'+d)) and re.search(rx,u.path) for d,rx in robo.SITES.values())

def resposta_da_vaga(db,vid,q,opts,url):
    if nucleo.restrita(q):return {'manual':True}
    chave=nucleo.chave_pergunta(q)
    if db.execute("select 1 from sqlite_master where type='table' and name='respostas_por_vaga'").fetchone():
        row=db.execute("select resposta from respostas_por_vaga where id=? and url=? and pergunta=?",(vid,url,chave)).fetchone()
        if row and row[0] and (not opts or opts.count(row[0])==1):return {'answer':row[0],'perfil_aprovado':True}
    if chave in ('possui disponibilidade para inicio imediato','possui disponibilidade para atuacao pj','qual a sua pretensao salarial'):
        db.execute('create table if not exists respostas_por_vaga(id integer,url text,pergunta text,resposta text,primary key(id,url,pergunta))')
        row=db.execute('select resposta from respostas_por_vaga where id=? and url=? and pergunta=?',(vid,url,chave)).fetchone()
        if row and (not opts or row[0] in opts):return {'answer':row[0]}
        if chave!='qual a sua pretensao salarial':return {'manual':True}
    return answer(db,q,opts,url)

def fields(db,url,items):
    import base64
    import fluxo
    if not fluxo.site(url) or not job_url(url):raise ValueError("URL da vaga necessária")
    v=db.execute("select * from vagas where chave=?",(robo.chave_vaga(url),)).fetchone()
    if not v or v['estado']!='preparada':raise ValueError("Vaga sem preparação ou já processada")
    result=[]
    db.execute('create table if not exists caixas_pendentes(id integer, rotulo text, primary key(id,rotulo))')
    db.execute('delete from caixas_pendentes where id=?',(v['id'],))
    for f in items:
        q=str(f.get('question',''))[:600]
        if f.get('type')=='checkbox' and not f.get('filled') and not f.get('opcional'):
            escolha=str(f.get('choice') or '').strip()[:300]
            rotulo=' / '.join(dict.fromkeys(t for t in (q,escolha) if t))
            if rotulo:
                db.execute('insert or ignore into caixas_pendentes values(?,?)',(v['id'],rotulo))
        if f.get('type')=='checkbox' and not q and v['id']==1332 and url=='https://matrizeducacao.gupy.io/jobs/13034281':
            escolha=str(f.get('choice') or '').strip()
            outras=('ROCHA MIRANDA -','CAMPO GRANDE -','BANGU BASE (','BANGU PERFORMANCE (','TAQUARA -','RETIRO -','AMÉRICAS/RECREIO -','SÃO JOÃO DE MERITI -','NOVA IGUAÇU -','DUQUE DE CAXIAS -')
            if escolha.startswith(outras):
                result.append({'unidade_alternativa':escolha});continue
        if v['id']==1332 and url=='https://matrizeducacao.gupy.io/jobs/13034281' and f.get('type')=='checkbox':
            escolha=str(f.get('choice') or '').strip()
            if escolha and db.execute("select 1 from unidades_aprovadas where id=? and rotulo=?",(v['id'],escolha)).fetchone():
                result.append({'answer':escolha,'unidade_aprovada':True});continue
        if not q:result.append({});continue
        if f.get('type')=='file':
            if not re.fullmatch(r'(?:anexar |seu |anexe seu )?(?:curriculo|resume|cv)(?: em pdf)?',robo.norm(q).strip(' *:')):
                result.append({});continue
            p=ROOT/'dados'/'gerados'/str(v['id'])/'curriculo.pdf'
            from pypdf import PdfReader
            import hashlib
            version=json.loads((p.parent/'versao.json').read_text('utf8'))
            if version['url']!=v['url'] or version['sha256'][p.name]!=hashlib.sha256(p.read_bytes()).hexdigest():raise ValueError('Versão do PDF divergente')
            if nucleo.perfil()['nome'] not in PdfReader(p).pages[0].extract_text():raise ValueError('PDF inválido')
            result.append({'answer':'PDF','pdf':base64.b64encode(p.read_bytes()).decode()})
        else:
            resposta=resposta_da_vaga(db,v['id'],q,list(f.get('options',[]))[:50],url)
            if not resposta.get('answer') and f.get('type') in ('text','textarea') and not f.get('options') and not f.get('opcional') and not f.get('numeric'):
                chave=nucleo.chave_pergunta(q)
                profissional=re.search(r'\b(?:experiencia|conhecimento\w*|habilidade\w*|competencia\w*|excel|inventario|suporte|tecnologia|informatica|rotinas administrativas|inteligencia artificial|formacao|contribuir|interesse|motivacao|atividade\w*|rotina\w*|organizacao|documenta\w*|atendimento|planilha\w*|aprendizado)\b',chave)
                especifica=re.search(r'\b(?:empregador|admissao|desligamento|data|validade|quando|certifica\w*|renda|quant[oa]s?|beneficios|familiares?|indicacao)\b',chave)
                if profissional and not especifica and not nucleo.pessoal(q) and not resposta.get('manual'):
                    import gemini
                    row=db.execute("select rowid from perguntas where pergunta=?",(chave,)).fetchone()
                    if row:
                        texto=gemini.sugerir(db,row[0],chave).get('texto')
                        if texto:resposta={'answer':texto}
            if f.get('type')=='date' and resposta.get('answer'):
                from datetime import datetime
                try:
                    data=resposta['answer']
                    resposta={'answer':datetime.strptime(data,'%d/%m/%Y' if '/' in data else '%Y-%m-%d').date().isoformat()}
                except (ValueError,TypeError):resposta={'manual':True}
            if resposta.get('answer')=='Não tenho um número exato para informar.' and (f.get('numeric') or f.get('type') not in ('text','textarea')):
                nucleo.responder(db,q,usar_ia=False)
                resposta={}
            if not resposta.get('answer') and not f.get('opcional'):
                chave=nucleo.chave_pergunta(q)
                db.execute("insert or ignore into perguntas values(?,'','',NULL)",(chave,))
                db.execute('create table if not exists pergunta_vaga(id integer,pergunta text,primary key(id,pergunta))')
                db.execute('insert or ignore into pergunta_vaga values(?,?)',(v['id'],nucleo.chave_pergunta(q)))
            result.append(resposta)
    return result

def receipt(db,url,button):
    import motor,time
    if not re.fullmatch(r'https://www\.catho\.com\.br/vagas/[^/]+/\d+/?',url) or button!='CV enviado!':
        raise ValueError('Sem comprovante')
    v=db.execute('select * from vagas where url=?',(url,)).fetchone()
    if not v:raise ValueError('Vaga não registrada')
    i=v['id']
    if db.execute('select 1 from provas where id=?',(i,)).fetchone():return {'existente':i}
    p=ROOT/'dados'/f'catho-{i}-{time.time_ns()}.json'
    p.write_text(json.dumps(dict(url=url,elementos=[dict(tag='BUTTON',texto=button)])),encoding='utf8')
    db.execute('BEGIN IMMEDIATE')
    try:
        if not motor.catho(db,i,p):raise ValueError
        fills=db.execute("select t,respostas,cv,hash from preenchimentos where id=? order by rowid",(i,)).fetchall()
        if fills:
            cv=next((r['cv'] for r in reversed(fills) if r['cv']),None)
            db.execute("update provas set cv=?,respostas=? where id=? and respostas is null",(cv,json.dumps([dict(r) for r in fills]),i))
        if db.execute("select 1 from sqlite_master where name='navegacao'").fetchone():
            db.execute("update navegacao set situacao='enviada' where id=? and situacao in ('revisao','sem_formulario')",(i,))
            import fluxo
            fluxo.record(db,i,'comprovante','Catho • CV enviado! na URL da vaga')
        if v['estado'] not in ('entrevista','recusada'):nucleo.mudar(db,i,'enviada')
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {'confirmada':i}

class Handler(BaseHTTPRequestHandler):

    def end_headers(self):
        origin = self.headers.get("Origin", "")
        if origin.startswith("moz-extension://"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Vary", "Origin")
        super().end_headers()

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        if not origin.startswith("moz-extension://"):
            self.send_error(403)
            return
        if self.path not in ("/disparo","/prova","/coleta","/pair","/next","/progress","/filled","/receipt","/blocked","/ping", "/job", "/answers", "/queue"):
            self.send_error(404)
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        try:
            if self.headers.get('Authorization')!='Bearer '+TOKEN: self.send_error(403); return
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<150000: self.send_error(400); return
            x=json.loads(self.rfile.read(n)); url=x.get('url','')
            if self.path == "/ping":
                self.send_response(204);self.end_headers();return
            if self.path not in ('/next','/progress','/queue','/coleta','/disparo','/prova') and not allowed(url): self.send_error(403); return
            db=nucleo.banco(ROOT/'dados')
            try:
                if self.path in ('/disparo','/prova','/coleta'):
                    import cinco
                    out=cinco.operar(db,self.path,x)
                elif self.path in ('/next','/progress'):
                    import fluxo
                    out=fluxo.dispatch(db,self.path,x)
                elif self.path=='/queue':
                    rows=db.execute("SELECT id,url,titulo,nota,estado FROM vagas WHERE estado='preparada' ORDER BY CASE WHEN estado='conferir' THEN 1 ELSE 0 END, prioridade DESC LIMIT 200").fetchall()
                    out=[dict(v) for v in rows if allowed(v['url'])]
                elif self.path=='/answers':
                    import cinco
                    out=[{} for _ in x['fields'][:40]] if cinco.somente_busca(db) else fields(db,url,x['fields'][:40])
                elif self.path=='/filled':
                    import hashlib
                    v=db.execute("select id from vagas where chave=? and estado='preparada'",(robo.chave_vaga(url),)).fetchone()
                    if not v or not job_url(url):raise ValueError('Vaga inválida')
                    items=x['applied'][:40]
                    cv=digest=None
                    if any(a['type']=='file' for a in items):
                        path=ROOT/'dados'/'gerados'/str(v[0])/'curriculo.pdf'
                        cv=str(path)
                        digest=hashlib.sha256(path.read_bytes()).hexdigest()
                    db.execute("insert into preenchimentos values(?,?,?,?,?)",(v[0],nucleo.agora(),json.dumps(items),cv,digest))
                    out={'registrado':True}
                elif self.path=='/receipt':
                    out=receipt(db,url,x.get('button'))
                elif self.path=='/blocked':
                    import motor
                    name=next(k for k,(d,_) in robo.SITES.items() if urlparse(url).hostname.endswith(d))
                    motor.status[name]='Intervenção • '+('login' if x.get('reason')=='autenticacao' else 'verificação')
                    motor.log(db,name+' '+motor.status[name])
                    out={'manual':True}
                elif self.path=='/job':
                    import fluxo
                    if not fluxo.site(url) or not job_url(url):raise ValueError('Abra a página individual da vaga')
                    title=str(x['title'])[:300]; desc=str(x['description'])[:30000]
                    if len(desc)<100: raise ValueError('Descricao insuficiente')
                    vid=nucleo.adicionar(db,url,title,desc)
                    if vid is None:
                        row=db.execute('SELECT id FROM vagas WHERE chave=?',(robo.chave_vaga(url),)).fetchone()
                        if not row: raise ValueError('Descricao duplicada em outro link')
                        vid=row[0]
                    import fluxo
                    db.execute('insert or ignore into origem(id,fonte,link) values(?,?,?)',(vid,fluxo.site(url),url))
                    if x.get('data_publicacao'):
                        import busca,time
                        data=busca.data_publicacao(x['data_publicacao'])
                        if data and 0<data<=time.time():db.execute('update origem set publicada=? where id=? and publicada is null',(data,vid))
                    if fluxo.site(url)=='catho':
                        import busca
                        data=busca.data_catho(desc,nucleo.agora())
                        if data:db.execute('update origem set publicada=? where id=? and publicada is null',(data,vid))
                    nucleo.processar(db,nucleo.config(),False,somente=vid)
                    import motor
                    motor.reconsiderar_local_manual(db,vid)
                    v=db.execute('SELECT * FROM vagas WHERE id=?',(vid,)).fetchone()
                    out={'id':vid,'estado':v['estado'],'nota':v['nota'],'analise':json.loads(v['analise'])}
                    if x.get('prepare'):
                        if v['estado']=='preparada':
                            out['curriculo']=str(ROOT/'dados'/'gerados'/str(vid)/'curriculo.pdf')
                        elif v['estado'] in ('analisada','elegivel'):
                            out['curriculo']='Em fila para análise e preparação pelo controlador'
                else: self.send_error(404); return
            finally: db.close()
            b=json.dumps(out,ensure_ascii=False).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b)
        except Exception as e:
            import operacao
            operacao.registro(ROOT/'dados',type(e).__name__,etapa='ponte')
            self.send_error(500,'Erro na ponte local')

if __name__=='__main__':
    print('Use o atalho da central para conectar a extensão.',flush=True)
    ThreadingHTTPServer(('127.0.0.1',8766),Handler).serve_forever()

