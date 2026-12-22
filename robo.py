"""Robo de candidaturas. Roda no seu PC, sem IA e sem tokens.

  python robo.py login     -> abre o navegador para voce entrar nos sites (uma vez)
  python robo.py assistir  -> voce navega, o robo preenche (todos os sites)
  python robo.py testar    -> so lista as vagas encontradas, nao clica em nada
  python robo.py revisar   -> preenche e para antes do envio final
  python robo.py enviar    -> preenche e envia
"""
import csv, datetime, json, random, re, sys, unicodedata
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

PASTA = Path(__file__).resolve().parent
HISTORICO = PASTA / "historico.csv"

SITES = {
    "linkedin": ("linkedin.com", r"/jobs/view/\d+"),
    "indeed":   ("indeed.com",   r"(/viewjob|/rc/clk|/pagead/clk)"),
    "infojobs": ("infojobs.com.br", r"/vaga-de-"),
    "catho":    ("catho.com.br", r"/vagas/[^?#]+/\d+"),
    "gupy":     ("gupy.io",      r"/jobs?/(\d+|eyJ[\w=-]+)"),
}
CANDIDATAR = r"^\s*(candidatura simplificada|easy apply|candidatar[- ]?se|candidate[- ]se|candidatar( agora)?|quero me candidatar|enviar (meu )?curr[ií]culo)"
AVANCAR = r"^\s*(avan[cç]ar|pr[oó]xim[oa]|continuar|salvar e continuar|revisar|next|review|continue)"
ENVIAR = r"^\s*(enviar( minha)? candidatura|finalizar( candidatura| inscri[cç][aã]o)?|submit( your)? application|enviar$)"
SUCESSO = r"candidatura (foi )?(enviada|realizada|conclu[ií]da)|application (was )?(sent|submitted)|voc[eê] (j[aá] )?se candidatou|inscri[cç][aã]o (realizada|conclu[ií]da)|curr[ií]culo enviado"
BLOQUEIO = r"n[aã]o sou um rob[oô]|verify you are human|confirme que voc[eê] [eé] humano|verifica[cç][aã]o de seguran[cç]a|limite de candidaturas|easy apply limit"


def norm(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def chave_vaga(url):
    u = urlparse(url)
    jk = parse_qs(u.query).get("jk")
    if u.hostname and u.hostname.endswith(".indeed.com") and jk:
        return "indeed.com/viewjob?jk="+jk[0]
    if u.hostname and u.hostname.endswith(".linkedin.com") and "/jobs/view/" in u.path:
        m = re.search(r"(\d+)/?$", u.path)
        if m: return "linkedin.com/jobs/view/"+m[1]
    return u.netloc + u.path.rstrip("/") + (f"?jk={jk[0]}" if jk else "")


def resposta_para(rotulo, respostas):
    r = norm(rotulo)
    r = r.rstrip(" *:?")
    for k, valor in respostas.items():
        if norm(k) == r:
            return str(valor)
    return None


def ja_feitas():
    if not HISTORICO.exists():
        return set(), {}
    feitas, hoje = set(), {}
    with HISTORICO.open(encoding="utf-8") as f:
        for l in csv.DictReader(f):
            if l["status"] in ("enviada", "ja_candidatado", "externa"):
                feitas.add(l["vaga"])
            if l["status"] == "enviada":
                if l["data"].startswith(str(datetime.date.today())):
                    hoje[l["site"]] = hoje.get(l["site"], 0) + 1
    return feitas, hoje


def registrar(site, url, status, detalhe=""):
    novo = not HISTORICO.exists()
    with HISTORICO.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["data", "site", "status", "vaga", "link", "detalhe"])
        w.writerow([datetime.datetime.now().isoformat(timespec="seconds"), site,
                    status, chave_vaga(url), url, detalhe])
    print(f"[{site}] {status}: {url} {detalhe}")


ROTULO_JS = """e => {
  const t = x => x ? x.innerText.trim() : '';
  const grupo = e.closest('fieldset');
  const legenda = e.type === 'radio' && grupo ? t(grupo.querySelector('legend')) : '';
  const proprio = [...(e.labels || [])].map(t).join(' ') || e.getAttribute('aria-label')
                  || e.placeholder || e.name || '';
  return {legenda, proprio};
}"""


