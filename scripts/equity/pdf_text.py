"""PDF to text for the saved fund reports: python -I pdf_text.py <raw/ths> <text>. Skips what is done. Downloaded files are only read, by pypdf."""
import pathlib, sys, concurrent.futures as cf
def one(a):
    import pypdf
    src, out = a
    try: t = "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(src).pages)
    except Exception as e: return f"FAILED {src} {type(e).__name__} {e}"
    out.parent.mkdir(parents=True, exist_ok=True); out.write_text(t); return None if len(t) > 3000 else f"SHORT {src} {len(t)}"
if __name__ == "__main__":
    a, b = map(pathlib.Path, sys.argv[1:3]); todo = [(f, b / f.parent.name / (f.stem + ".txt")) for f in sorted(a.glob("*/*.pdf"))]; todo = [x for x in todo if not x[1].exists()]
    with cf.ProcessPoolExecutor(3) as ex: bad = [r for r in ex.map(one, todo) if r]
    print(len(todo), "read;", bad)
