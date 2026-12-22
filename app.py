"""Robo de candidaturas v3. Veja LEIA-ME.txt.  Use --teste para uma fila separada."""
import html, json, secrets, sys, time
from urllib.parse import urlsplit, urlunsplit, urlencode, parse_qsl
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import ia, nucleo, robo

USO = """python app.py diagnostico | assistir | coletar | analisar | preparar ID | fila
              aplicar | painel | perfil | importar arquivo.json | importar-v2 pasta_da_v2
opcoes: --teste (fila separada)  --sem-ia"""


def mostrar_fila(db):
    for v in db.execute("SELECT * FROM vagas ORDER BY prioridade DESC, id LIMIT 60"):
        print(f"#{v['id']:<4} {v['nota']:>3}  {v['estado']:<11} {v['titulo'][:60]}")


def servidor(db, porta=8765):
    token, e = secrets.token_hex(16), lambda x: html.escape(str(x), quote=True)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def local(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def do_GET(self):
            if not self.local():
                return self.send_error(403)
            def form(campos, extra):
                return (f"<form method=post><input type=hidden name=token value={token}>"
                        + "".join(f"<input type=hidden name={k} value='{e(v)}'>" for k, v in campos.items()) + extra + "</form>")
            c = dict(db.execute("SELECT estado,count(*) FROM vagas GROUP BY estado").fetchall())
            env = sum(c.get(x, 0) for x in ("enviada", "entrevista", "recusada"))
            out = ["<meta charset=utf-8><title>Candidaturas</title><style>body{font:15px system-ui;margin:32px;background:#101827;color:#e5eaf2}h1{font-size:32px}h2{margin-top:32px}table{width:100%;border-collapse:collapse;background:#182438}td{border-bottom:1px solid #344359;padding:12px}a{color:#8cc8ff}small{color:#b5c3d5}button,select,input{background:#25354c;color:#fff;border:1px solid #526580;border-radius:6px;padding:8px}button{cursor:pointer}form{margin:4px}</style>",
                   f"<h1>AI Job Agent</h1><p><a href='/'>Atualizar painel</a></p><p>{e(c)}<p>Enviadas: {env} | Entrevistas: {c.get('entrevista', 0)}",
                   "<h2>Respostas para aprovar</h2>"]
            for p in db.execute("SELECT * FROM perguntas WHERE aprovada IS NULL"):
                out.append(form({"pergunta": p["pergunta"]}, f"<b>{e(p['pergunta'])}</b> (fatos: {e(p['fatos'] or 'nenhum')})<br>"
                                f"<input name=resposta size=90 value='{e(p['sugestao'])}'> <button>Aprovar</button>"))
            out.append("<h2>Fila</h2><table>")
            for v in db.execute("SELECT * FROM vagas ORDER BY prioridade DESC, id LIMIT 200"):
                a = json.loads(v["analise"])
                opc = "".join(f"<option {'selected' if x == v['estado'] else ''}>{x}" for x in nucleo.ESTADOS)
                out.append(f"<tr><td>#{v['id']}<td>{v['nota']}<td><a href='{e(v['url'])}' rel=noreferrer target=_blank>{e(v['titulo'])}</a>"
                           f"<br><small>{e('; '.join([a.get('modalidade', 'nao analisada')] + a.get('bloqueio', []) + a.get('motivos', [])))} | falta: {e(', '.join(a.get('falta', [])))}</small><td>"
                           + form({"id": v["id"]}, f"<select name=estado>{opc}</select><button>Salvar</button>"))
            out.append("</table>")
            corpo = "".join(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(corpo)

        def do_POST(self):
            d = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()).items()}
            if not self.local() or d.get("token") != token:
                return self.send_error(403)
            if "pergunta" in d:
                db.execute("UPDATE perguntas SET aprovada=? WHERE pergunta=?", (d.get("resposta", "").strip() or None, d["pergunta"]))
            elif d.get("estado") in nucleo.ESTADOS:
                nucleo.mudar(db, int(d["id"]), d["estado"])
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    return HTTPServer(("127.0.0.1", porta), H)


