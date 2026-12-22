"""Integração offline. Relógio, vagas, sinais de navegador e perfis de empresas simulados."""
import datetime,json,tempfile,time,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
import politica,operacao,motor as m,cinco,fluxo,central

class Operacao(unittest.TestCase):
 def setUp(self):
    self.dir=Path(self.enterContext(tempfile.TemporaryDirectory()))
    self.enterContext(patch.object(m,'DATA',self.dir))
    self.enterContext(patch.object(m,'status',{}))
    self.enterContext(patch.object(fluxo,'valid',return_value=True))
    self.db=m.n.banco(self.dir)
    self.addCleanup(self.db.close)
    self.addCleanup(self.fechar_logs)
    m.init(self.db);fluxo.init(self.db)
    self.ts=datetime.datetime(2026,12,14,8,tzinfo=politica.FUSO).timestamp()
    self.enterContext(patch('time.time',side_effect=lambda:self.ts))
    self.enterContext(patch('cinco.dia',side_effect=lambda:politica.hora().date().isoformat()))
 def fechar_logs(self):
    logger=operacao._logs.pop(self.dir,None)
    if logger:
        for h in logger.handlers:h.close()
 def vaga(self,i,site='gupy',faixa=1,titulo='Suporte técnico',empresa=None):
    empresa=empresa or 'empresa'+str(i)
    url={'gupy':f'https://{empresa}.gupy.io/jobs/{i}','catho':f'https://www.catho.com.br/vagas/suporte/{i}','infojobs':f'https://www.infojobs.com.br/vaga-de-suporte__{i}.aspx'}[site]
    id=m.n.adicionar(self.db,url,titulo,'Empresa: '+empresa+'\nPresencial em Penha. Windows '+str(i))
    a=dict(geografia='compativel',modalidade='presencial/hibrida',local_faixa=faixa)
    self.db.execute("update vagas set estado='preparada',nota=80,analise=? where id=?",(json.dumps(a),id))
    return id
 def proxima(self):return fluxo.dispatch(self.db,'/next',{})
 def test_tres_dias(self):
    vistos=set()
    for dia in range(3):
        self.ts=datetime.datetime(2026,12,14+dia,8,tzinfo=politica.FUSO).timestamp()
        self.vaga(5000+dia,titulo='Vendedor')
        self.vaga(6000+dia,faixa=0)
        enviados={}
        for i in range(30):
            site=cinco.SITES[i%3]
            id=self.vaga(100*dia+i+1,site)
            job=self.proxima()
            self.assertEqual(job['id'],id)
            self.assertTrue(politica.janela())
            row=self.db.execute('select * from vagas where id=?',(id,)).fetchone()
            self.assertLessEqual(json.loads(row['analise'])['local_faixa'],2)
            self.assertFalse(m.n.filtro(row['titulo'],row['descricao']))
            chave=fluxo.identidade(row)
            self.assertNotIn(chave,vistos)
            vistos.add(chave)
            enviados[chave[0]]=enviados.get(chave[0],0)+1
            self.assertLessEqual(enviados[chave[0]],2)
            cinco.operar(self.db,'/disparo',job)
            intervalo=politica.valor(self.db,'proximo_envio')-self.ts
            self.assertTrue(60<=intervalo<=240)
            label={'gupy':'Inscrição realizada','catho':'CV enviado!','infojobs':'Candidatura realizada'}[site]
            cinco.operar(self.db,'/prova',dict(job,label=label))
            fluxo.dispatch(self.db,'/progress',dict(job,status='enviada'))
            self.assertFalse(politica.liberado(self.db))
            self.ts+=intervalo+1
        self.assertEqual(cinco.hoje(self.db),30)
        self.assertFalse(self.proxima())
        print('Dia',dia+1,'30 provas, 0 duplicatas, 0 fora do perfil ou da janela')
    self.assertEqual(len(vistos),90)
    self.assertTrue(all(x['ciclo']==2 for x in cinco.por_site(self.db).values()))
 def test_janela(self):
    self.vaga(1)
    for dia in range(14,21):
        for hora in range(24):
            self.ts=datetime.datetime(2026,12,dia,hora,tzinfo=politica.FUSO).timestamp()
            self.assertTrue(politica.liberado(self.db))
    self.assertFalse(cinco.operar(self.db,'/coleta',dict(site='gupy')).get('pause'))
    self.assertEqual(self.proxima()['site'],'gupy')
 def test_login_reabre_fila_sem_disparo(self):
    i=self.vaga(99)
    j=self.proxima()
    fluxo.dispatch(self.db,'/progress',{'nonce':j['nonce'],'status':'autenticacao'})
    self.assertTrue(politica.bloqueado(self.db,'gupy'))
    politica.sessao(self.db,'gupy')
    self.assertFalse(politica.bloqueado(self.db,'gupy'))
    self.assertEqual(self.proxima()['id'],i)
 def test_disjuntor(self):
    for _ in range(2):politica.evento(self.db,'gupy','erro')
    self.assertFalse(politica.bloqueado(self.db,'gupy'))
    politica.evento(self.db,'gupy','erro')
    self.assertTrue(politica.bloqueado(self.db,'gupy'))
    self.vaga(1,'gupy');self.vaga(2,'infojobs')
    self.assertEqual(self.proxima()['site'],'infojobs')
    self.ts+=3601
    politica.evento(self.db,'gupy','429')
    self.assertEqual(self.db.execute("select ate from bloqueios where site='gupy'").fetchone()[0],self.ts+10800)
    politica.sessao(self.db,'gupy')
    self.assertTrue(politica.bloqueado(self.db,'gupy'))
    politica.evento(self.db,'catho','autenticacao')
    politica.sessao(self.db,'catho')
    self.assertFalse(politica.bloqueado(self.db,'catho'))
    politica.evento(self.db,'linkedin','403')
    self.assertTrue(politica.bloqueado(self.db,'linkedin'))
 def test_reinicio_real_de_conexao(self):
    self.vaga(1)
    j=self.proxima()
    cinco.operar(self.db,'/disparo',j)
    self.db.close()
    self.db=m.n.banco(self.dir)
    self.addCleanup(self.db.close)
    self.ts+=400
    self.assertFalse(self.proxima())
    self.assertEqual(self.db.execute("select estado from vagas").fetchone()[0],'incerto')
    self.assertEqual(cinco.usadas(self.db),1)
    self.assertEqual(len(cinco.operar(self.db,'/coleta',dict(site='gupy',conferir_prova=True))['pendentes']),1)
 def test_backup_e_aviso(self):
    self.vaga(1)
    for i in range(1,10):operacao.backup(self.db,self.dir,f'2026-12-{i:02}')
    copies=sorted((self.dir/'backups').glob('*.sqlite3'))
    self.assertEqual(len(copies),7)
    db=sqlite3.connect(copies[-1])
    try:self.assertEqual(db.execute('select count(*) from vagas').fetchone()[0],1)
    finally:db.close()
    with patch.object(m,'last_ping',0):
        operacao.manter(self.db,self.dir)
        self.assertFalse(operacao.aviso(self.db,'extensao'))
    self.ts+=3601
    self.assertTrue(operacao.aviso(self.db,'extensao'))
    m.log(self.db,'teste@example.invalid credencial de teste')
    self.assertNotIn('teste@example.invalid',(self.dir/'logs/operacao.jsonl').read_text('utf8'))
 def test_erro_entre_reserva_e_envio(self):
    self.vaga(1)
    job=self.proxima()
    politica.evento(self.db,job["site"],"429")
    with self.assertRaises(ValueError):cinco.operar(self.db,'/disparo',job)
    self.assertEqual(cinco.usadas(self.db),0)

 def test_perfil(self):
    import ponte
    with patch.object(m.n,'perfil',return_value={'respostas_aprovadas':{'cep':'00000-000','bairro':'Exemplo','data_nascimento':'01/01/2000'}}):
        for q,r in [('Informe o seu CEP','00000-000'),('Bairro','Exemplo'),('Data de nascimento','01/01/2000')]:
            self.assertEqual(ponte.answer(self.db,q,[])['answer'],r)
 def test_retomada(self):
    import ponte
    def resposta(site,q):
        return ponte.answer(self.db,q,['Sim','Não','Intermediário'],'https://'+site+'.gupy.io/jobs/1').get('answer')
    self.assertEqual(resposta('montreal','Você trabalha na empresa Montreal | Tecnologia e Inovação?'),'Não')
    self.assertEqual(resposta('grupogsh','Qual é o seu nível de experiência ou contato com ferramentas de Inteligência Artificial (IA)?'),'Intermediário')
    self.assertEqual(resposta('vagasstefanini','Você chegou até esta oportunidade por meio de alguma instituição, parceiro ou comunidade de inclusão e empregabilidade (PcD ou não PcD)?'),'Não')
    self.assertIsNone(resposta('vagasstefanini','Você é uma pessoa com deficiência (PcD)?'))
 def test_empresas_distintas(self):
    import busca
    nome=busca.empresa_infojobs('{"hiringOrganization":{"@type":"Organization","name":"Teste A"}}')
    self.assertEqual(nome,'Teste A')
    v=dict(url='https://www.infojobs.com.br/vaga',titulo='Assistente de TI',descricao='Rio',empresa=nome)
    self.assertTrue(fluxo.repetida(v,(set(),{'testea':2})))
    self.assertFalse(fluxo.repetida(dict(v,empresa='Outro'),(set(),{'testea':2})))
 def test_manual(self):
    js=Path('extensao/nativas.js').read_text('utf8')
    self.assertNotIn('.click(',js)
    self.assertNotIn('executarNativa',js)
    self.assertNotIn('/disparo',js)
    self.assertNotIn('enviar(job',js)

