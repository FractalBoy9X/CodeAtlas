"""Acceptance cases for typed, evidence-backed relations and offline syntax spans."""
import importlib.util
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from atlas.highlight import make_highlighter
from atlas.relations import analyze_relationships

def web_available():
    return bool(shutil.which("node")) and subprocess.run(
        ["node","--input-type=module","-e","await import('typescript'); await import('parse5');"],
        cwd=Path(__file__).resolve().parents[1],capture_output=True
    ).returncode==0

HAS_WEB = web_available()

def graph(files):
    return analyze_relationships({"files":files})

def routes(decorator=""):
    return {
        "config/settings.py": """from pathlib import Path
ROOT_URLCONF = "config.urls"
BASE_DIR = Path(__file__).resolve().parent.parent
INSTALLED_APPS = ["dashboard"]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "DIRS": [BASE_DIR / "templates"]}]
""",
        "config/urls.py": """from django.urls import path, include
urlpatterns = [path("api/", include("dashboard.urls"))]
""",
        "dashboard/urls.py": """from django.urls import path
from dashboard import views
urlpatterns = [path("items/", views.items, name="items")]
""",
        "dashboard/views.py": """from django.shortcuts import render
from django.views.decorators.http import require_POST
"""+decorator+"""def items(request):
    return render(request, "page.html")
""",
        "dashboard/static/dashboard/app.js": 'fetch(`/api/items/?cursor=${next}`);',
        "dashboard/static/dashboard/site.css": "body {color: teal;}",
        "templates/base.html": "<main>{% block body %}{% endblock %}</main>",
        "templates/part.html": "<p>Fragment</p>",
        "templates/page.html": """{% extends "base.html" %}
{% block body %}
{% include "part.html" %}
<link rel="stylesheet" href="{% static 'dashboard/site.css' %}?v=2">
{% if enabled %}<script src="{% static 'dashboard/app.js' %}?v=2"></script>{% endif %}
<form method="post" action="{% url 'items' %}"></form>
{% endblock %}
""",
    }

class RelationTests(unittest.TestCase):
    @unittest.skipUnless(HAS_WEB, "Wymaga npm install --ignore-scripts")
    def test_typescript_alias_reexport_and_literal_import(self):
        result = graph({
            "tsconfig.json": '{"compilerOptions":{"paths":{"@lib/*":["./lib/*"]}}}',
            "app.ts": '''import { run } from "@lib/public";
run();
const dynamic = import("./lib/work.js");
function load(name: string) { return import(name); }
''',
            "lib/public.ts": 'export { run } from "./work.js";',
            "lib/work.ts": "export function run() { return 3; }",
        })
        actual = {(e["kind"],e["from"],e["line"],e["to"]) for e in result["edges"]}
        self.assertEqual(actual,{
            ("import","app.ts",1,"lib/public.ts"), ("reexport","lib/public.ts",1,"lib/work.ts"),
            ("call","app.ts",2,"lib/work.ts"), ("dynamic_import","app.ts",3,"lib/work.ts"),
        })
        self.assertTrue(any(e["kind"]=="dynamic_import" and e["line"]==4 for e in result["unresolved"]))

    @unittest.skipUnless(HAS_WEB, "Wymaga npm install --ignore-scripts")
    def test_plain_html_base_css_and_inline_source_location(self):
        result = graph({
            "index.html": '''<base href="./assets/">
<link rel="stylesheet" href="site.css?v=7">
<script type="module">
  import "./module.js";
</script>
<script src="https://elsewhere.example/script.js"></script>
''',
            "assets/module.js": "export {};",
            "assets/site.css": "a{}",
            "script.js": "throw new Error('must not execute');",
        })
        self.assertEqual([(e["kind"],e["line"],e["to"]) for e in result["edges"]],
                         [("import",4,"assets/module.js"),("stylesheet",2,"assets/site.css")])

    @unittest.skipUnless(HAS_WEB, "Wymaga npm install --ignore-scripts")
    def test_django_http_and_template_evidence(self):
        result = graph(routes())
        rows = { (e["from"],e["kind"]):e for e in result["edges"] }
        http = rows["dashboard/static/dashboard/app.js","http"]
        self.assertEqual(http["to"],"dashboard/views.py")
        self.assertEqual([(r["path"],r["start"]) for r in http["evidence"]],[
            ("dashboard/static/dashboard/app.js",1),("config/settings.py",2),
            ("config/urls.py",2),("dashboard/urls.py",3),("dashboard/views.py",3),
        ])
        self.assertEqual(rows["templates/page.html","form"]["detail"],"POST /api/items/")
        self.assertEqual(rows["templates/page.html","script"]["detail"],"Warunek szablonu · if enabled")
        self.assertIn(("templates/page.html","include"),rows)
        self.assertIn(("templates/page.html","extends"),rows)
        self.assertIn(("templates/page.html","stylesheet"),rows)
        self.assertIn(("dashboard/views.py","render"),rows)

    @unittest.skipUnless(HAS_WEB, "Wymaga npm install --ignore-scripts")
    def test_django_method_mismatch_and_ambiguous_route(self):
        result = graph(routes("@require_POST\n"))
        self.assertFalse(any(e["kind"]=="http" for e in result["edges"]))
        self.assertTrue(any(e["kind"]=="http" and "Metoda GET" in e["reason"] for e in result["unresolved"]))
        self.assertTrue(any(e["kind"]=="form" for e in result["edges"]))

        files = routes()
        files["other/settings.py"] = 'ROOT_URLCONF = "other.urls"'
        files["other/urls.py"] = ('from django.urls import path\nfrom dashboard import views\n'
                                  'urlpatterns = [path("api/items/", views.items)]')
        result = graph(files)
        self.assertFalse(any(e["kind"]=="http" for e in result["edges"]))
        self.assertTrue(any(e["kind"]=="http" and "Kilka" in e["reason"] for e in result["unresolved"]))

    @unittest.skipUnless(importlib.util.find_spec("jedi"), "Wymaga Jedi")
    def test_jedi_follows_python_alias(self):
        with patch("atlas.relations.web_facts",return_value=(None,None)):
            result = graph({"main.py":"from api import f as run\nrun()\n",
                            "api.py":"def f():\n    raise RuntimeError('must not execute')\n"})
        edge = next(e for e in result["edges"] if e["kind"]=="call")
        self.assertEqual(edge["to"],"api.py")
        self.assertEqual(edge["evidence"][-1]["start"],1)

    @unittest.skipUnless(importlib.util.find_spec("pygments"), "Wymaga Pygments")
    def test_highlight_multiline_and_utf16_columns(self):
        highlight = make_highlighter()
        source = 'x = """one\ntwo"""\nprint("😀", 2)\n'
        python = highlight("x.py",source)
        self.assertEqual(python["language"],"Python")
        self.assertIn([0,6,"str"],python["syntax"][2])
        column = len('print("😀", '.encode("utf-16-le"))//2
        self.assertIn([column,1,"num"],python["syntax"][3])
        self.assertEqual(highlight("x.html","{% extends 'base.html' %}")["language"],"HTML+Django/Jinja")