def preencher_tela(db, page, cfg, pasta, vaga, usar_ia):
    pdf = robo.escolher_curriculo(vaga["titulo"] if vaga else page.title(), cfg)[0]
    feito = pasta / "gerados" / str(vaga["id"]) / "curriculo.pdf" if vaga else None
    if feito and feito.exists() and input("Usar o curriculo personalizado desta vaga? (s/N) ").lower() == "s":
        pdf = str(feito)
    extra = dict(cfg, curriculo=pdf)
    if usar_ia:
        extra["_ia"] = lambda q, o: nucleo.responder(db, q, o)
    else:
        extra["_ia"] = lambda q, o: None
    # respostas ja aprovadas valem tambem para campos sem IA
    for p in db.execute("SELECT pergunta,aprovada FROM perguntas WHERE aprovada IS NOT NULL"):
        extra["respostas"] = {**extra["respostas"], p["pergunta"]: p["aprovada"]}
    janelas = page.locator("[role=dialog]:visible")
    faltam = robo.preencher(janelas.last if janelas.count() else page, extra)
    print("Curriculo:", pdf)
    print("Falta responder:" if faltam else "Preenchido. Confira e envie voce.", *faltam, sep="\n  ")


def vaga_da_url(db, url):
    return db.execute("SELECT * FROM vagas WHERE chave=?", (robo.chave_vaga(url),)).fetchone()


def assistir(db, ctx, cfg, pasta, usar_ia):
    print("Comandos: a = analisar a vaga aberta | Enter = preencher | e = enviada | s = sair")
    atual = None
    while True:
        cmd = input("> ").strip().lower()
        if cmd == "s" or not ctx.pages:
            return
        visiveis = [p for p in ctx.pages if p.evaluate("document.visibilityState") == "visible"]
        page = (visiveis or ctx.pages)[-1]
        try:
            if cmd == "a":
                sel = page.evaluate("getSelection().toString()")
                texto = sel if len(sel) > 200 else robo.texto_pagina(page)
                nucleo.adicionar(db, page.url, page.title(), texto)
                nucleo.processar(db, cfg, usar_ia)
                atual = vaga_da_url(db, page.url)
                if not atual:
                    print("Duplicata: mesmo texto de uma vaga ja cadastrada.")
                    continue
                print(json.dumps(json.loads(atual["analise"]), ensure_ascii=False, indent=1))
                if atual["estado"] in ("enviada", "entrevista", "recusada"):
                    print("VOCE JA SE CANDIDATOU a esta vaga.")
                elif input("Gerar curriculo e carta? (s/N) ").lower() == "s":
                    print("Arquivos em", nucleo.preparar(db, atual["id"], pasta, usar_ia))
            elif cmd == "e":
                v = vaga_da_url(db, page.url) or atual
                if v and input(f"Marcar #{v['id']} {v['titulo'][:50]} como enviada? (s/N) ").lower() == "s":
                    nucleo.mudar(db, v["id"], "enviada")
                elif not v:
                    print("Analise a vaga primeiro (a).")
            elif cmd == "":
                preencher_tela(db, page, cfg, pasta, vaga_da_url(db, page.url) or atual, usar_ia)
            else:
                print("comando desconhecido")
        except Exception as erro:
            print("Erro:", str(erro)[:200])


def permitido(url, cfg):
    return next((n for n, (d, _) in robo.SITES.items() if d in url and cfg["sites"][n]["busca_automatica"]), None)


def busca_remota(site, url):
    u = urlsplit(url)
    if site == "infojobs":
        q = dict(parse_qsl(u.query))
        q["palabra"] = q.get("palabra", "") + " home office"
        return urlunsplit(u._replace(query=urlencode(q)))
    if site == "catho":
        # Pesquisa textual nacional, sem restringir ao Rio.
        termo = u.path.strip("/").split("/")[1]
        return urlunsplit(u._replace(path="/vagas/" + termo + "-home-office/"))
    if site == "gupy":
        termo = u.path.split("term=", 1)[-1]
        from urllib.parse import unquote
        return "https://portal.gupy.io/job-search?" + urlencode({"term": unquote(termo) + " remoto"})
    return url


