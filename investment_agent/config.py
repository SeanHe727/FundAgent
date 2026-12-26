"""Secrets. A key is read when asked for, never stored in a module variable, printed or logged."""
import os
import pathlib

from pydantic import SecretStr

ROOT = pathlib.Path(__file__).resolve().parents[1]
NAME, OPENAI, MINIMAX = "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "MINIMAX_API_KEY"


class MissingKey(RuntimeError):
    pass


def _from_file(path, name):
    """Value of this name in a .env file, or None. Error messages never quote the file."""
    if not path.is_file(): return None
    value = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().removeprefix("export ").lstrip(); key, eq, v = line.partition("=")
        if not eq or key.strip() != name: continue
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'": v = v[1:-1]
        else: v = v.split(" #")[0].strip()
        value = v
    return value


def _key(name, env_file):
    """The key as a SecretStr (prints as ***). The environment wins over .env."""
    value = (os.environ.get(name) or "").strip() or _from_file(pathlib.Path(env_file), name)
    if not value: raise MissingKey(f"{name} is not set in the environment or in .env")
    if any(c.isspace() for c in value): raise MissingKey(f"{name} contains whitespace; check how it was pasted")
    return SecretStr(value)


def deepseek_api_key(env_file=ROOT / ".env"): return _key(NAME, env_file)
def openai_api_key(env_file=ROOT / ".env"): return _key(OPENAI, env_file)
def minimax_api_key(env_file=ROOT / ".env"): return _key(MINIMAX, env_file)
