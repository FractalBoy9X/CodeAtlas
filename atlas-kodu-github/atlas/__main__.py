"""Command-line entry points for the deterministic Atlas pipeline: prepare, inspect, render."""
import argparse
import json
import sys
import tempfile
import zipfile
from pathlib import Path

from .highlight import make_highlighter
from .contract import ROOT, validate, validate_snapshot
from .relations import analyze_relationships
from .sources import MARKER, category, lines, snapshot

def export(snap, analysis):
    validate_snapshot(snap)
    validate(analysis, snap)
    viewer = ROOT / "viewer"
    graph = analyze_relationships(snap)
    try:
        highlight = make_highlighter()
    except ImportError:
        highlight = None
        graph["diagnostics"].append("Pygments niedostępny. Kod wyświetlany bez kolorów składni.")
    data = {**snap, "analysis": analysis, **graph,
            "files": [{"path":p, "group":category(p), "text":t, "n":len(lines(t)),
                       **(highlight(p,t) if highlight else {})}
                      for p,t in sorted(snap["files"].items())]}
    page = (viewer / "shell.html").read_text(encoding="utf8")
    for token, name in (("__STYLE__", "style.css"), ("__SCENE__", "scene.js"), ("__APP__", "app.js")):
        page = page.replace(token, (viewer / name).read_text(encoding="utf8"), 1)
    return page.replace("__DATA__", json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c"), 1)

def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(content)
            f.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))

def cli():
    parser = argparse.ArgumentParser(prog="python3 -m atlas", description="Atlas kodu · statyczne mapy 3D")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for name, helptext in (("prepare","Migawka źródeł do analizy"),("render","Walidacja opisu i eksport HTML")):
        cmd = cmds.add_parser(name, help=helptext)
        if name=="render":
            cmd.add_argument("snapshot", help="JSON utworzony przez prepare")
            cmd.add_argument("analysis", help="Opis projektu wg analysis-v1.json")
        else:
            cmd.add_argument("source", help="Katalog lub https://github.com/owner/repo")
            cmd.add_argument("--ref", help="Gałąź, tag lub SHA publicznego repozytorium")
            cmd.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="Pomiń ścieżki pasujące do wzorca, np. 'data/*'")
        cmd.add_argument("-o","--out",type=Path,required=True)
    inspect = cmds.add_parser("inspect", help="Indeks lub ponumerowane linie zapisanej migawki")
    inspect.add_argument("snapshot")
    inspect.add_argument("path", nargs="?")
    inspect.add_argument("--start", type=int, default=1)
    inspect.add_argument("--count", type=int, default=40)
    args=parser.parse_args()
    try:
        if args.cmd == "inspect":
            snap=load(args.snapshot)
            validate_snapshot(snap)
            if args.path is None:
                print(snap["name"], snap["hash"])
                for p, t in sorted(snap["files"].items()):
                    print(f"{len(lines(t)):6}  {p}")
            else:
                if args.path not in snap["files"] or args.start < 1 or args.count < 1:
                    raise ValueError("Nieznana ścieżka lub błędny zakres.")
                source_lines = lines(snap["files"][args.path])
                for n in range(args.start, min(len(source_lines)+1, args.start+args.count)):
                    print(f"{n:6}  {source_lines[n-1]}")
            return 0
        out=args.out.expanduser().resolve()
        if out.exists():
            if args.cmd=="prepare":
                existing=load(out)
                validate_snapshot(existing)
            else:
                with out.open(encoding="utf8") as f:
                    if MARKER not in f.read(512):
                        raise ValueError("Plik wyjściowy już istnieje i nie jest mapą Atlasu.")
        if args.cmd=="render":
            snap=load(args.snapshot);analysis=load(args.analysis)
        else:
            snap=snapshot(args.source,args.ref,args.exclude,{out})
            write(out,json.dumps(snap,ensure_ascii=False))
            print(f"Migawka: {out} · {len(snap['files'])} plików · {snap['hash'][:12]}")
            return 0
        write(out,export(snap,analysis))
        print(f"Mapa: {out} · {len(snap['files'])} plików · {snap['hash'][:12]}")
        return 0
    except (ValueError,OSError,zipfile.BadZipFile) as error:
        print("Atlas: "+str(error),file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(cli())