def preencher(area, cfg):
    """Preenche o formulario. Devolve as perguntas obrigatorias sem resposta."""
    pendentes, radios = [], {}
    for c in area.locator("input, select, textarea").all():
        try:
            tipo = (c.get_attribute("type") or "").lower()
            if tipo in ("hidden", "submit", "button", "search", "password"):
                continue
            if c.evaluate("e => !!e.closest('header, nav') || e.disabled"):
                continue
            if tipo == "file":
                if not re.search(r"curricul|resume|résumé|\bcv\b", norm(c.evaluate(ROTULO_JS)["proprio"])):
                    pendentes.append("Anexo sem identificação de currículo")
                    continue
                if not c.evaluate("e => e.files.length"):
                    c.set_input_files(str((PASTA / cfg["curriculo"]).resolve()))
                continue
            if not c.is_visible():
                continue
            info = c.evaluate(ROTULO_JS)
            obrigatorio = c.evaluate("e => e.required || e.getAttribute('aria-required') === 'true'")
            if tipo == "radio":
                radios.setdefault(c.get_attribute("name"), []).append((c, info, obrigatorio))
                continue
            rotulo = info["proprio"]
            if tipo == "checkbox":
                # nunca marca sozinho: aceite de termos e declaracoes e decisao sua
                if obrigatorio and not c.is_checked():
                    pendentes.append(rotulo)
                continue
            eh_select = c.evaluate("e => e.tagName === 'SELECT'")
            atual = c.input_value()
            if eh_select:
                texto = norm(c.evaluate("e => e.selectedOptions[0]?.text || ''"))
                vazio = not atual or texto.startswith(("selecion", "select", "escolha"))
            else:
                vazio = not atual.strip()
            if not vazio:
                continue
            valor = resposta_para(rotulo, cfg["respostas"])
            if valor is None and obrigatorio and "_ia" in cfg:
                opcoes = c.locator("option").all_inner_texts() if eh_select else []
                opcoes = [o for o in opcoes if not norm(o).startswith(("selecion", "select", "escolha"))]
                valor = cfg["_ia"](rotulo, opcoes)
            if valor is None:
                if obrigatorio:
                    pendentes.append(rotulo)
            elif eh_select:
                opcoes = c.locator("option").all_inner_texts()
                igual = [o for o in opcoes if norm(o) == norm(valor)]
                if igual:
                    c.select_option(label=igual[0])
                else:
                    pendentes.append(rotulo)
            else:
                c.fill(valor)
        except Exception as erro:
            pendentes.append(f"campo com erro: {str(erro)[:80]}")

    for grupo in radios.values():
        if any(c.is_checked() for c, _, _ in grupo):
            continue
        pergunta = grupo[0][1]["legenda"]
        valor = resposta_para(pergunta, cfg["respostas"])
        if valor is None and "_ia" in cfg and any(o for _, _, o in grupo):
            valor = cfg["_ia"](pergunta, [i["proprio"] for _, i, _ in grupo])
        alvo = [c for c, i, _ in grupo if valor and norm(i["proprio"]) == norm(valor)]
        if alvo:
            alvo[0].check(force=True)
        elif any(o for _, _, o in grupo):
            pendentes.append(pergunta)
    return pendentes


def botao(area, padrao):
    rx = re.compile(padrao, re.I)
    for papel in ("button", "link"):
        for b in area.get_by_role(papel, name=rx).all():
            if b.is_visible() and b.is_enabled():
                return b
    return None


def texto_pagina(page):
    try:
        texto = page.locator("body").inner_text(timeout=5000)
        if re.search(r"/vaga-de-|/vagas/[^?#]+/\\d+|/jobs?/\\d+", page.url):
            from nucleo import limpar_descricao
            return limpar_descricao(texto)
        return texto
    except Exception:
        return ""


class Parar(Exception):
    pass



def comprovante_catho(page):
    host = urlparse(page.url).hostname or ""

    if host != "catho.com.br" and not host.endswith(".catho.com.br"):
        return ""

    for b in page.get_by_role(
        "button",
        name=re.compile(r"^CV enviado!?$", re.I)
    ).all():
        if b.is_visible():
            return json.dumps({
                "url": page.url,
                "mensagem": "CV enviado!"
            }, ensure_ascii=False)

    return ""


