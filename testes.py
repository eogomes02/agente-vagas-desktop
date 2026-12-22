"""python -m unittest testes  (usa pasta temporaria; nunca toca em dados/)"""
import json, tempfile, threading, unittest, urllib.request, urllib.parse, urllib.error, re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
import app, ia, nucleo

DESC = "Vaga 100% remota de suporte técnico. Atendimento de chamados, Windows, Excel e Active Directory."


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.db = nucleo.banco(self.pasta)
        self.cfg = nucleo.config()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def nova(self, n=1, titulo="Analista de Suporte N1", desc=DESC):
        return nucleo.adicionar(self.db, f"https://empresa.gupy.io/jobs/{n}", titulo, desc)

    def test_duplicatas_e_recuperacao(self):
        vid = self.nova()
        self.assertIsNone(self.nova())
        self.assertIsNone(self.nova(2))
        nucleo.mudar(self.db, vid, "preenchendo")
        self.assertEqual(nucleo.recuperar(self.db), 1)

    def test_analise(self):
        a = nucleo.analisar("Analista de Suporte N1", DESC, self.cfg, usar_ia=False)
        self.assertIn("Active Directory", a["falta"])
        b = nucleo.analisar("Analista de Suporte Sênior", "Presencial. 5 anos de experiência.", self.cfg, False)
        self.assertTrue(b["bloqueio"])
        self.assertGreater(a["nota"], b["nota"])

    def test_ia_nao_inventa(self):
        with mock.patch("ia.pedir", return_value={"obrigatorios": ["Java avançado"], "desejaveis": []}):
            self.assertEqual(nucleo.analisar("Suporte", DESC, self.cfg)["obrigatorios"], [])
        with mock.patch("ia.pedir", return_value={"ids": ["F99", "F4"]}):
            self.assertEqual(nucleo.escolher_fatos(DESC, nucleo.perfil(), [], True)[0], "F4")

    def test_respostas_exigem_aprovacao(self):
        with mock.patch("ia.pedir", return_value={"resposta": ["Atuo há 10 anos"], "fatos": ["F1"]}):
            self.assertIsNone(nucleo.responder(self.db, "Quantos anos?"))
        self.assertEqual(self.db.execute("SELECT sugestao FROM perguntas").fetchone()[0], "")
        with mock.patch("ia.pedir") as m:
            nucleo.responder(self.db, "Qual seu CPF?")
            m.assert_not_called()
        self.db.execute("UPDATE perguntas SET aprovada='3 anos' WHERE pergunta='quantos anos'")
        self.assertEqual(nucleo.responder(self.db, "Quantos anos? *"), "3 anos")

    def test_curriculo(self):
        original = (nucleo.PASTA / "suporte.pdf").read_bytes()
        vid = self.nova()
        nucleo.processar(self.db, self.cfg, False, aviso=lambda *_: None)
        s = nucleo.preparar(self.db, vid, self.pasta, False)
        self.assertIn("Páginas do PDF: 1", (s / "ats.txt").read_text(encoding="utf-8"))
        self.assertNotIn("Active Directory", (s / "carta.txt").read_text(encoding="utf-8"))
        self.assertEqual(original, (nucleo.PASTA / "suporte.pdf").read_bytes())

    def test_curriculo_com_navegador_aberto(self):
        from playwright.sync_api import sync_playwright
        vid = self.nova()
        nucleo.processar(self.db, self.cfg, False, aviso=lambda *_: None)
        with sync_playwright():
            self.assertTrue((nucleo.preparar(self.db, vid, self.pasta, False) / "curriculo.pdf").exists())

    def test_painel(self):
        vid = self.nova(titulo="<script>x</script>")
        pronto, caixa = threading.Event(), {}
        def rodar():
            db = nucleo.banco(self.pasta)
            try:
                with app.servidor(db, 0) as srv:
                    caixa["s"] = srv
                    pronto.set()
                    srv.serve_forever()
            finally:
                db.close()
        thread = threading.Thread(target=rodar, daemon=True)
        thread.start()
        self.assertTrue(pronto.wait(5))
        srv = caixa["s"]
        try:
            url = f"http://127.0.0.1:{srv.server_port}/"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=5) as resp:
                pagina = resp.read().decode()
            self.assertNotIn("<script>x", pagina)
            dados = {"id": vid, "estado": "entrevista"}
            with self.assertRaises(urllib.error.HTTPError) as erro:
                opener.open(url, urllib.parse.urlencode(dados).encode(), timeout=5)
            with erro.exception as resp:
                self.assertEqual(resp.code, 403)
            dados["token"] = re.search(r"name=token value=(\w+)", pagina).group(1)
            with opener.open(url, urllib.parse.urlencode(dados).encode(), timeout=5):
                pass
            self.assertEqual(self.db.execute("SELECT estado FROM vagas").fetchone()[0], "entrevista")
        finally:
            srv.shutdown()
            thread.join(5)
            self.assertFalse(thread.is_alive())

    def test_protocolo_ollama_simulado(self):
        visto = {}
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(s):
                visto.update(json.loads(s.rfile.read(int(s.headers["Content-Length"]))))
                s.send_response(200); s.end_headers()
                s.wfile.write(json.dumps({"response": '{"ids":["F1"]}'}).encode())
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with mock.patch("ia.URL", f"http://127.0.0.1:{srv.server_port}"):
            self.assertEqual(ia.pedir("x", ia.esquema(ids=1)), {"ids": ["F1"]})
        self.assertEqual(visto["options"]["num_gpu"], 0)
        srv.shutdown(); srv.server_close()
        with mock.patch("ia.URL", "http://127.0.0.1:1"):
            self.assertIsNone(ia.pedir("x", ia.esquema(ids=1)))


if __name__ == "__main__":
    unittest.main()

