"""Integração da fila, ponte, runner da extensão e recibo em páginas simuladas."""
import json,threading,tempfile,unittest,urllib.request,urllib.error,shutil
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import central as c, motor as m, ponte as p, fluxo

class Fluxo(unittest.TestCase):
 def test_reserva_formulario_e_prova(self):
    self.enterContext(patch('politica.janela',return_value=True))
    self.enterContext(patch('politica.liberado',return_value=True))
    with tempfile.TemporaryDirectory() as tmp,patch.object(m,'DATA',Path(tmp)/'dados'),patch.object(p,'ROOT',Path(tmp)),patch.object(m,'ROOT',Path(tmp)):
        (Path(tmp)/'extensao').mkdir()
        db=m.n.banco(m.DATA)
        m.init(db)
        url='https://www.catho.com.br/vagas/suporte/333'
        info='https://www.infojobs.com.br/vaga-de-suporte__112233.aspx'
        group='https://empresa.gupy.io/jobs/555'
        for u in (group,info,url):
            i=m.n.adicionar(db,u,'Suporte',u+' 100% remoto Brasil. Suporte a usuários Windows')
            db.execute("update vagas set estado='preparada',analise=? where id=?",(json.dumps(dict(modalidade='remota',geografia='compativel')),i))
            path=m.DATA/'gerados'/str(i)
            from preparar_testes import fixture
            fixture(path)
            v=json.loads((path/'versao.json').read_text('utf8'))
            v.update(id=i,url=u)
            (path/'versao.json').write_text(json.dumps(v),'utf8')
        srv=c.ThreadingHTTPServer(('127.0.0.1',0),c.Handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        def call(path,data=None,key=p.TOKEN):
            r=urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+'/'+path,json.dumps(data or {}).encode(),{'Host':'127.0.0.1:8766','Authorization':'Bearer '+key})
            with urllib.request.urlopen(r,timeout=6) as resp:return json.load(resp)
        try:
            c.pairing()
            nonce=c.pair_nonce
            self.assertEqual(call('pair',{},nonce)['token'],p.TOKEN)
            with self.assertRaises(urllib.error.HTTPError) as e:call('pair',{},nonce)
            e.exception.close()
            first=call('next')
            self.assertEqual(first['url'],info)
            call('progress',dict(nonce=first['nonce'],status='verificacao'))
            job=call('next')
            self.assertEqual(job['url'],url)
            self.assertFalse(call('next'))
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                pg=browser.new_page()
                pg.route('**/*',lambda r:r.fulfill(content_type='text/html; charset=utf-8',body="""<form><h1>Candidatura</h1><label>Cidade<input required></label><button type=button>Avançar</button></form>
                <script>document.querySelector('button').onclick=()=>document.querySelector('form').innerHTML='<label>Currículo<input type=file required></label><button type=button>Enviar</button>'</script>"""))
                pg.goto(url)
                for script in ['form.js','runner.js']:pg.add_script_tag(content=(Path('extensao')/script).read_text('utf-8-sig'))
                pg.expose_function('api',call)
                pg.evaluate("""async j=>runJob(j,{
                  report:(status,detail)=>api('progress',{nonce:j.nonce,status,detail}),call:api,
                  read:()=>inspectPage(),canFill:true,fill:inspectPage,valid:()=>document.forms[0].checkValidity(),
                  next:()=>{const b=document.querySelector('button');if(b.innerText==='Avançar'){if(document.querySelector('input').value!=='Rio de Janeiro')throw Error();b.click();return true}return false},
                  beforeSubmit:()=>{if(!document.querySelector('input').files[0]?.size)throw Error('PDF ausente')},
                  submit:()=>{document.body.innerHTML='<button>CV enviado!</button>';return inspectPage().receipt},
                  verify:async proof=>proof&&(await api('receipt',{url:j.url,button:'CV enviado!'})).confirmada===j.id
                })""",job)
                browser.close()
            self.assertEqual(db.execute('select count(*) from provas').fetchone()[0],1)
            self.assertEqual(db.execute('select count(*) from preenchimentos').fetchone()[0],2)
            third=call('next')
            self.assertEqual(third['url'],group)
            call('progress',dict(nonce=third['nonce'],status='incerto'))
            self.assertFalse(call('next'))
            self.assertEqual(db.execute('select estado from vagas where id=1').fetchone()[0],'incerto')
        finally:
            srv.shutdown();srv.server_close();db.close()
if __name__=='__main__':unittest.main()


