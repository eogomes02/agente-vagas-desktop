"""Manutenção local, sem conteúdo de formulários ou credenciais."""
import json,logging,logging.handlers,os,sqlite3,subprocess,threading,time,re
from pathlib import Path
import politica
_lock=threading.Lock()
_logs={}
def registro(pasta,categoria,site='local',etapa='rotina',vaga=0):
    try:
        with _lock:
            if pasta not in _logs:
                dest=Path(pasta)/'logs'
                dest.mkdir(parents=True,exist_ok=True)
                log=logging.Logger('agente')
                log.addHandler(logging.handlers.RotatingFileHandler(dest/'operacao.jsonl',maxBytes=1000000,backupCount=5,encoding='utf8',delay=True))
                _logs[pasta]=log
        def codigo(x):
            return x if isinstance(x,str) and re.fullmatch('[a-zA-Z_0-9]{1,24}',x) else 'outro'
        item=dict(hora=politica.hora().isoformat(),categoria=codigo(categoria),site=codigo(site),etapa=codigo(etapa),vaga=vaga if isinstance(vaga,int) else 0)
        with _lock:
            log=_logs[pasta]
            try:log.info(json.dumps(item))
            finally:log.handlers[0].close()
    except OSError:logging.error('Falha no log local')

def backup(db,pasta,hoje):
    diretorio=Path(pasta)/'backups'
    diretorio.mkdir(exist_ok=True,parents=True)
    destino=diretorio/('fila-'+hoje+'.sqlite3')
    if destino.exists():return
    tmp=destino.with_suffix('.tmp')
    copia=sqlite3.connect(tmp)
    try:
        db.backup(copia,pages=128,sleep=.1)
        if copia.execute('pragma quick_check').fetchone()[0]!='ok':raise sqlite3.DatabaseError('backup')
    finally:copia.close()
    tmp.replace(destino)
    for p in sorted(diretorio.glob('fila-????-??-??.sqlite3'))[:-7]:p.unlink()
    registro(pasta,'backup')

def aviso(db,motivo,site='local'):
    k='aviso_'+motivo
    if time.time()-float(politica.valor(db,k))<3600:return False
    politica.gravar(db,k,time.time())
    import motor
    registro(motor.DATA,'aviso',site,motivo)
    if os.name=='nt' and motor.DATA==motor.ROOT/'dados':
        subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-File',str(motor.ROOT/'aviso.ps1'),motivo,site],creationflags=subprocess.CREATE_NO_WINDOW)
    return True

def garantir_waterfox(pasta):
    if os.name!='nt':return
    import psutil
    if any((p.info['name'] or '').lower()=='waterfox.exe' for p in psutil.process_iter(['name'])):return
    exe=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Waterfox'/'waterfox.exe'
    if not exe.is_file():
        registro(pasta,'indisponivel',etapa='waterfox')
        return
    opcoes=subprocess.STARTUPINFO()
    opcoes.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    opcoes.wShowWindow=7
    subprocess.Popen([str(exe)],startupinfo=opcoes)
    registro(pasta,'iniciado',etapa='waterfox')

def manter(db,pasta):
    import cinco,motor
    backup(db,pasta,cinco.dia())
    if not motor.run.is_set():return
    if time.time()-motor.last_ping>100:
        if pasta==motor.ROOT/'dados':garantir_waterfox(pasta)
        aviso(db,'extensao')
    if db.execute("select 1 from sqlite_master where name='pergunta_vaga'").fetchone():
        qtd=db.execute("""select count(*) from pergunta_vaga pv join navegacao z using(id)
            where z.situacao='revisao'""").fetchone()[0]
        if qtd>int(politica.valor(db,'qtd_perguntas')):aviso(db,'pergunta')
        politica.gravar(db,'qtd_perguntas',qtd)
    for site,t in cinco.por_site(db).items():
        k='ciclo_'+site
        if t['ciclo']>int(politica.valor(db,k,1)):aviso(db,'meta',site)
        politica.gravar(db,k,t['ciclo'])

def rotina():
    import motor
    db=motor.n.banco(motor.DATA)
    try:
        while not motor.stop.wait(30):
            try:
                if os.name=='nt':
                    import ctypes
                    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if motor.run.is_set() else 0x80000000)
                manter(db,motor.DATA)
            except Exception as e:registro(motor.DATA,type(e).__name__,etapa='manutencao')
    finally:
        if os.name=='nt':
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        db.close()