def candidatar(page, cfg, modo, pausa=(2, 5)):
    """Devolve (status, detalhe) para a vaga aberta em `page`."""
    def esperar():
        page.wait_for_timeout(random.uniform(*pausa) * 1000)

    def checar():
        achou = re.search(BLOQUEIO, texto_pagina(page), re.I)
        if achou:
            raise Parar(achou.group(0))

    origem = urlparse(page.url).hostname
    def recibo():
        if confirmado := comprovante_catho(page):
            return confirmado
        if urlparse(page.url).hostname != origem:
            return ""
        for el in page.locator('[role=status]:visible,[role=alert]:visible,h1:visible,h2:visible').all():
            trecho = el.inner_text().strip()
            if re.fullmatch(SUCESSO + r"[!.]?", trecho, re.I):
                return json.dumps({"url":page.url,"mensagem":trecho},ensure_ascii=False)
        return ""
    checar()
    if confirmado := comprovante_catho(page):
        return "ja_candidatado", confirmado
    if re.search(SUCESSO, texto_pagina(page), re.I):
        return "ja_candidatado", ""
    b = botao(page, CANDIDATAR)
    if not b:
        return "sem_botao", "externa, encerrada ou botao com outro nome"
    abas = len(page.context.pages)
    b.click()
    esperar()
    if len(page.context.pages) > abas:
        page = page.context.pages[-1]
        page.wait_for_load_state()
    host = urlparse(page.url).netloc
    if host and not any(host == d or host.endswith("." + d) for d, _ in SITES.values()):
        return "externa", page.url

    for _ in range(12):
        checar()
        if urlparse(page.url).hostname != origem:
            return "externa", page.url
        if recibo():
            return "ja_candidatado", recibo()
        janelas = page.locator("[role=dialog]:visible")
        area = janelas.last if janelas.count() else page
        pendentes = preencher(area, cfg)
        if pendentes:
            return "pendente", " | ".join(pendentes)[:300]
        final = botao(area, ENVIAR)
        if final:
            if "_antes_envio" in cfg:
                cfg["_antes_envio"]()
            if modo == "revisar":
                input("Confira no navegador, envie (ou nao) e aperte Enter aqui... ")
                ok = recibo()
                return ("enviada" if ok else "revisada"), ok or ""
            final.click()
            esperar()
            if ok := recibo():
                return "enviada", ok
            return "conferir", "clicou em enviar, mas nao apareceu confirmacao"
        proximo = botao(area, AVANCAR)
        if not proximo:
            destino = PASTA / "diagnosticos"
            destino.mkdir(exist_ok=True)

            page.screenshot(
                path=str(destino / "formulario.png"),
                full_page=True
            )

            elementos = page.locator(
                "button, a, input, select, textarea, [role=button]"
            ).evaluate_all("""els => els.filter(e => e.getClientRects().length).map(e => ({
                tag: e.tagName,
                tipo: e.type || "",
                texto: (e.innerText || "").trim().slice(0, 200),
                nome: e.name || "",
                aria: e.getAttribute("aria-label"),
                placeholder: e.getAttribute("placeholder"),
                disabled: !!e.disabled
            }))""")

            relatorio = {
                "url": page.url,
                "titulo": page.title(),
                "texto": page.locator("body").inner_text(),
                "elementos": elementos
            }

            (destino / "formulario.json").write_text(
                json.dumps(relatorio, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )

            print("Diagnostico salvo em:", destino)
            input("Confira a tela. Enter para encerrar sem novo envio: ")

            return "conferir", "formulario desconhecido; diagnostico salvo"
        proximo.click()
        esperar()
    return "conferir", "formulario longo demais ou travado"


def coletar(page, site, busca):
    dominio, padrao = SITES[site]
    page.goto(busca, wait_until="domcontentloaded")
    if re.search(BLOQUEIO,texto_pagina(page),re.I):
        raise Parar("Verificação da plataforma")
    for _ in range(2):
        page.wait_for_timeout(700)
        page.mouse.wheel(0, 2500)
    vagas = {}
    for href, texto in page.eval_on_selector_all(
            "a[href]", "a => a.map(x => [x.getAttribute('href'), x.innerText])"):
        url = urljoin(page.url, href)
        if (urlparse(url).hostname == dominio or (urlparse(url).hostname or "").endswith("." + dominio)) and re.search(padrao, url):
            vagas.setdefault(chave_vaga(url), (url, norm(texto)))
    return list(vagas.values())


def titulo_serve(titulo, cfg):
    t = norm(titulo)
    if re.search(r"\bbilingue\b|\bengenheir[oa]\b|\beletronica\b|\bpl\b|\bpresencial\b|\bhibrid[oa]\b", t):
        return False
    if any(norm(p) in t for p in cfg["evitar_no_titulo"]):
        return False
    return not cfg["titulo_precisa_ter"] or any(norm(p) in t for p in cfg["titulo_precisa_ter"])


def escolher_curriculo(titulo, cfg):
    """(pdf, txt) conforme o titulo da vaga; o primeiro da lista e o padrao."""
    for c in cfg["curriculos"]:
        if any(norm(p) in norm(titulo) for p in c["se_titulo_tem"]):
            return c["pdf"], c["texto"]
    return cfg["curriculos"][0]["pdf"], cfg["curriculos"][0]["texto"]


def anotar_pergunta(pergunta, opcoes):
    """Sem IA: a pergunta vira pendencia."""
    return None


def assistir(ctx, cfg):
    """Voce navega e clica; o robo so preenche a tela aberta e anexa o curriculo."""
    print("Abra a vaga, clique em candidatar e volte aqui.")
    print("Enter = preencher a tela | e = marcar como enviada | s = sair")
    while True:
        cmd = input("> ").strip().lower()
        if cmd == "s" or not ctx.pages:
            return
        # a aba que esta na frente
        visiveis = [p for p in ctx.pages if p.evaluate("document.visibilityState") == "visible"]
        page = (visiveis or ctx.pages)[-1]
        if cmd == "e":
            site = next((n for n, (d, _) in SITES.items() if d in page.url), "outro")
            registrar(site, page.url, "enviada", "marcada por voce")
            continue
        try:
            pdf, _ = escolher_curriculo(page.title(), cfg)
            janelas = page.locator("[role=dialog]:visible")
            area = janelas.last if janelas.count() else page
            faltam = preencher(area, dict(cfg, curriculo=pdf))
            print("Curriculo desta vaga:", pdf)
            print("Falta voce responder:" if faltam else "Preenchido. Confira e clique em enviar.")
            for f in faltam:
                print("  -", f)
        except Exception as erro:
            print("Nao consegui ler a tela:", str(erro)[:200])


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo not in ("login", "assistir", "testar", "revisar", "enviar"):
        sys.exit(__doc__)
    from playwright.sync_api import sync_playwright
    cfg = json.loads((PASTA / "config.json").read_text(encoding="utf-8-sig"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PASTA / "perfil"), headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if modo in ("login", "assistir"):
            for url in ("https://www.linkedin.com/login", "https://secure.indeed.com/",
                        "https://www.infojobs.com.br/", "https://www.catho.com.br/",
                        "https://portal.gupy.io/"):
                ctx.new_page().goto(url, wait_until="domcontentloaded")
            if modo == "login":
                input("Faca login em cada aba e depois aperte Enter... ")
            else:
                assistir(ctx, cfg)
            ctx.close()
            return

        feitas, hoje = ja_feitas()
        for site, dados in cfg["sites"].items():
            if not dados["busca_automatica"]:
                print(f"[{site}] use o modo assistir")
                continue
            try:
                for busca in dados["buscas"]:
                    vagas = coletar(page, site, busca)
                    print(f"[{site}] {len(vagas)} vagas em {busca}")
                    for url, titulo in vagas:
                        if hoje.get(site, 0) >= dados["limite_por_dia"]:
                            break
                        if chave_vaga(url) in feitas or not titulo_serve(titulo, cfg):
                            continue
                        if modo == "testar":
                            print("   ", titulo[:70], url)
                            continue
                        aba = ctx.new_page()
                        try:
                            aba.goto(url, wait_until="domcontentloaded")
                            aba.wait_for_timeout(random.uniform(3, 8) * 1000)
                            pdf, _ = escolher_curriculo(titulo, cfg)
                            auto = modo == "enviar" and dados["envio_automatico"]
                            status, detalhe = candidatar(aba, dict(cfg, curriculo=pdf),
                                                         "enviar" if auto else "revisar")
                            registrar(site, url, status, detalhe)
                            feitas.add(chave_vaga(url))
                            if status == "enviada":
                                hoje[site] = hoje.get(site, 0) + 1
                        except Parar:
                            raise
                        except Exception as erro:
                            registrar(site, url, "erro", str(erro)[:200])
                        finally:
                            for extra in ctx.pages:
                                if extra != page:
                                    extra.close()
            except Parar as motivo:
                print(f"[{site}] PAREI: verificacao ou limite do site ({motivo}).")
            except Exception as erro:
                print(f"[{site}] falhou: {erro}")
        print("Enviadas hoje:", sum(hoje.values()), hoje)
        ctx.close()


if __name__ == "__main__":
    main()

