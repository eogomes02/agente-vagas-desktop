import unittest,tempfile,json,shutil,time
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import cinco,fluxo,motor as m,central

class Cinco(unittest.TestCase):
 def test_resposta_por_vaga(self):
    import ponte
    with tempfile.TemporaryDirectory() as tmp:
        db=m.n.banco(Path(tmp))
        q='Possui disponibilidade para atuação PJ?'
        self.assertTrue(ponte.resposta_da_vaga(db,1,q,[],'a')['manual'])
        db.execute("insert into respostas_por_vaga values(1,'a','possui disponibilidade para atuacao pj','Sim')")
        self.assertEqual(ponte.resposta_da_vaga(db,1,q,[],'a')['answer'],'Sim')
        for vid,url in [(2,'a'),(1,'b')]:
            self.assertTrue(ponte.resposta_da_vaga(db,vid,q,[],url)['manual'])
        db.close()
 def test_condicoes_aprovadas(self):
    import ponte
    with tempfile.TemporaryDirectory() as tmp:
        db=m.n.banco(Path(tmp))
        for q in ['1. A remuneração prevista para esta posição é de R$ 2.190,00. Esse valor está de acordo com sua pretensão salarial? *','2. Você está ciente de que essa é uma posição 100% presencial? *','Aceita trabalhar presencialmente?', 'Aceita o salário de R$ 1.900,00?']:
            self.assertEqual(ponte.answer(db,q,['Sim','Não']),dict(answer='Sim',condicao_aprovada=True))
        for q in ['Aceita os termos?', 'Você aceita trabalhar presencialmente em Salvador?', 'Você aceita o salário e autoriza uso de dados?']:
            self.assertFalse(ponte.answer(db,q,['Sim','Não']).get('answer'))
        db.close()
 def test_nola_salva(self):
    with sync_playwright() as pw:
        b=pw.chromium.launch()
        p=b.new_page()
        p.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<main></main>'))
        p.goto('https://nola.gupy.io/candidates/applications/1/steps/2/curriculum')
        p.set_content('''<main><h1>Perguntas criadas pela empresa Nola</h1>
        <label><input type=radio disabled checked>Sim, já trabalhei diretamente com atendimento ao cliente</label>
        <input type=radio disabled><input type=radio disabled>
        Projeto usando inteligência artificial?<textarea disabled>Empresa de festas</textarea>
        Escala será 5x2 e passará a ser 12x36?
        <label><input type=radio disabled checked>Sim, estou de acordo e desejo continuar no processo.</label>
        <input type=radio disabled><button>Salvar e continuar</button></main>''')
        p.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        self.assertTrue(p.evaluate('avancarGupy(location.href,[],true)'))
        p.evaluate("document.querySelector('textarea').value='Empresa de festas e automação de candidaturas'")
        self.assertFalse(p.evaluate('avancarGupy(location.href,[],true)'))
        b.close()
 def test_respostas_locais(self):
    import ponte
    with tempfile.TemporaryDirectory() as tmp:
        db=m.n.banco(Path(tmp))
        with patch.object(m.n.ia,'pedir',side_effect=AssertionError):
            for q,v in [('quantas contas voce ja atendeu simultaneamente','7'),('onde voce encontrou essa vaga? (opcional)','Gupy'),('voce trabalha na empresa nola','Não')]:
                db.execute("insert into perguntas values(?,'','',?)",(q,v))
                self.assertEqual(ponte.answer(db,q+'?',[], 'https://nola.gupy.io/jobs/1').get('answer'),v)
                self.assertFalse(ponte.answer(db,q,['Outra'],'https://nola.gupy.io/jobs/1').get('answer'))
            self.assertEqual(ponte.answer(db,'Você trabalha na empresa Outra?',[]).get('answer'),'Não')
            self.assertEqual(ponte.answer(db,'Você recebeu indicação de alguém?',['Sim','Não']).get('answer'),'Não')
            self.assertEqual(ponte.answer(db,'Você trabalha atualmente?',[]).get('answer'),'Não')
            self.assertEqual(ponte.answer(db,'Quantas contas atendeu ao mesmo tempo?',[]).get('answer'),'7')
            self.assertEqual(ponte.answer(db,'Quantos clientes você já atendeu?',[]).get('answer'),'Não tenho um número exato para informar.')
            self.assertFalse(ponte.answer(db,'Quantos clientes você já atendeu?',['5']).get('answer'))
            self.assertFalse(ponte.answer(db,'Você já trabalhou na empresa Outra?',[]).get('answer'))
            self.assertFalse(ponte.answer(db,'onde voce encontrou essa vaga? (opcional)',[],'https://www.infojobs.com.br').get('answer'))
        db.close()
 def test_tentativas_e_confirmacoes(self):
    with tempfile.TemporaryDirectory() as tmp,patch.object(m,'DATA',Path(tmp)):
        db=m.n.banco(m.DATA)
        m.init(db)
        fluxo.init(db)
        db.executemany('insert into disparos values(?,?,?)',[(1,cinco.dia(),'a'),(2,cinco.dia(),'b'),(3,'2000-01-01','c')])
        # Uma prova de hoje pode vir de uma tentativa anterior.
        db.executemany('insert into provas values(?,?,?,?,?,?,?)',[
            (3,time.time(),'https://example.invalid/3','teste','hash',None,None),
            (4,0,'https://example.invalid/4','teste','hash',None,None)])
        s=central.snapshot(db)
        self.assertEqual((s['tentativas'],s['hoje'],s['confirmadas']),(2,1,2))
        self.assertEqual(s['resumo_diario'],'confirmadas 1 • tentativas 2')
        db.close()

 def test_envio(self):
    self.enterContext(patch('politica.janela',return_value=True))
    self.enterContext(patch('politica.liberado',return_value=True))
    with tempfile.TemporaryDirectory() as tmp,patch.object(m,'DATA',Path(tmp)),sync_playwright() as pw:
        db=m.n.banco(m.DATA)
        m.init(db)
        fluxo.init(db)
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.route('**/*',lambda r:r.fulfill(content_type='text/html; charset=utf-8',body='<main><button>Enviar candidatura</button></main>'))
        for url,label in [('https://www.catho.com.br/vagas/teste/123','CV enviado!'),('https://www.infojobs.com.br/vaga-de-suporte__123.aspx','Candidatura realizada'),('https://empresa.gupy.io/jobs/123','Inscrição realizada')]:
            i=m.n.adicionar(db,url,'Suporte',url+' Atendimento de chamados Windows')
            db.execute("update vagas set estado='preparada',analise=? where id=?",(json.dumps(dict(modalidade='remota',geografia='compativel')),i))
            path=m.DATA/'gerados'/str(i)
            from preparar_testes import fixture
            fixture(path)
            v=json.loads((path/'versao.json').read_text('utf8'))
            v.update(id=i,url=url)
            (path/'versao.json').write_text(json.dumps(v),'utf8')
            j=fluxo.dispatch(db,'/next',{})
            self.assertEqual(j['url'],url)
            page.goto(url)
            page.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
            page.evaluate("""label=>{let b=document.querySelector('button');b.onclick=()=>b.textContent=label;b.insertAdjacentHTML('afterend','<input type=checkbox>')}""",label)
            self.assertFalse(page.evaluate("j=>acaoFinal(j.url,j.site,'check')",j))
            page.locator('input').evaluate('e=>e.remove()')
            self.assertTrue(page.evaluate("j=>acaoFinal(j.url,j.site,'check')",j))
            cinco.operar(db,'/disparo',j)
            with self.assertRaises(ValueError):cinco.operar(db,'/disparo',j)
            self.assertTrue(page.evaluate("j=>acaoFinal(j.url,j.site,'click')",j))
            proof=page.evaluate("j=>acaoFinal(j.url,j.site,'proof')",j)
            self.assertEqual(proof,label)
            with self.assertRaises(ValueError):cinco.operar(db,'/prova',dict(j,label='OK'))
            cinco.operar(db,'/prova',dict(j,label=proof))
            fluxo.dispatch(db,'/progress',dict(j,status='enviada'))
        self.assertEqual(cinco.hoje(db),3)
        self.assertEqual(cinco.usadas(db),3)
        self.assertFalse(cinco.limite(db))
        self.assertFalse(fluxo.site('https://himalayas.app/companies/demo/jobs/123'))
        browser.close()
        db.close()

