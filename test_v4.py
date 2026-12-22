import tempfile,unittest,threading,json,urllib.request,urllib.error
from unittest.mock import patch
from pathlib import Path
import central as c, motor as m, nucleo as n, ponte as p, robo
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer
URL='https://www.catho.com.br/vagas/suporte/123'
class Test(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory()
    self.dir=Path(self.tmp.name)
    self.db=n.banco(self.dir/'dados')
    m.init(self.db)
    self.i=n.adicionar(self.db,URL,'Suporte N1','100% remoto Brasil. Windows e Excel')
 def tearDown(self):
    self.db.close()
    self.tmp.cleanup()
 def test_rules(self):
    for phrase in ['home office após 3 meses','remoto híbrido','treinamento presencial']:
        self.assertEqual(n.modalidade('Home Office',phrase),'presencial/hibrida')
    for phrase in ['apenas SP','residentes de Minas Gerais','residir em Curitiba']:
        self.assertEqual(n.geografia('Remoto Brasil',phrase),'restrita')
    self.assertFalse(n.analisar('Suporte N1','100% remoto Brasil. Inglês avançado desejável',n.config(),False)['bloqueio'])
    self.assertTrue(n.analisar('Suporte N1','100% remoto Brasil. Inglês avançado obrigatório',n.config(),False)['bloqueio'])
    self.assertNotIn('híbrido',n.limpar_descricao('vaga\nVagas semelhantes\nhíbrido'))
 def test_unique(self):
    self.assertIsNone(n.adicionar(self.db,URL+'/?utm=1','outra','alterada'))
    self.assertFalse(p.allowed('https://catho.com.br.exemplo.org/vagas/x/22'))
    self.assertEqual(robo.chave_vaga('https://www.linkedin.com/jobs/view/vaga-999/'),robo.chave_vaga('https://br.linkedin.com/jobs/view/999'))
 def test_restart(self):
    for state in ('preenchendo','envio_pendente','incerto','ja_candidatado'):
        n.mudar(self.db,self.i,state)
        self.db.close()
        self.db=n.banco(self.dir/'dados')
        m.init(self.db)
        self.assertFalse(m.step(self.db))
        self.assertEqual(self.db.execute('select estado from vagas').fetchone()[0],'ja_candidatado' if state=='ja_candidatado' else 'incerto')
 def test_receipt(self):
    with patch.object(p,'ROOT',self.dir):
        for url,button in [(URL,'Candidatar'),(URL+'2','CV enviado!'),('https://evil.test','CV enviado!')]:
            with self.assertRaises(ValueError):p.receipt(self.db,url,button)
        self.assertEqual(c.snapshot(self.db)['confirmadas'],0)
        for _ in range(2):p.receipt(self.db,URL,'CV enviado!')
        self.assertEqual(c.snapshot(self.db)['confirmadas'],1)
        with self.assertRaises(ValueError):p.fields(self.db,URL,[])
 def test_expired(self):
    import validade
    url='https://himalayas.app/companies/example/jobs/test'
    with patch.object(m,'get',return_value={'job':{'guid':url,'expiryDate':1}}):
        self.assertFalse(validade.aberta(url))
    with patch.object(m,'get',side_effect=urllib.error.HTTPError(url,410,'gone',{},None)) as api:
        self.assertFalse(validade.aberta(url))
        api.side_effect.close()
 def test_ia_schema(self):
    import ia, io
    with patch('urllib.request.urlopen',return_value=io.BytesIO(rb'{"response":"{\"ids\":[1]}"}')):
        self.assertIsNone(ia.gerar('x',ia.esquema(ids=1)))
 def test_recovery(self):
    n.mudar(self.db,self.i,'elegivel')
    with patch.object(n,'preparar',side_effect=OSError('disco')),patch.object(m.stop,'wait'):
        for _ in range(3):self.assertTrue(m.step(self.db))
        self.assertEqual(self.db.execute('select estado from vagas').fetchone()[0],'erro')
 def test_safe(self):
    for q in ['aceita os termos','CPF','Autorizo o uso dos dados','privacy policy','declaro minha pretensão salarial']:
        self.assertNotIn('answer',p.answer(self.db,q,[]))
    self.assertEqual(p.answer(self.db,'Pretensão salarial',[])['answer'],'2000')
    self.assertEqual(p.answer(self.db,'Possui MEI?',['Não','Sim'])['answer'],'Não')
 def test_http(self):
    srv=ThreadingHTTPServer(('127.0.0.1',0),c.Handler)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    def request(path,key,data):
        r=urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+path,json.dumps(data).encode(),{'Host':'127.0.0.1:8766','Authorization':'Bearer '+key})
        return urllib.request.urlopen(r,timeout=4)
    try:
        with patch.object(p,'ROOT',self.dir),patch.object(m,'DATA',self.dir/'dados'),patch.object(m,'status',{}):
            for path in ['/control','/ping','/queue']:
                with self.assertRaises(urllib.error.HTTPError) as e:request(path,'errado',{})
                self.assertEqual(e.exception.code,403);e.exception.close()
            self.assertEqual(request('/ping',p.TOKEN,{}).status,204)
            self.assertEqual(json.load(request('/queue',p.TOKEN,{})),[])
            self.assertTrue(json.load(request('/blocked',p.TOKEN,dict(url=URL,reason='autenticacao')))['manual'])
            self.assertIn('login',m.status['catho'])
            self.assertEqual(json.load(request('/control',c.secret,dict(op='status')))['confirmadas'],0)
    finally:srv.shutdown();srv.server_close()
 def test_pipeline(self):
    import base64
    srv=ThreadingHTTPServer(('127.0.0.1',0),c.Handler)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    def api(path,data):
        req=urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+'/'+path,json.dumps(dict(url=URL,**data)).encode(),{'Host':'127.0.0.1:8766','Authorization':'Bearer '+p.TOKEN})
        with urllib.request.urlopen(req,timeout=10) as r:return json.load(r)
    try:
        with patch.object(p,'ROOT',self.dir),patch.object(m,'DATA',self.dir/'dados'),patch('ia.pedir',return_value=None):
            api('job',dict(title='Suporte N1',description='100% remoto Brasil. Windows e Excel. '*6))
            self.assertTrue(m.step(self.db))
            self.assertTrue(m.step(self.db))
            self.assertEqual(len(api('queue',{})),1)
            answers=api('answers',dict(fields=[dict(question='Cidade'),dict(question='Currículo',type='file')]))
            self.assertTrue(base64.b64decode(answers[1]['pdf']).startswith(b'%PDF'))
            api('filled',dict(applied=[dict(type='text',question='Cidade',answer=answers[0]['answer']),dict(type='file',question='Currículo',answer='PDF')]))
            self.assertEqual(c.snapshot(self.db)['confirmadas'],0)
            api('receipt',dict(button='CV enviado!'))
            self.assertEqual(api('queue',{}),[])
            row=self.db.execute('select cv,respostas from provas').fetchone()
            self.assertTrue(Path(row[0]).exists())
            self.assertIn('Rio de Janeiro',row[1])
            self.assertEqual(c.snapshot(self.db)['confirmadas'],1)
    finally:srv.shutdown();srv.server_close()
 def test_form(self):
    n.mudar(self.db,self.i,'elegivel')
    n.preparar(self.db,self.i,self.dir/'dados',False)
    with sync_playwright() as pw,patch.object(p,'ROOT',self.dir):
        nav=pw.chromium.launch()
        pg=nav.new_page()
        pg.set_content("""<form><label>Nome completo<input></label><label>Pretensão salarial<input type=number></label>
        <label>Cidade<textarea></textarea></label><label>Estado<select><option value="">Selecione</option><option>RJ</option></select></label>
        <fieldset><legend>Possui MEI?</legend><label>Sim<input type=radio name=m></label><label>Não<input type=radio name=m></label></fieldset>
        <fieldset><legend>Nível de inglês</legend><label>Básico<input type=checkbox name=i></label></fieldset>
        <fieldset><legend>Aceita os termos?</legend><label>Sim<input type=checkbox name=c></label></fieldset>
        <label>Currículo<input type=file></label><button>Enviar</button></form>""")
        pg.add_script_tag(content=Path('extensao/form.js').read_text(encoding='utf8'))
        old=pg.evaluate('inspectPage()')
        ans=p.fields(self.db,URL,old['fields'])
        self.assertEqual(pg.evaluate('x=>inspectPage(...x)',[ans,old])['count'],7)
        self.assertFalse(pg.locator('[name=c]').is_checked())
        self.assertTrue(pg.locator('[name=m]').last.is_checked())
        self.assertEqual(pg.locator('select').input_value(),'RJ')
        self.assertGreater(pg.locator('[type=file]').evaluate('e=>e.files[0].size'),1000)
        pg.evaluate("void (document.querySelector('form').onsubmit=e=>{e.preventDefault();document.body.innerHTML='<label>Cidade<input></label>'})")
        pg.locator('button').click()
        with self.assertRaises(Exception):pg.evaluate('x=>inspectPage(...x)',[ans,old])
        fresh=pg.evaluate('inspectPage()')
        self.assertEqual(pg.evaluate('x=>inspectPage(...x)',[p.fields(self.db,URL,fresh['fields']),fresh])['count'],1)
        pg.set_content('<input type=password>')
        self.assertEqual(pg.evaluate('inspectPage()')['blocked'],'autenticacao')
        pg.set_content('<p>Verify you are human</p>')
        self.assertEqual(pg.evaluate('inspectPage()')['blocked'],'verificacao')
        nav.close()
if __name__=='__main__':unittest.main()


