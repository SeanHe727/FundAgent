"""Freeze what the analyst reads, so that every experiment uses the same data. Offline; never changes a frozen version.

    freeze.py VERSION --daily CODE ... --kept CODE ...

daily funds are used in every round; kept funds are looked at only when a version is about to be settled. Writes
data/equity/frozen/VERSION/CODE/ (input.txt, flags.json, changes.json, parts.json) and a manifest with the checksum of every file, all read-only.
The skill is not part of it: each run saves the one it used. A mistake in frozen data is corrected in a new version, not here.
"""
import argparse, datetime as dt, hashlib, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; HOME = ROOT / "data/equity/frozen"
FILES = ("input.txt", "flags.json", "changes.json", "parts.json")      # versions up to 2026-12-21_v4 have no parts
sha = lambda b: hashlib.sha256(b).hexdigest()


def freeze(version, groups, prepare, commit=None):
    """groups: {"daily": [...], "kept": [...]}. prepare(code) gives code, name, day, text, flags, changes, parts."""
    out = HOME / version; assert not out.exists(), f"{version} is already frozen"
    ready = {c: (g, prepare(c)) for g, codes in groups.items() for c in codes}; funds = {}
    assert len({p["day"] for _, p in ready.values()}) == 1, "the funds do not share one analysis date"
    for c, (g, p) in ready.items():
        (out / c).mkdir(parents=True)
        for name, body in zip(FILES, (p["text"], json.dumps(p["flags"], ensure_ascii=False, indent=1), json.dumps(p["changes"], ensure_ascii=False, indent=1), json.dumps(p.get("parts", {}), ensure_ascii=False, indent=1))): (out / c / name).write_text(body)
        funds[c] = dict(name=p["name"], group=g, day=p["day"], sha256={n: sha((out / c / n).read_bytes()) for n in FILES})
    (out / "manifest.json").write_text(json.dumps(dict(version=version, made=dt.datetime.now().isoformat(timespec="seconds"), commit=commit, funds=funds), ensure_ascii=False, indent=1))
    for f in sorted(out.rglob("*"), reverse=True): f.chmod(0o555 if f.is_dir() else 0o444)
    out.chmod(0o555); return out


def load(version, code):
    """One frozen fund, refused when a file is not what was frozen."""
    folder = HOME / version; m = json.loads((folder / "manifest.json").read_text())["funds"][code]; body = {}
    for n in m["sha256"]:
        b = (folder / code / n).read_bytes(); body[n] = b.decode()
        if sha(b) != m["sha256"][n]: raise ValueError(f"{version}/{code}/{n} has changed since it was frozen")
    return dict(code=code, name=m["name"], day=m["day"], text=body["input.txt"], flags=json.loads(body["flags.json"]), changes=json.loads(body["changes.json"]), parts=json.loads(body.get("parts.json", "{}")), data=version, group=m["group"])


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("version"); a.add_argument("--daily", nargs="+", default=[]); a.add_argument("--kept", nargs="+", default=[]); a = a.parse_args()
    git = lambda *x: subprocess.run(["git", "-C", str(ROOT), *x], capture_output=True, text=True, check=True).stdout.strip(); assert not git("status", "--porcelain"), "commit the program first"
    sys.path.insert(0, str(Path(__file__).resolve().parent)); from prepare import prepare
    print(freeze(a.version, {"daily": a.daily, "kept": a.kept}, prepare, git("rev-parse", "HEAD")))