def coletar(db, page, cfg, usar_ia=True):
    # Coleta e triagem deterministica; IA somente em comando separado.
    inicio = time.monotonic()
    novos = 0
    page.set_default_navigation_timeout(10000)
    page.set_default_timeout(3000)
    def recursos(route):
        if route.request.resource_type in ("image", "media", "font"):
            route.abort()
        else:
            route.continue_()
    page.route("**/*", recursos)
    try:
        for site, dados in cfg["sites"].items():
            if not dados["busca_automatica"]:
                print(f"[{site}] coleta desativada; use assistir", flush=True)
                continue
            total = 0
            try:
                for busca in dados["buscas"]:
                    if total >= dados["limite_por_dia"]: break
                    print(f"[{site}] buscando: {busca_remota(site, busca)}", flush=True)
                    candidatos = robo.coletar(page, site, busca_remota(site, busca))
                    print(f"[{site}] {len(candidatos)} links encontrados", flush=True)
                    for url, titulo in candidatos:
                        if total >= dados["limite_por_dia"]: break
                        if vaga_da_url(db, url) or not robo.titulo_serve(titulo, cfg): continue
                        total += 1
                        try:
                            page.goto(url, wait_until="domcontentloaded")
                            texto = robo.texto_pagina(page)
                            if robo.re.search(robo.BLOQUEIO, texto, robo.re.I):
                                raise robo.Parar("verificacao do site")
                            if not texto.strip(): continue
                            vid = nucleo.adicionar(db, url, titulo.split("\n")[0][:150], texto)
                            if vid:
                                novos += 1
                                nucleo.processar(db, cfg, False, somente=vid)
                            print(f"[{site}] {total} visitadas | {novos} novas | {novos*60/max(1,time.monotonic()-inicio):.1f}/min", flush=True)
                        except robo.Parar: raise
                        except Exception as erro:
                            print(f"[{site}] pagina ignorada: {str(erro)[:180]}", flush=True)
            except Exception as erro:
                print(f"[{site}] interrompido: {erro}", flush=True)
    finally:
        page.unroute("**/*", recursos)
        print(f"Coleta: {novos} novas em {time.monotonic()-inicio:.1f}s. IA nao utilizada.", flush=True)



def aplicar(db, ctx, cfg, pasta, usar_ia):
    from urllib.parse import urlsplit

    vagas = db.execute(
        "SELECT * FROM vagas WHERE estado IN ('analisada','preparada') "
        "ORDER BY prioridade DESC"
    ).fetchall()

    print(f"Vagas disponiveis: {len(vagas)}", flush=True)

    enviadas = 0
    tentadas = 0
    bloqueados = set()

    for v in vagas:
        a = json.loads(v["analise"])

        if a.get("modalidade") != "remota":
            continue
        if a.get("geografia") != "compativel":
            continue
        if a.get("bloqueio"):
            continue

        host = urlsplit(v["url"]).hostname or ""
        site = next(
            (n for n, (d, _) in robo.SITES.items()
             if host == d or host.endswith("." + d)),
            None
        )

        if not site or site in bloqueados:
            continue

        dados = cfg["sites"].get(site, {})
        if not dados.get("busca_automatica"):
            continue

        print(f"\n#{v['id']} | {v['titulo']} | {site}", flush=True)

        page = None
        abas_anteriores = list(ctx.pages)

        try:
            pdf = pasta / "gerados" / str(v["id"]) / "curriculo.pdf"

            if not pdf.exists():
                print("Gerando curriculo personalizado...", flush=True)
                nucleo.preparar(db, v["id"], pasta, usar_ia)

            if not pdf.exists():
                raise RuntimeError("Curriculo nao foi gerado")

            extra = dict(cfg)
            extra["curriculo"] = str(pdf.resolve())
            extra["respostas"] = dict(cfg["respostas"])

            for r in db.execute(
                "SELECT pergunta,aprovada FROM perguntas "
                "WHERE aprovada IS NOT NULL"
            ):
                extra["respostas"][r["pergunta"]] = r["aprovada"]

            if usar_ia:
                extra["_ia"] = lambda q, o: nucleo.responder(db, q, o)

            page = ctx.new_page()
            page.set_default_timeout(8000)
            page.set_default_navigation_timeout(20000)

            print("Abrindo vaga...", flush=True)
            page.goto(v["url"], wait_until="domcontentloaded")

            nucleo.mudar(db, v["id"], "preenchendo")
            tentadas += 1

            print("Iniciando candidatura...", flush=True)

            status, detalhe = robo.candidatar(
                page, extra, "revisar"
            )

            print(f"Resultado: {status} | {detalhe}", flush=True)

            if status in ("enviada", "ja_candidatado") and detalhe:
                nucleo.mudar(db, v["id"], "enviada")
                enviadas += 1
            else:
                nucleo.mudar(db, v["id"], "conferir")

        except robo.Parar as erro:
            bloqueados.add(site)
            nucleo.mudar(db, v["id"], "conferir")
            print(f"Site interrompido: {erro}", flush=True)

        except KeyboardInterrupt:
            nucleo.mudar(db, v["id"], "conferir")
            print("Execucao interrompida pelo usuario.")
            break

        except Exception as erro:
            nucleo.mudar(db, v["id"], "conferir")
            print(f"Erro: {erro}", flush=True)

        finally:
            for aba in list(ctx.pages):
                if aba not in abas_anteriores and not aba.is_closed():
                    aba.close()

    print(f"\nTentadas: {tentadas} | Enviadas confirmadas: {enviadas}")