class Abertura(unittest.TestCase):
 def test_prova_catho_fora_do_formulario(self):
    with sync_playwright() as pw:
        b=pw.chromium.launch()
        pg=b.new_page()
        pg.set_content('<main><h1>Suporte</h1><div id="form-apply-simple"></div><button><span>CV enviado!</span></button></main>')
        pg.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        fn="titulo=>acaoFinal(location.href,'catho','proof',titulo)"
        self.assertEqual(pg.evaluate(fn,'Suporte'),'CV enviado!')
        self.assertFalse(pg.evaluate(fn,'Outra vaga'))
        pg.evaluate("""document.querySelector('button').insertAdjacentHTML('beforebegin','<h2>Vagas similares</h2>')""")
        self.assertFalse(pg.evaluate(fn,'Suporte'))
        pg.evaluate("""document.body.innerHTML='<main></main><div class="modal show"><textarea></textarea><button id="btnKillerQuestionsAccept">CONCLUIR CANDIDATURA</button></div>'""")
        self.assertFalse(pg.evaluate("acaoFinal(location.href,'infojobs','check')"))
        pg.fill('textarea','Resposta de teste')
        self.assertTrue(pg.evaluate("acaoFinal(location.href,'infojobs','check')"))
        pg.evaluate("""document.querySelector('.modal').insertAdjacentHTML('beforeend','<p>Declaro estar ciente</p>')""")
        self.assertFalse(pg.evaluate("acaoFinal(location.href,'infojobs','check')"))
        b.close()

 def test_abertura_sem_disparo(self):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.set_content('<main id="form-apply-simple"></main>')
        page.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        page.evaluate("window.clicks=0;document.addEventListener('click',()=>window.clicks++)")
        def html(content):
            page.locator('main').evaluate('(e,s)=>e.innerHTML=s',content)
        def final(site):
            return page.evaluate("s=>acaoFinal(location.href,s,'check')",site)
        for site in ('infojobs','gupy'):
            for label in ('Candidatar-me','Candidatar-se','Candidate-se','Quero me candidatar'):
                html(f'<button>{label}</button>')
                self.assertFalse(final(site))
                self.assertTrue(page.evaluate('s=>abrirCandidatura(location.href,s)',site))
            html('<button>Concluir candidatura</button>')
            self.assertTrue(final(site))
        html('<button>Quero me candidatar</button>')
        self.assertTrue(final('catho'))
        self.assertFalse(page.evaluate("abrirCandidatura(location.href,'catho')"))
        html('<button>Candidatar-me</button>')
        self.assertFalse(final('catho'))
        link='<a class="js_btApplyVacancy" href="javascript:void(0)">Candidatar-me</a>'
        html(link)
        self.assertFalse(final('infojobs'))
        self.assertFalse(page.evaluate("abrirCandidatura('outra','infojobs')"))
        self.assertTrue(page.evaluate("abrirCandidatura(location.href,'infojobs')"))
        for content in (link+link,'<a href="#fora">Candidatar-me</a>','<button disabled>Candidate-se</button>'):
            html(content)
            self.assertFalse(page.evaluate("abrirCandidatura(location.href,'infojobs')"))
        self.assertEqual(page.evaluate('window.clicks'),9)
        browser.close()

 def test_questionario_e_prova_por_candidatura(self):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        p=browser.new_page()
        p.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<main></main>'))
        p.goto('https://www.infojobs.com.br/vaga-de-teste__123.aspx')
        p.set_content('<div class="modal"><p>Quantas contas?</p><div><textarea placeholder="Escreva a sua resposta aqui"></textarea></div><button id="btnKillerQuestionsAccept">Enviar candidatura</button></div>')
        p.add_script_tag(content=Path('extensao/form.js').read_text('utf8'))
        self.assertEqual(p.evaluate('inspectPage().fields[0].question'),'Quantas contas?')
        p.evaluate('''document.body.innerHTML='<div class="modal"><h2>Perguntas</h2><p id="q">Quantas contas?</p><textarea aria-labelledby="q"></textarea><button>Enviar candidatura</button></div>' ''')
        self.assertEqual(p.evaluate('inspectPage().fields[0].question'),'Quantas contas?')
        self.assertEqual(p.evaluate("inspectPage([{answer:'7'}],inspectPage()).count"),1)
        p.goto('https://jdrel.gupy.io/candidates/applications/123/steps/2/result')
        p.goto('https://jdrel.gupy.io/candidates/applications/123/steps/2/curriculum')
        p.set_content('<main><h1>Perguntas criadas pela empresa Teste</h1><h2>1. Excel?</h2><input type=radio checked disabled><input type=radio disabled><h2>2. Curso?</h2><textarea disabled>ADS</textarea>As respostas não poderão ser editadas depois.<button>Salvar e continuar</button></main>')
        p.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        self.assertTrue(p.evaluate('avancarGupy(location.href,[],true)'))
        p.evaluate("document.querySelector('textarea').value=''")
        self.assertFalse(p.evaluate('avancarGupy(location.href,[],true)'))
        p.evaluate("document.querySelector('textarea').value='ADS';document.querySelector('h2').innerText='1. PcD?'")
        self.assertFalse(p.evaluate('avancarGupy(location.href,[],true)'))
        p.set_content('<main><h1>Perguntas criadas pela empresa Teste</h1><button>Salvar e continuar</button></main>')
        p.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        self.assertTrue(p.evaluate('avancarGupy(location.href,[],true)'))
        p.evaluate("document.querySelector('main').append(document.createElement('input'))")
        self.assertFalse(p.evaluate('avancarGupy(location.href,[],true)'))
        p.set_content('''<main><form>Salvar e continuar<textarea>Não fui</textarea></form></main>
        <div role="dialog"><h2>Apresente-se!</h2><button>Personalizar candidatura</button><button id="dialog-give-up-personalization-step">Finalizar candidatura</button></div>''')
        p.add_script_tag(content=Path('extensao/form.js').read_text('utf8'))
        p.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        self.assertFalse(p.evaluate('inspectPage().form'))
        self.assertTrue(p.evaluate("acaoFinal(location.href,'gupy','check')"))
        p.set_content('<h2>Candidatura finalizada!</h2>')
        p.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        for app,ok in [('123',True),('124',False)]:
            self.assertEqual(bool(p.evaluate("url=>acaoFinal(url,'gupy','proof')",f'https://jdrel.gupy.io/candidates/applications/{app}/steps/1/form')),ok)
        browser.close()
 def test_abertura_infojobs_anuncios_relacionados(self):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<main></main>'))
        page.goto('https://www.infojobs.com.br/vaga-de-teste__123.aspx')
        page.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
        for href,ok in [('javascript:void(0)',True),('https://example.org',False)]:
            page.set_content(f'<main><div class="modal"><form id="KillerQuestionsForm"><textarea required>Sim</textarea></form><a href="{href}" id="btnKillerQuestionsAccept">CONCLUIR CANDIDATURA</a></div></main>')
            page.add_script_tag(content=Path('extensao/cinco.js').read_text('utf8'))
            self.assertEqual(page.evaluate("acaoFinal(location.href,'infojobs','check')"),ok)
        page.evaluate("document.body.innerHTML='<main></main><h3>Você se candidatou à vaga Suporte</h3>'")
        self.assertEqual(page.evaluate("acaoFinal(location.href,'infojobs','proof','Suporte')"),'Você se candidatou à vaga Suporte')
        self.assertFalse(page.evaluate("acaoFinal(location.href,'infojobs','proof','Outra')"))
        page.evaluate("document.querySelector('h3').remove()")
        for ids,esperado in [([222,123],'123'),([222],None),([123,123],None)]:
            page.evaluate('''ids=>{
              window.alvo=null
              document.querySelector('main').innerHTML=ids.map(id=>'<a href="javascript:void(0)" data-iv="'+id+'">Candidatar-me</a>').join('')
              document.onclick=e=>window.alvo=e.target.dataset.iv
            }''',ids)
            self.assertFalse(page.evaluate("acaoFinal(location.href,'infojobs','check')"))
            self.assertEqual(page.evaluate("abrirCandidatura(location.href,'infojobs')"),bool(esperado))
            self.assertEqual(page.evaluate('window.alvo'),esperado)
        browser.close()

