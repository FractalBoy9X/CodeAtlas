"""Regression tests for reproducible citations, static imports and deterministic standalone export."""
import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from atlas.__main__ import cli, export
from atlas.contract import validate, validate_snapshot
from atlas.sources import edges, snapshot

def description(snap, path="a.py", start=1, end=1):
    item = {"title":"Test","body":"Opis ze źródłem","evidence":[{"path":path,"start":start,"end":end}]}
    return {"version":1,"snapshot":snap["hash"],"overview":item,"areas":[],"entries":[],"cards":[],"hypotheses":[]}

class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "projekt"
        self.root.mkdir()

    def put(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf8")

    def run_cli(self, args):
        with patch("sys.argv", ["atlas", *map(str, args)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli()

    def test_static_relations_and_exclusions(self):
        self.put("pkg/a.py","from .b import label\n")
        self.put("pkg/b.py","raise RuntimeError('must not execute')\n")
        self.put("app.mjs","/* import './fake.mjs'; */\nimport {\n thing\n} from './lib.mjs';\nconst s = \"import './fake.mjs';\";\n")
        self.put("lib.mjs","export const thing=1;")
        self.put("fake.mjs","")
        self.put("index.html",'<script src="app.mjs"></script>')
        self.put("base.html",'<script src="app.mjs"></script><base href="elsewhere/">')
        self.put(".env","secret")
        self.put("node_modules/test.js","")
        (self.root/"symlink").symlink_to(self.root/"pkg/b.py")
        snap = snapshot(str(self.root))
        self.assertFalse({".env","symlink","node_modules/test.js"} & snap["files"].keys())
        self.assertEqual([(e["from"], e["to"], e["line"]) for e in edges(snap)], [
            ("app.mjs","lib.mjs",2),("index.html","app.mjs",1),("pkg/a.py","pkg/b.py",1)])

    def test_schema_bounds_provenance_and_export(self):
        self.put("a.py","a=1\n# </script><script>throw 0</script>\n")
        snap = snapshot(str(self.root))
        valid = description(snap, start=2, end=2)
        doc=export(snap,valid)
        self.assertNotIn("</script><script>throw 0",doc)
        self.assertEqual(doc,export(snap,valid))
        for bad in (description(snap,"absent.py"),description(snap,end=3),description(snap,start=True),
                    {**valid,"color":"red"},{**valid,"snapshot":"x"*64}):
            with self.assertRaises(ValueError):
                validate(bad,snap)
        snap["files"]["a.py"] += "x"
        with self.assertRaises(ValueError):
            validate_snapshot(snap)

    def test_github_snapshot_to_html(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("project-HEAD/a.py","# first\n"*24+"answer = 42\n")
            z.writestr("project-HEAD/../escape","bad")
        def download(req,timeout):
            self.assertEqual(req.full_url,"https://codeload.github.com/example/project/zip/stable")
            return io.BytesIO(archive.getvalue())
        base=self.root.parent
        snap, analysis, out=(base/n for n in ("snapshot.json","analysis.json","map.html"))
        with patch("atlas.sources.urlopen",download):
            self.assertEqual(self.run_cli(["prepare","https://github.com/example/project","--ref","stable","-o",snap]),0)
        data=json.loads(snap.read_text())
        analysis.write_text(json.dumps(description(data,start=25,end=25)))
        self.assertEqual(self.run_cli(["render",snap,analysis,"-o",out]),0)
        page=out.read_text()
        self.assertIn("answer = 42",page)
        self.assertNotIn("../escape",page)
        first=out.read_bytes()
        self.assertEqual(self.run_cli(["render",snap,analysis,"-o",out]),0)
        self.assertEqual(out.read_bytes(),first)

    def test_external_agent_flow_and_atomic_failed_render(self):
        self.put("a.py","print('hello')\n")
        base=self.root.parent
        snap, analysis, output=(base/n for n in ("snapshot.json","analysis.json","map.html"))
        self.assertEqual(self.run_cli(["prepare",self.root,"-o",snap]),0)
        data=json.loads(snap.read_text())
        self.assertEqual(self.run_cli(["inspect",snap,"a.py"]),0)
        analysis.write_text(json.dumps(description(data)))
        self.assertEqual(self.run_cli(["render",snap,analysis,"-o",output]),0)
        before=output.read_bytes()
        analysis.write_text(json.dumps(description(data,end=9)))
        self.assertEqual(self.run_cli(["render",snap,analysis,"-o",output]),1)
        self.assertEqual(output.read_bytes(),before)
