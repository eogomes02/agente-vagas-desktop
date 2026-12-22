from pathlib import Path
import zipfile,json
def pacote():
    root=Path(__file__).resolve().parent
    d=root/'extensao'
    version=json.loads((d/'manifest.json').read_text('utf8'))['version']
    path=root/f'AI-Job-Agent-{version}.xpi'
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for f in ('manifest.json','janela.html','popup.js','popup.html','background.js','nativas.js','cinco.js','runner.js','form.js'):
            z.write(d/f,f)
        z.writestr('local.js','const localPair=null;')
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
    return path
if __name__=='__main__': print(pacote().name)