class Prioridade(unittest.TestCase):
 def setUp(self):
    self.enterContext(patch("politica.janela",return_value=True))
    self.enterContext(patch("politica.liberado",return_value=True))
    tmp=tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    self.enterContext(patch.object(m,'DATA',Path(tmp.name)))
    self.enterContext(patch.object(fluxo,'valid',return_value=True))
    self.db=m.n.banco(m.DATA)
    self.addCleanup(self.db.close)
    m.init(self.db)
    fluxo.init(self.db)

 def vaga(self,i,site='catho',faixa=0,titulo='Suporte técnico',nota=80,data=1):
    url={'catho':f'https://www.catho.com.br/vagas/teste/{i}',
         'infojobs':f'https://www.infojobs.com.br/vaga-de-teste__{i}.aspx',
         'linkedin':f'https://www.linkedin.com/jobs/view/{i}/',
         'indeed':f'https://br.indeed.com/viewjob?jk=teste{i}',
         'gupy':f'https://empresa.gupy.io/jobs/{i}'}[site]
    vid=m.n.adicionar(self.db,url,titulo,str(i))
    a=dict(geografia='compativel',modalidade='presencial/hibrida' if faixa else 'remota',local_faixa=faixa)
    self.db.execute("update vagas set estado='preparada',nota=?,analise=? where id=?",(nota,json.dumps(a),vid))
    self.db.execute('insert into origem(id,publicada) values(?,?)',(vid,data))
    return vid

 def proxima(self):
    return fluxo.dispatch(self.db,'/next',{})

 def concluir(self,j,disparo=False):
    if disparo:cinco.operar(self.db,'/disparo',j)
    fluxo.dispatch(self.db,'/progress',dict(j,status='incerto' if disparo else 'revisao'))

 def test_memoria_reutilizavel(self):
    import ponte
    q="1. Como organiza documentos?"
    ponte.answer(self.db,q,[])
    self.db.execute("update perguntas set aprovada='Por data'")
    self.assertEqual(ponte.answer(self.db,"3) Como organiza documentos?",["POR DATA"])['answer'],"POR DATA")
    self.assertFalse(ponte.answer(self.db,q,["Outro"]).get('answer'))
    self.assertTrue(ponte.answer(self.db,"Nome da sua mãe",[])['manual'])
    self.assertFalse(ponte.answer(self.db,"Conhece parentes nesta empresa?",[]).get('answer'))

 def test_estagio(self):
    self.assertTrue(m.n.estagio_ads('Estágio TI','Análise e Desenvolvimento de Sistemas desde o 1º período'))
    self.assertFalse(m.n.estagio_ads('Estágio TI','ADS a partir do 3º semestre'))
    self.assertFalse(m.n.estagio_ads('Estágio','Cursando medicina'))
    self.assertTrue(m.n.revisar_perfil('Assistente de TI','Cursando ADS a partir do 2o período'))

 def test_infojobs_confirma_abertura(self):
    self.vaga(1,'infojobs')
    j=self.proxima()
    for label in ('Você já se candidatou','Você se candidatou à vaga Outra'):
        with self.assertRaises(ValueError):cinco.operar(self.db,'/prova',dict(j,abertura=True,label=label))
    for _ in range(2):cinco.operar(self.db,'/prova',dict(j,abertura=True,label='Você se candidatou à vaga '+j['titulo']))
    fluxo.dispatch(self.db,'/progress',dict(j,status='enviada'))
    self.assertEqual((cinco.hoje(self.db),cinco.usadas(self.db)),(1,1))
    self.assertFalse(self.proxima())

 def test_manual_uma_vez(self):
    self.vaga(1,'gupy')
    j=self.proxima()
    self.concluir(j)
    with self.assertRaises(ValueError):cinco.operar(self.db,'/prova',dict(j,manual=True,label='Continuar'))
    for _ in range(2):cinco.operar(self.db,'/prova',dict(j,manual=True,label='Candidatura finalizada!'))
    self.assertEqual((cinco.hoje(self.db),cinco.usadas(self.db)),(1,1))

 def test_infojobs_aviso_de_candidatura_anterior_fora_do_main(self):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.route('**/*',lambda r:r.fulfill(content_type='text/html; charset=utf-8',body='<main>Outras vagas similares</main><div role="alert">Você já se candidatou à esta vaga.</div><button>Candidatar-me</button>'))
        page.goto('https://www.infojobs.com.br/vaga-de-suporte__123123.aspx')
        page.add_script_tag(content=Path('extensao/form.js').read_text('utf8'))
        self.assertTrue(page.evaluate('inspectPage().already'))
        browser.close()

 def test_coleta_assistida_localizada_e_indeed_smartapply(self):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        page.route('**/*',lambda r:r.fulfill(content_type='text/html; charset=utf-8',body='<main></main>'))
        dados=[
            ('https://br.linkedin.com/jobs/view/assistente-de-ti-4486325263',
             'https://www.linkedin.com/jobs/view/4486325263/', ''),
            ('https://br.indeed.com/viewjob?jk=c345f65a1bf9a345',
             'https://br.indeed.com/viewjob?jk=c345f65a1bf9a345',
             '<a href="https://smartapply.indeed.com/beta/indeedapply/form">Candidatar-se com o Indeed</a>'),
        ]
        for pagina,original,botao in dados:
            page.goto(pagina)
            page.set_content('<main><h1>Técnico de Suporte</h1><div id="jobDescriptionText">'+('Suporte a usuários e manutenção de equipamentos. '*4)+'</div>'+botao+'</main>')
            for f in ('form','nativas'):
                page.add_script_tag(content=Path('extensao/'+f+'.js').read_text('utf8'))
            out=page.evaluate('x=>nativaPagina(x,canonVaga,inspectPage)',dict(mode='scan',url=original,coletaManual=True))
            self.assertEqual(out.get('title'),'Técnico de Suporte')
            self.assertGreaterEqual(len(out['description']),100)
        browser.close()

 def test_indeed_lista_jobkey_para_vaga_individual(self):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        busca='https://br.indeed.com/jobs?q=assistente+ti'
        page.route('**/*',lambda r:r.fulfill(content_type='text/html; charset=utf-8',body='<a href="/jobs?jobKey=7507d61970a9de8a">Assistente de TI III</a>'))
        page.goto(busca)
        for f in ('form','nativas'):
            page.add_script_tag(content=Path('extensao/'+f+'.js').read_text('utf8'))
        urls=page.evaluate('url=>nativaPagina({url,mode:"list"},canonVaga,inspectPage).urls',busca)
        self.assertEqual(urls,['https://br.indeed.com/viewjob?jk=7507d61970a9de8a'])
        browser.close()

 def test_nativas(self):
    with sync_playwright() as pw:
        b=pw.chromium.launch()
        p=b.new_page()
        p.route('**/*',lambda r:r.fulfill(content_type='text/html',body='<main><h1>TI</h1></main>'))
        for site,url,btn in [('linkedin','https://www.linkedin.com/jobs/view/123/','<button class="jobs-apply-button">Candidatura simplificada</button>'),('indeed','https://br.indeed.com/viewjob?jk=123456','<button id="indeedApplyButton">Candidate-se agora</button>')]:
            self.assertEqual(fluxo.site(url),site)
            p.goto(url)
            for f in ['form','nativas']:p.add_script_tag(content=Path('extensao/'+f+'.js').read_text('utf8'))
            def action(mode,opened=False):
                return p.evaluate('x=>nativaPagina(x,canonVaga,inspectPage)',dict(url=url,opened=opened,mode=mode))
            if site=='linkedin':
                search='https://www.linkedin.com/jobs/search/'
                p.evaluate("s=>{history.replaceState({},'',s);document.querySelector('main').innerHTML='<div data-occludable-job-id=123>Vaga</div>'}",search)
                self.assertEqual(p.evaluate('url=>nativaPagina({url,mode:"list"},canonVaga,inspectPage).urls',search),[url])
                p.evaluate("s=>history.replaceState({},'',s)",url)
            for link in ['https://evil.example/jobs/1' ,'https://a.gupy.io.evil.com/jobs/1','https://a.gupy.io/jobs/1?redirect=https://evil.com','https://a.gupy.io@evil.com/jobs/1','https://www.linkedin.com/redir/redirect?url=x']:
                self.assertFalse(p.evaluate('s=>canonVaga(s)',link))
            for link in ['https://a.gupy.io/jobs/1','https://www.catho.com.br/vagas/teste/2','https://www.infojobs.com.br/vaga-de-ti__4.aspx','https://bad.example/']:
                p.evaluate("""s=>document.querySelector('main').innerHTML='<a class="jobs-apply-button" id="indeedApplyButton" href="'+s+'">Aplicar</a>'""",link)
                self.assertEqual(action('scan').get('dest'),link if fluxo.site(link) else None)
                self.assertFalse(action('open'))
            p.evaluate("s=>document.querySelector('main').innerHTML=s",btn)
            self.assertFalse(action('open'))
            p.evaluate("""()=>document.body.insertAdjacentHTML('beforeend','<div role="dialog"><h2>Minha candidatura</h2><button>Enviar candidatura</button></div>')""")
            self.assertFalse(action('check',True))
            self.assertFalse(action('click',True))
            p.evaluate("""()=>document.querySelector('[role=dialog]').insertAdjacentHTML('beforeend','<label><input type=checkbox required>Aceito</label>')""")
            self.assertFalse(action('check',True))
            p.evaluate("""()=>document.querySelector('h2').innerText='Candidatura enviada!'""")
            self.assertFalse(action('proof',True))
        b.close()

 def test_localidade(self):
    casos=[('Presencial em Penha',1,'Penha'),('Híbrida - Centro',2,'Centro'),
           ('Presencial em Barra da Tijuca',3,'Barra da Tijuca'),('Presencial em Niterói',0,''),
           ('Presencial',0,''),('Remota Brasil',0,''),('Presencial no Centro de Niterói',0,''),
           ('Híbrida em VILA DA PENHA',1,'Vila da Penha'),('Presencial em Rio de Janeiro',3,'')]
    for i,(descricao,faixa,bairro) in enumerate(casos):
        with self.subTest(descricao=descricao):
            vid=m.n.adicionar(self.db,f'https://www.catho.com.br/vagas/teste/{i}','Suporte técnico',descricao)
            self.assertTrue(m.step(self.db))
            ok=faixa in (1,2,3) or descricao=='Remota Brasil'
            if ok:self.assertTrue(m.step(self.db))
            v=self.db.execute('select * from vagas where id=?',(vid,)).fetchone()
            a=json.loads(v['analise'])
            self.assertEqual((a['local_faixa'],a['bairro_detectado']),(faixa,bairro))
            self.assertEqual(v['estado'],'elegivel' if ok else 'descartada' if 'Niterói' in descricao else 'conferir')
            self.assertEqual(bool(fluxo.impedimento(dict(v,link=None),time.time())),not ok)
            m.n.mudar(self.db,vid,'conferir')

 def test_bairros(self):
    for faixa in (1,2):
        for bairro in m.n.BAIRROS[faixa]:
            texto='Híbrida em '+m.robo.norm(bairro).upper()
            self.assertEqual(m.n.proximidade('Help desk',texto),(faixa,bairro))
    self.assertEqual(m.n.proximidade('Suporte - Penha','Cidade: Campos dos Goytacazes - RJ'),(0,''))
    self.assertEqual(m.n.proximidade('Centro de atendimento','Presencial'),(0,''))
    self.assertEqual(m.n.proximidade('Suporte','Presencial no estado do Rio de Janeiro'),(0,''))

 def test_retomada_antes_de_disparo(self):
    self.vaga(1,'infojobs')
    j=self.proxima()
    fluxo.dispatch(self.db,'/progress',dict(j,status='sem_formulario',detail='Ação nativa necessária • Candidatar-me'))
    nova=self.proxima()
    self.assertNotEqual(j['nonce'],nova['nonce'])
    fluxo.dispatch(self.db,'/progress',dict(nova,status='sem_formulario',detail='Ação nativa necessária • Candidatar-me'))
    self.assertFalse(self.proxima())

 def test_login_nao_repete_incerto(self):
    self.vaga(1,'gupy')
    j=self.proxima()
    fluxo.dispatch(self.db,'/progress',dict(j,status='autenticacao'))
    self.assertFalse(self.proxima())
    fluxo.dispatch(self.db,'/progress',dict(j,status='login_concluido'))
    novo=self.proxima()
    self.concluir(novo,True)
    self.assertFalse(self.proxima())
    with self.assertRaises(ValueError):fluxo.dispatch(self.db,'/progress',dict(novo,status='login_concluido'))

 def test_reavaliacao_so_descarte_antigo_sem_tentativa(self):
    for i in range(1,5):
        self.vaga(i)
        self.db.execute("update origem set fonte='catho' where id=?",(i,))
        self.db.execute("update vagas set estado='descartada',descricao=?,analise=? where id=?",
            ('Presencial em Penha. Suporte Windows '+str(i),json.dumps(dict(bloqueio=['modalidade presencial ou hibrida'])),i))
    self.db.execute("insert into disparos values(2,?,'b')",(cinco.dia(),))
    self.db.execute("update vagas set estado='incerto' where id=3")
    self.db.execute("update vagas set descricao='Presencial em Niterói' where id=4")
    m.reavaliar_rio(self.db)
    self.assertEqual([r[0] for r in self.db.execute("select estado from vagas order by id")],
                     ['nova','descartada','incerto','descartada'])

 def test_recibo_tardio_sem_reenvio(self):
    self.vaga(1)
    j=self.proxima()
    self.concluir(j,True)
    self.db.execute("update navegacao set ultimo=ultimo-120")
    consulta=dict(site='catho',conferir_prova=True)
    self.assertEqual(cinco.operar(self.db,'/coleta',consulta)['pendentes'][0]['id'],j['id'])
    self.assertFalse(self.proxima())
    with self.assertRaises(ValueError):cinco.operar(self.db,'/prova',dict(j,label='Candidatar-me'))
    cinco.operar(self.db,'/prova',dict(j,label='CV enviado!'))
    self.assertEqual(cinco.hoje(self.db),1)
    self.assertEqual(cinco.usadas(self.db),1)
    self.assertEqual(cinco.operar(self.db,'/coleta',consulta)['pendentes'],[])
    self.assertFalse(self.proxima())

 def test_restricoes(self):
    for texto in ('CNH obrigatória','Exige carro próprio','Residir em Niterói','Escala incompatível'):
        a=m.n.analisar('Help Desk','Presencial em Penha. '+texto,m.n.config(),False)
        self.assertTrue(a['bloqueio'] or not m.n.local_elegivel(a),texto)

 def test_filtro_curriculo(self):
    for titulo,descricao in [('Auxiliar administrativo DHO','Excel, documentos e treinamento'),('Atendimento publicitário','Windows e Excel'),('Auxiliar administrativo','Metas de vendas. Excel e documentos'),('Atendente','Atendimento ao cliente'),('Suporte técnico','Inglês avançado obrigatório')]:
        self.assertTrue(m.n.revisar_perfil(titulo,descricao))
    for titulo,descricao in [('Auxiliar administrativo','Controle de documentos e planilhas Excel'),('Help desk','Atendimento de chamados'),('Técnico de informática','Manutenção de computadores')]:
        self.assertFalse(m.n.revisar_perfil(titulo,descricao))
    self.vaga(1,titulo='Auxiliar Administrativo DHO',nota=100)
    self.assertFalse(self.proxima())
 def test_respostas_aprovadas(self):
    import ponte
    for q,r in [('1. Qual sua pretensão salarial? *','2000'),('2. Qual sua última remuneração? *','1900'),('4. Qual foi o valor da sua última remuneração?','1900'),('1. Relate brevemente seu conhecimento com atividades de Treinamento e Desenvolvimento *','Não tenho experiência em Treinamento e Desenvolvimento.')]:
        self.assertEqual(ponte.answer(self.db,q,[]).get('answer'),r)
    self.assertFalse(ponte.answer(self.db,'Qual sua última remuneração e benefícios?',[]).get('answer'))
 def test_resposta_isolada(self):
    import ponte
    url='https://teste.gupy.io/jobs/1234'
    self.db.execute('create table if not exists respostas_por_vaga(id integer,url text,pergunta text,resposta text,primary key(id,url,pergunta))')
    self.db.execute("insert into respostas_por_vaga values(1,?,'curso especifico','ADS')",(url,))
    self.assertEqual(ponte.resposta_da_vaga(self.db,1,'Curso específico?',[],url)['answer'],'ADS')
    self.assertNotEqual(ponte.resposta_da_vaga(self.db,2,'Curso específico?',[],url).get('answer'),'ADS')
 def test_ordem(self):
    self.vaga(1,nota=99)
    self.vaga(2,faixa=3,nota=90)
    self.vaga(3,faixa=1,titulo='Atendimento',nota=98)
    self.db.execute("update vagas set descricao='Atendimento de chamados e suporte a usuarios Windows' where id=3")
    self.vaga(4,faixa=1,nota=50,data=5)
    self.vaga(5,faixa=1,nota=50,data=7)
    self.vaga(6,faixa=1,nota=60)
    for i in (5,4,6,3,2,1):
        j=self.proxima()
        self.assertEqual(j['id'],i)
        self.assertFalse(self.proxima())
        self.concluir(j)

 def test_somente_busca_nao_reserva_ou_abre_formulario(self):
    self.vaga(1,'infojobs')
    self.db.execute("insert into controle values('somente_busca',1)")
    self.assertEqual(self.proxima(),{})
    self.assertFalse(cinco.operar(self.db,'/coleta',dict(site='infojobs',autorizar_abertura='nonce'))['permitido'])
    self.assertIn('url',cinco.operar(self.db,'/coleta',dict(site='indeed',cursor=0)))
    snap=central.snapshot(self.db)
    self.assertTrue(snap['somente_busca'])
    self.assertEqual(snap['vagas'][0]['fila'],'enviar manualmente')

 def test_manual_sem_reserva(self):
    for i,site in enumerate(('linkedin','indeed'),1):
        self.vaga(i,site)
        self.assertIs(m.n.config()['envio_automatico'][site],False)
        self.assertIn('url',cinco.operar(self.db,'/coleta',dict(site=site,cursor=0)))
    self.assertEqual(self.proxima(),{})
    self.assertEqual(self.db.execute('select count(*) from navegacao').fetchone()[0],0)
    self.assertEqual([v['fila'] for v in central.snapshot(self.db)['vagas']],['enviar manualmente']*2)

 def test_vaga_compativel_proxima_antes_de_ti_distante(self):
    self.vaga(1,faixa=1,titulo='Atendimento',nota=99,data=10)
    self.db.execute("update vagas set descricao='Atendimento de chamados e suporte a usuarios Windows' where id=1")
    self.vaga(2,'gupy',faixa=2,nota=45,data=1)
    j=self.proxima()
    self.assertEqual(j['id'],1)
    self.concluir(j)
    self.assertEqual(self.proxima()['id'],2)

 def test_filtros_finais(self):
    for t in ['Desenvolvedor Fullstack','Vendedor','Atendimento Publicitário','Controladoria Jurídica','Estágio TI','Suporte PJ','Jovem Aprendiz administrativo']:
        self.assertTrue(m.n.analisar(t,'Remoto Brasil Windows Excel',m.n.config(),False)['bloqueio'],t)
    for t in ['Assistente Administrativo','Técnico de Suporte','Auxiliar de TI']:
        self.assertFalse(m.n.filtro(t,'Temporário. Salário R$ 1.500,00'))
        self.assertTrue(m.n.filtro(t,'Salário: R$ 1.499,99'))
    self.assertTrue(m.n.fora_da_cidade('Suporte','Presencial em Niterói'))
    self.vaga(1,faixa=3)
    self.assertEqual(self.proxima()["id"],1)

 def test_empresa_e_duplicata(self):
    for i,site,t in [(1,'gupy','Suporte técnico'),(2,'infojobs','Suporte técnico'),(3,'catho','Help Desk'),(4,'catho','Assistente Administrativo')]:
        self.vaga(i,site,titulo=t,data=10-i)
        self.db.execute("update vagas set descricao='Empresa: ACME' where id=?",(i,))
    for i in [2,3]:
        j=self.proxima()
        self.assertEqual(j['id'],i)
        self.concluir(j,True)
    self.assertFalse(self.proxima())

 def test_perguntas_agrupadas(self):
    import ponte
    for i in (1,2):
        self.vaga(i)
        j=self.proxima()
        ponte.fields(self.db,j['url'],[dict(question=str(i)+'. Como prioriza tarefas? *',type='text'),dict(question='CPF',type='text')])
        self.concluir(j)
    snap=central.snapshot(self.db)
    self.assertEqual(snap['perguntas'][0]['repeticoes'],2)
    self.assertEqual(snap['manuais'][0]['pergunta'],'cpf')
    for q in ['1. CPF *','RG','Gênero','Raça','Orientação','Religião','Aceito os termos','Deficiência','Autorizo compartilhar']:
        self.assertFalse(ponte.answer(self.db,q,[]).get('answer'))
    for q,val in [('Possui disponibilidade para viajar?','Não'),('Disponibilidade aos fins de semana e feriados','Sim'),('Já trabalhou conosco?','Não'),('Possui parentes na empresa?','Não')]:
        self.assertEqual(ponte.answer(self.db,q,[])['answer'],val)

 def test_tardia_outros_sites(self):
    for i,site in enumerate(['infojobs','gupy'],1):
        self.vaga(i,site)
        j=self.proxima()
        self.concluir(j,True)
        self.db.execute("update navegacao set ultimo=ultimo-86400,situacao='interrompida' where id=?",(i,))
        self.db.execute("update disparos set dia='2020-01-01' where id=?",(i,))
        self.assertFalse(self.proxima())
        self.assertEqual(cinco.operar(self.db,'/coleta',dict(site=site,conferir_prova=True))['pendentes'][0]['id'],i)
        with self.assertRaises(ValueError):cinco.operar(self.db,'/prova',dict(j,label='Continuar'))
        cinco.operar(self.db,'/prova',dict(j,label='Você já se candidatou'))
        self.assertEqual(self.db.execute('select detalhe from navegacao where id=?',(i,)).fetchone()[0],'verificação posterior')
        self.assertFalse(self.proxima())

 def test_datas(self):
    import busca
    self.assertEqual(busca.data_catho('Publicada em 25/12','2026-01-02'),busca.data_publicacao('2025-12-25'))
    self.assertIsNone(busca.data_catho('Sem data','2026-12-17'))
    self.vaga(1,data=None)
    self.vaga(2,data=123)
    self.assertEqual(self.proxima()['id'],2)

 def test_lotes(self):
    for i,site in enumerate(('catho','catho','gupy','infojobs'),1):self.vaga(i,site)
    for site in ('infojobs','catho','catho','gupy'):
        j=self.proxima()
        self.assertEqual(j['site'],site)
        self.concluir(j)

 def test_ordem_estrita_aguarda_site_atual(self):
    self.db.execute("insert into controle values('ordem_estrita',1)")
    self.vaga(1,'catho')
    self.vaga(2,'gupy')
    self.assertEqual(self.proxima(),{})
    self.vaga(3,'infojobs')
    self.assertEqual(self.proxima()['id'],3)

 def test_metas_e_ordem_por_site(self):
    self.db.execute("insert into controle values('ordem_estrita',1)")
    self.vaga(1,'infojobs')
    self.vaga(2,'catho')
    self.vaga(3,'gupy')
    self.db.executemany('insert into provas values(?,?,?,?,?,?,?)',
        [(1000+i,time.time(),f'https://www.infojobs.com.br/vaga-de-suporte__{10000+i}.aspx','teste','hash',None,None) for i in range(30)])
    self.provas(39)
    self.assertEqual(self.proxima()['site'],'catho')
    self.db.execute("update navegacao set situacao='revisao' where id=2")
    self.db.execute("insert into provas values(999,?,'https://www.catho.com.br/vagas/teste/999','teste','hash',NULL,NULL)",(time.time(),))
    self.vaga(4,'catho')
    self.assertEqual(self.proxima()['site'],'gupy')
    self.assertTrue(cinco.limite(self.db,'catho'))
    self.assertFalse(cinco.operar(self.db,'/coleta',dict(site='catho')).get('pause'))

 def test_trava_por_site(self):
    self.vaga(1)
    self.vaga(2,'gupy')
    for i in range(100,145):
        self.db.execute("insert into navegacao values(?,'catho',?,?,0,0,'incerto',0,'')",(i,str(i),str(i)))
        self.db.execute("insert into disparos values(?,?,?)",(i,cinco.dia(),str(i)))
    self.assertEqual(self.proxima()['site'],'gupy')
    self.assertFalse(cinco.limite(self.db))

 def provas(self,n):
    self.db.executemany('insert into provas values(?,?,?,?,?,?,?)',
        [(100+i,time.time(),f'https://www.catho.com.br/vagas/teste/{100+i}','teste','hash',None,None) for i in range(n)])

 def test_historico_e_teto_diario(self):
    self.vaga(1)
    self.provas(90)
    t=cinco.por_site(self.db)['catho']
    self.assertEqual((t['ciclo'],t['progresso'],t['confirmadas']),(4,0,90))
    self.assertFalse(cinco.operar(self.db,'/coleta',dict(site='catho')).get('pause'))
    self.assertFalse(self.proxima())

 def test_virada_de_ciclo(self):
    self.vaga(1)
    self.vaga(2,titulo='Help Desk')
    self.provas(29)
    j=self.proxima()
    cinco.operar(self.db,'/disparo',j)
    cinco.operar(self.db,'/prova',dict(j,label='CV enviado!'))
    fluxo.dispatch(self.db,'/progress',dict(j,status='enviada'))
    t=cinco.por_site(self.db)['catho']
    self.assertEqual((t['ciclo'],t['progresso'],t['tentativas_ciclo']),(2,0,0))
    novo=self.proxima()
    self.assertNotEqual(j['id'],novo['id'])
    cinco.operar(self.db,'/disparo',novo)
    self.assertEqual(cinco.por_site(self.db)['catho']['tentativas_ciclo'],1)

 def test_beneficios_sem_restricao(self):
    base='Presencial. Cidade: Rio de Janeiro. Descontos e vantagens exclusivas.'
    self.assertEqual(m.n.geografia('Suporte técnico',base),'compativel')
    self.assertNotEqual(m.n.geografia('Suporte técnico',base+' Residir em Minas Gerais.'),'compativel')
 def test_perfil_aprovado(self):
    import ponte
    for q,r in [('2. Qual o seu conhecimento em Excel? *','Intermediário'),('Possui ensino médio completo?','Sim'),('Possui experiência com o ERP Tiny?','Não')]:
        self.assertEqual(ponte.answer(self.db,q,[])['answer'],r)
    self.assertFalse(ponte.answer(self.db,'Possui conhecimento em Excel?',['Avançado']).get('answer'))
    self.assertTrue(m.n.revisar_perfil('Assistente administrativo','Excel, documentos e Coren ativo'))
 def test_respostas_igua(self):
    import ponte
    url='https://vemserigua.gupy.io/jobs/12915650'
    for q,r in [('Possui experiência com rotinas ADM?','Sim, mais de 6 meses'),('Possui conhecimento em Excel?','Sim, conhecimento intermediário;')]:
        self.assertEqual(ponte.answer(self.db,q,[r,'Não tenho'],url)['answer'],r)
        self.assertFalse(ponte.answer(self.db,q,['Não tenho'],url).get('answer'))
    self.assertIn('Excel',ponte.answer(self.db,'Por favor comente sua experiência?',[],url)['answer'])
    self.assertIn('três anos',ponte.answer(self.db,'Por favor comente a sua experiência?',[],url)['answer'])
    self.assertFalse(ponte.answer(self.db,'Por favor comente sua experiência?',[],url+'1').get('answer'))
    self.assertEqual(ponte.answer(self.db,'Quantos anos de experiência administrativa?',[])['answer'],'3')
 def test_ciclo_apos_meia_noite(self):
    self.vaga(1)
    self.provas(32)
    self.proxima()
    with patch.object(cinco,'dia',return_value='2099-01-01'):
        t=cinco.por_site(self.db)['catho']
        self.assertEqual((t['confirmadas'],t['ciclo'],t['progresso']),(0,2,2))

 def test_sem_teto_global(self):
    self.vaga(1,'gupy')
    self.provas(10)
    for i in range(100,235):
        self.db.execute("insert into navegacao values(?,'catho',?,?,0,0,'incerto',0,'')",(i,str(i),str(i)))
        self.db.execute('insert into disparos values(?,?,?)',(i,cinco.dia(),str(i)))
    self.assertTrue(cinco.limite(self.db,'catho'))
    self.assertEqual(self.proxima()['site'],'gupy')

 def test_buscas_offline(self):
    import busca
    self.assertEqual(busca.consulta_gupy(0),('suporte',1,False))
    self.assertEqual(busca.consulta_gupy(1),('suporte',1,True))
    self.assertEqual(busca.consulta_gupy(2*len(tuple(dict.fromkeys(('suporte','administrativo','TI','cadastro','backoffice')+busca.BUSCAS)))),('suporte',2,False))
    self.assertEqual([m.n.ordem_area(t) for t in busca.TERMOS],list(range(12)))
    resposta=cinco.operar(self.db,'/coleta',dict(site='catho',cursor=2))
    self.assertEqual(resposta,busca.consulta_catho(0))
    self.assertIn('home-office',busca.consulta_catho(0)['url'])
    self.assertIn('rio-de-janeiro',busca.consulta_catho(1)['url'])
    self.assertIn('penha',busca.consulta_catho(2)['url'])
    with patch.object(busca,'ler',return_value='<script id="__NEXT_DATA__">{"props":{"pageProps":{"initialJobList":{"data":[]}}}}</script>') as ler:
        list(busca.gupy('help desk',1,True))
        self.assertIn('Rio%20de%20Janeiro',ler.call_args.args[0])
        list(busca.infojobs('help desk',1,True))
        self.assertIn('-em-rio-janeiro.aspx',ler.call_args.args[0])

