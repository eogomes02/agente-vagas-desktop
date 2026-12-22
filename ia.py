"""Ollama local, so CPU (num_gpu 0), um modelo, respostas em JSON."""
import json, urllib.request

URL = "http://127.0.0.1:11434" 
MODELO = "qwen2.5:7b"



import sqlite3, hashlib
from pathlib import Path

def pedir(instrucao, esquema):
    key = hashlib.sha256(json.dumps([URL,MODELO,instrucao,esquema],sort_keys=True).encode()).hexdigest()
    if URL != "http://127.0.0.1:11434":
        return gerar(instrucao, esquema)
    db = sqlite3.connect(Path(__file__).parent/"dados"/"cache.sqlite3")
    try:
        db.execute("CREATE TABLE IF NOT EXISTS cache(k TEXT PRIMARY KEY, v TEXT)")
        row = db.execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        result = gerar(instrucao, esquema)
        if result is not None:
            db.execute("INSERT OR REPLACE INTO cache VALUES(?,?)",(key,json.dumps(result)))
            db.commit()
        return result
    finally:
        db.close()

def gerar(instrucao, esquema):
    """Devolve um dict no formato do esquema, ou None se a IA falhar."""
    corpo = json.dumps({
        "model": MODELO, "prompt": instrucao, "stream": False, "format": esquema,
        "keep_alive": "5m",
        "options": {"num_gpu": 0, "num_ctx": 4096, "num_thread": 6, "num_predict": 360, "temperature": 0},
    }).encode()
    try:
        req = urllib.request.Request(URL + "/api/generate", corpo, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            dados = json.loads(json.load(r)["response"])
        if isinstance(dados,dict) and dados.keys()==esquema["properties"].keys() and all(
            isinstance(v,list) and len(v)<=30 and all(isinstance(x,str) and 0<len(x)<=800 for x in v)
            for v in dados.values()):
            return dados
    except (OSError, ValueError, KeyError, TypeError):
        return None


def lista(d, chave):
    v = (d or {}).get(chave)
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def esquema(**campos):
    return {"type": "object", "properties": {k: {"type": "array", "items": {"type": "string"}} for k in campos},
            "required": list(campos)}