def main(args):
    teste, usar_ia = "--teste" in args, "--sem-ia" not in args
    args = [a for a in args if not a.startswith("--")]
    if not args:
        sys.exit(USO)
    cmd, resto = args[0], args[1:]
    pasta = nucleo.PASTA / ("dados_teste" if teste else "dados")
    db = nucleo.banco(pasta)
    if cmd in ("assistir", "aplicar", "coletar", "analisar") and nucleo.recuperar(db):
        print("Ha vagas interrompidas em 'conferir': veja no site se foram enviadas.")
    cfg = nucleo.config()
    cfg["titulo_precisa_ter"] += ["support", "customer service", "data entry", "backoffice", "operations", "assistente virtual", "administrative", "chat", "operacoes"]
    if cmd == "diagnostico":
        r = ia.pedir("Devolva ok.", ia.esquema(ok=1))
        print(f"IA ({ia.MODELO}):", "funcionando" if r is not None else "NAO respondeu (Ollama aberto? modelo baixado?)")
    elif cmd == "analisar":
        nucleo.processar(db, cfg, usar_ia)
    elif cmd == "revisar-pendentes":
        for v in db.execute("SELECT * FROM vagas WHERE estado='conferir' ORDER BY prioridade DESC").fetchall():
            print(v["id"], v["titulo"], v["url"])
    elif cmd == "refinar":
        limite = int(resto[0]) if resto else 10
        vagas = db.execute(
            "SELECT * FROM vagas WHERE estado IN ('analisada','conferir') ORDER BY prioridade DESC LIMIT ?",
            (limite,)
        ).fetchall()
        print(f"Vagas selecionadas para refinamento: {len(vagas)}", flush=True)
        for i, v in enumerate(vagas, 1):
            print(f"[{i}/{len(vagas)}] Analisando #{v['id']}: {v['titulo']}", flush=True)
            nucleo.mudar(db, v["id"], "nova")
            nucleo.processar(db, cfg, usar_ia, somente=v["id"])
    elif cmd == "reavaliar":
        db.execute("UPDATE vagas SET estado='nova' WHERE estado IN ('descartada','analisada','conferir')")
        db.commit()
        nucleo.processar(db, cfg, usar_ia)
    elif cmd == "preparar":
        print(nucleo.preparar(db, int(resto[0]), pasta, usar_ia))
    elif cmd == "fila":
        mostrar_fila(db)
    elif cmd == "perfil":
        print(json.dumps(nucleo.sugestoes_perfil(db), ensure_ascii=False, indent=2))
    elif cmd == "importar":
        for i in json.loads(Path(resto[0]).read_text(encoding="utf-8-sig")):
            nucleo.adicionar(db, i["url"], i["titulo"], i["descricao"])
    elif cmd == "importar-v2":
        print("Importadas:", nucleo.importar_historico(db, Path(resto[0])))
    elif cmd == "painel":
        print("Abra http://127.0.0.1:8765  (Ctrl+C para sair)")
        try:
            with servidor(db) as srv:
                srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            db.close()
    elif cmd in ("assistir", "aplicar", "coletar"):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(str(pasta / "navegador"), headless=False)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            if cmd == "coletar":
                coletar(db, page, cfg, False)
            elif cmd == "assistir":
                assistir(db, ctx, cfg, pasta, usar_ia)
            else:
                aplicar(db, ctx, cfg, pasta, usar_ia)
            ctx.close()
    else:
        sys.exit(USO)


if __name__ == "__main__":
    main(sys.argv[1:])

