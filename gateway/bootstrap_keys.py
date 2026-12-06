"""Cria (ou atualiza) as chaves virtuais do gateway sem passo manual.

Roda dentro do container do gateway, depois que o LiteLLM está no ar. Idempotente: se a chave
já existe no banco, atualiza limites e orçamento para o que está em keys.json.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
MASTER = os.environ["LITELLM_MASTER_KEY"]
KEYS_FILE = os.path.join(os.path.dirname(__file__), "keys.json")


def request(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}{path}", data=data, method=method, headers={
        "Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def wait_ready(seconds=120):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{BASE}/health/readiness", timeout=3)
            return
        except Exception:
            time.sleep(1)
    sys.exit("gateway não ficou pronto")


def main():
    wait_ready()
    for spec in json.load(open(KEYS_FILE, encoding="utf-8")):
        spec = dict(spec)
        env = spec.pop("key_env", None)
        if env:
            spec["key"] = os.environ[env]
        try:
            request("GET", f"/key/info?key={spec['key']}")
            exists = True
        except urllib.error.HTTPError:
            exists = False
        if exists:
            request("POST", "/key/update", spec)
            print(f"chave atualizada: {spec['key_alias']}", flush=True)
        else:
            request("POST", "/key/generate", spec)
            print(f"chave criada: {spec['key_alias']}", flush=True)


if __name__ == "__main__":
    main()
