"""Gera um PDF de teste no diretório temporário da própria prova."""
import json,hashlib,tempfile
from pathlib import Path
def fixture(path):
    import subprocess,sys
    subprocess.run([sys.executable,'-X','utf8',__file__,str(path)],check=True)
def gerar(path):
    from playwright.sync_api import sync_playwright
    import nucleo,html
    path.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        b=pw.chromium.launch()
        page=b.new_page()
        page.set_content('<p>'+html.escape(nucleo.perfil()['nome'])+'</p>')
        pdf=page.pdf(path=str(path/'curriculo.pdf'))
        b.close()
    (path/'versao.json').write_text(json.dumps({'sha256':{'curriculo.pdf':hashlib.sha256(pdf).hexdigest()}}),'utf8')
if __name__=='__main__':
    import sys
    base=Path(__file__).resolve().parent
    if not (base/'perfil.json').exists() and not (base/'dados').exists():
        perfil=dict(respostas_aprovadas=dict(pretensao='2000',ultima='1900',excel='Intermediário',temporario='Sim',fim_semana='Sim',feriados='Sim',noturno='Não',viagens='Não',parentes='Não',conhecidos='Não',ex_empregado='Não'),nome='Pessoa Teste',contato='teste@example.invalid',competencias=['Windows','Excel','Suporte','Redes'],cursos=['Informática'],idiomas='Português',fatos={f'F{i}':v for i,v in enumerate(['Suporte ao usuário','Planilhas de inventário','Redes locais','Manutenção de computadores e Windows','Chamados de TI','Organização de documentos','Cursando ADS'],1)})
        with (base/'perfil.json').open('x',encoding='utf8') as fp:json.dump(perfil,fp)
        with tempfile.TemporaryDirectory() as tmp:
            gerar(Path(tmp))
            for nome in ('suporte.pdf','administrativo.pdf'):
                if not (base/nome).exists():
                    with (base/nome).open('xb') as fp:fp.write((Path(tmp)/'curriculo.pdf').read_bytes())
    if len(sys.argv)>1:
        gerar(Path(sys.argv[1]));sys.exit()
    with tempfile.TemporaryDirectory() as tmp:gerar(Path(tmp))
    print('Fixture temporária validada.')

