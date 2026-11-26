"""Build a typed graph from static language and framework analysis."""
import ast
import json
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from .sources import edges as basic_edges, lines

WEB = re.compile(r"\.(?:[cm]?[jt]s|[jt]sx|html?)$", re.I)
TAGS = re.compile(r"{%\s*(.*?)\s*%}|{#.*?#}", re.S)
DJANGO_VALUE = re.compile(r"""\s*{%\s*(static|url)\s+(['"])(.*?)\2\s*%}(?:[?#].*)?\s*""", re.S)

def location(path, line, end=None, label=None):
    span = {"path":path, "start":line, "end":end if end is not None else line}
    if label:
        span["label"] = label
    return span

def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = dotted(node.value)
        return prefix + "." + node.attr if prefix else ""
    return ""

def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value,str) else None

def keyword(call, name):
    return next((item.value for item in call.keywords if item.arg==name), None)

def assignments(tree):
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    yield target.id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            yield node.target.id, node.value

def python_trees(files):
    trees = {}
    for path, text in files.items():
        if path.endswith((".py",".pyw",".pyi")):
            try:
                trees[path] = ast.parse(text,filename=path)
            except (SyntaxError, ValueError, RecursionError):
                continue
    return trees

def web_facts(files):
    if not any(WEB.search(path) for path in files):
        return None, None
    node = shutil.which("node")
    if not node:
        return None, "Node.js niedostępny. Użyto podstawowych reguł dla JS/TS/HTML."
    analyzer = Path(__file__).parent / "analyzers" / "web.mjs"
    try:
        result = subprocess.run([node,str(analyzer)], input=json.dumps(files), text=True,
                                encoding="utf-8", capture_output=True, timeout=60,
                                env={**os.environ,"NODE_OPTIONS":"","NODE_PATH":""})
        if result.returncode:
            return None, "Analizator JS/TS/HTML niedostępny lub zakończył się błędem. Sprawdź npm install --ignore-scripts."
        return json.loads(result.stdout), None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None, "Analiza JS/TS/HTML nie została ukończona. Użyto podstawowych reguł."

class PythonResolver:
    def __init__(self, files, trees):
        self.files, self.trees = files, trees
        self.scripts = {}
        self.rows = {path:lines(files[path]) for path in trees}
        self.root = None
        self.project = None
        self.jedi = None
        self.partial = False
        self.cache_directory = None
        self.lookups = 0

    def start(self, root):
        import jedi
        self.root, self.jedi = root / "snapshot", jedi
        self.root.mkdir()
        self.cache_directory = jedi.settings.cache_directory
        jedi.settings.cache_directory = str(root / "cache")
        for path in self.trees:
            parts = PurePosixPath(path).parts
            if any(part in ("..",".","/") for part in parts) or "\\" in path:
                continue
            target = self.root.joinpath(*parts)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(self.files[path],encoding="utf-8")
        import sys
        self.project = jedi.Project(str(self.root), environment_path=sys.executable,
                                    sys_path=[str(self.root),str(self.root / "src")],
                                    smart_sys_path=False, load_unsafe_extensions=False)

    def close(self):
        if self.cache_directory is not None:
            import jedi
            jedi.settings.cache_directory = self.cache_directory

    def definitions(self, path, node):
        if not self.jedi or not node:
            return []
        if self.lookups>=6000:
            self.partial = True
            return []
        self.lookups += 1
        try:
            if path not in self.scripts:
                self.scripts[path] = self.jedi.Script(self.files[path],path=str(self.root/path),project=self.project)
            row = self.rows[path][node.end_lineno-1]
            # Python AST columns count UTF-8 bytes, whereas Jedi counts characters.
            column = len(row.encode()[:node.end_col_offset].decode())
            found = self.scripts[path].goto(node.end_lineno,max(0,column-1),follow_imports=True)
        except Exception:
            # An indexer error at one occurrence must not discard the rest of the snapshot.
            self.partial = True
            return []
        result = set()
        for name in found:
            if name.module_path and name.line:
                try:
                    target = name.module_path.relative_to(self.root).as_posix()
                except ValueError:
                    continue
                if target in self.files:
                    result.add((target,name.line,name.type))
        return sorted(result)

def imported_names(tree):
    names = {}
    for item in tree.body:
        if isinstance(item, ast.Import):
            for alias in item.names:
                names[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(item, ast.ImportFrom) and item.level==0 and item.module:
            for alias in item.names:
                names[alias.asname or alias.name] = item.module+"."+alias.name
    return names

def qualified(node, names):
    head, sep, tail = dotted(node).partition(".")
    return names.get(head,head) + sep + tail

def module_files(module, trees):
    stem = module.replace(".","/")
    return [path for prefix in ("","src/") for path in (prefix+stem+".py",prefix+stem+"/__init__.py") if path in trees]

def declared_root(node, settings_path):
    if isinstance(node,ast.Call):
        if dotted(node.func) in {"Path","pathlib.Path"} and len(node.args)==1 and dotted(node.args[0])=="__file__":
            return PurePosixPath(settings_path)
        if isinstance(node.func,ast.Attribute) and node.func.attr=="resolve" and not node.args:
            return declared_root(node.func.value,settings_path)
    if isinstance(node,ast.Attribute) and node.attr=="parent":
        base = declared_root(node.value,settings_path)
        if base is not None:
            return base.parent
    return None

def declarative_path(node, roots):
    path = literal(node)
    if path is not None:
        return path if path and not path.startswith("/") else None
    if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Div):
        base = declarative_path(node.left,roots)
        suffix = literal(node.right)
        if base is not None and suffix and not suffix.startswith("/"):
            return posixpath.normpath(posixpath.join(base,suffix))
    if isinstance(node,ast.Name):
        return roots.get(node.id)
    return None

def configured_dirs(settings, name, roots):
    value = settings.get(name)
    if isinstance(value,(ast.List,ast.Tuple)):
        return [path for node in value.elts if (path:=declarative_path(node,roots)) is not None]
    return []

def template_dirs(settings, roots):
    value = settings.get("TEMPLATES")
    if not isinstance(value,(ast.List,ast.Tuple)):
        return []
    result = []
    for backend in value.elts:
        if isinstance(backend,ast.Dict):
            options = {literal(k):v for k,v in zip(backend.keys,backend.values)}
            if literal(options.get("BACKEND"))=="django.template.backends.django.DjangoTemplates":
                result.extend(configured_dirs(options,"DIRS",roots))
                if isinstance(options.get("APP_DIRS"),ast.Constant) and options["APP_DIRS"].value is True:
                    result.extend(app_dirs(settings,"templates"))
    return result

def app_dirs(settings, suffix):
    apps = settings.get("INSTALLED_APPS")
    if not isinstance(apps,(ast.List,ast.Tuple)):
        return []
    result = []
    for app in apps.elts:
        name = literal(app)
        if name:
            package = name.split(".apps.",1)[0].replace(".","/")
            result.extend((package+"/"+suffix,"src/"+package+"/"+suffix))
    return result

def declared_methods(tree, name, line):
    names = imported_names(tree)
    for node in tree.body:
        if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            continue
        if node.name!=name or not node.lineno<=line<=node.end_lineno:
            continue
        for dec in node.decorator_list:
            target = qualified(dec.func if isinstance(dec,ast.Call) else dec,names)
            methods = {"require_GET":{"GET"}, "require_POST":{"POST"}, "require_safe":{"GET","HEAD"}}
            prefix, _, short = target.rpartition(".")
            if prefix!="django.views.decorators.http":
                continue
            if short in methods:
                return methods[short]
            if short=="require_http_methods" and isinstance(dec,ast.Call) and dec.args:
                arg = dec.args[0]
                if isinstance(arg,(ast.List,ast.Tuple)) and all(literal(value) for value in arg.elts):
                    return {literal(value).upper() for value in arg.elts}
    return None

def registered_routes(module, prefix, trees, resolver, seen=frozenset(), route_chain=()):
    modules = module_files(module,trees)
    if len(modules)!=1 or module in seen:
        return
    path = modules[0]
    tree = trees[path]
    table = dict(assignments(tree)).get("urlpatterns")
    if not isinstance(table,(ast.List,ast.Tuple)):
        return
    names = imported_names(tree)
    for item in table.elts:
        if not isinstance(item,ast.Call) or qualified(item.func,names)!="django.urls.path" or len(item.args)<2:
            continue
        part = literal(item.args[0])
        if part is None:
            continue
        target = item.args[1]
        registration = location(path,item.lineno,item.end_lineno,"rejestracja trasy")
        chain = (*route_chain,registration)
        if isinstance(target,ast.Call) and qualified(target.func,names)=="django.urls.include":
            child = literal(target.args[0]) if target.args else None
            if child and keyword(target,"namespace") is None:
                yield from registered_routes(child,prefix+part,trees,resolver,seen|{module},chain)
            continue
        definitions = [d for d in resolver.definitions(path,target) if d[2]=="function"]
        if not definitions:
            route_symbol = qualified(target,names)
            module_path, _, handler = route_symbol.rpartition(".")
            for candidate in module_files(module_path,trees):
                definitions.extend((candidate,n.lineno,"function") for n in trees[candidate].body
                                   if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==handler)
        if len(definitions)>1:
            # Keep the registration so a duplicate route cannot look unambiguous.
            yield {"path":"/"+prefix+part,"name":literal(keyword(item,"name")),"target":None,"chain":chain}
            continue
        methods = None
        if definitions:
            target_path, target_line, _ = definitions[0]
            methods = declared_methods(trees[target_path],dotted(target).rsplit(".",1)[-1],target_line) if target_path in trees else None
        yield {"path":"/"+prefix+part,"name":literal(keyword(item,"name")),
               "target":definitions[0] if definitions else None,"chain":chain,"methods":methods}

def route_pattern(pattern):
    parts = re.split(r"(<[^>]+>)",pattern)
    regex = {"str":"[^/]+","slug":"[-a-zA-Z0-9_]+","int":"[0-9]+","uuid":"[0-9a-fA-F-]{36}","path":".+"}
    for index in range(1,len(parts),2):
        converter, sep, _ = parts[index][1:-1].partition(":")
        if not sep:
            converter = "str"
        if converter not in regex:
            return None
        parts[index] = regex[converter]
    return re.compile("".join(p if i%2 else re.escape(p) for i,p in enumerate(parts)))

def condition_at(text, offset):
    stack = []
    for match in TAGS.finditer(text):
        if len(text[:match.start()].encode("utf-16-le"))//2>=offset:
            break
        words = (match[1] or "").split(None,1)
        if not words:
            continue
        command = words[0]
        if command in {"if","for","comment","verbatim"}:
            stack.append(match[1])
        elif command in {"else","elif","empty"} and stack:
            stack[-1] += " → "+match[1]
        elif command in {"endif","endfor","endcomment","endverbatim"} and stack:
            stack.pop()
    return stack

def local_url(value, base):
    if not value or not base or re.search(r"{[{%]",value):
        return None
    try:
        url = urlsplit(urljoin(base,value))
        if url.netloc=="atlas.invalid" and url.scheme=="https" and url.path:
            return unquote(url.path.lstrip("/"),errors="strict")
    except (ValueError,UnicodeError):
        pass
    return None

class Graph:
    def __init__(self, files):
        self.files = files
        self.counts = {path:len(lines(text)) for path,text in files.items()}
        self.edges = {}
        self.pending = {}
        self.diagnostics = []

    def edge(self, source, line, kind, target, *, status="resolved", notes=None, evidence=()):
        if source==target or target not in self.files or not 1<=line<=self.counts.get(source,0):
            return
        key = (source,target,line,kind)
        refs = [location(source,line,label="miejsce odwołania")]
        for ref in evidence:
            if 1<=ref["start"]<=ref["end"]<=self.counts.get(ref["path"],0) and ref not in refs:
                refs.append(ref)
        self.edges[key] = {"from":source,"to":target,"line":line,"kind":kind,"status":status,
                           "evidence":refs,**({"detail":notes} if notes else {})}

    def missing(self, source, line, kind, reason):
        if 1<=line<=self.counts.get(source,0):
            self.pending[source,line,kind,reason] = {"from":source,"line":line,"kind":kind,"reason":reason}

    def pick(self, source,line,kind,candidates,notes=None):
        candidates = sorted(set(candidates))
        if len(candidates)==1:
            self.edge(source,line,kind,candidates[0],status="derived",notes=notes)
        else:
            self.missing(source,line,kind,"Kilka zgodnych celów: "+", ".join(candidates) if candidates else "Brak jednoznacznego celu w migawce.")

    def result(self):
        return {"edges":[self.edges[k] for k in sorted(self.edges)],
                "unresolved":[self.pending[k] for k in sorted(self.pending)],"diagnostics":self.diagnostics}

def django_config(trees, resolver):
    route_entries, templates, assets = [], set(), set()
    for path, tree in trees.items():
        values = dict(assignments(tree))
        module = literal(values.get("ROOT_URLCONF"))
        if not module:
            continue
        roots = {key:str(value) for key,node in values.items() if (value:=declared_root(node,path)) is not None}
        templates.update(template_dirs(values,roots))
        assets.update(configured_dirs(values,"STATICFILES_DIRS",roots))
        assets.update(app_dirs(values,"static"))
        for route in registered_routes(module,"",trees,resolver):
            route_entries.append({**route,"pattern":route_pattern(route["path"]),
                "config":location(path,values["ROOT_URLCONF"].lineno,label="konfiguracja tras")})
    return route_entries, sorted(templates), sorted(assets)

def under_dirs(name, dirs, files):
    if name.startswith("/") or ".." in PurePosixPath(name).parts:
        return []
    return [target for directory in dirs
            if (target:=posixpath.normpath(posixpath.join(directory,name))) in files]

def resolve_request(graph, facts, routes, *, value=None, method=None, condition=None):
    source, line, kind = facts["from"], facts["line"], facts["kind"]
    url = value if value is not None else facts.get("url")
    verb = method or facts.get("method")
    tag = DJANGO_VALUE.fullmatch(url or "")
    if not routes:
        return
    if not verb or not url or re.search(r"{[{%]",url) and not tag:
        graph.missing(source,line,kind,"Adres lub metoda HTTP zależy od wartości obliczanej.")
        return
    if tag and tag[1]!="url":
        graph.missing(source,line,kind,"Adres klienta wskazuje zasób statyczny.")
        return
    if tag and tag[1]=="url":
        matching = [row for row in routes if row["name"]==tag[3] and "<" not in row["path"]]
        label = tag[3]
    else:
        if facts.get("externalBase") or url.startswith("//"):
            return
        if not url.startswith("/"):
            target = local_url(url,facts.get("base"))
            if target is None:
                return
            label = "/"+target
        else:
            try:
                label = urlsplit(url).path
            except ValueError:
                return
        matching = [row for row in routes if row["pattern"] and row["pattern"].fullmatch(label)]
    if len(matching)!=1 or not matching[0]["target"]:
        reason = "Kilka zgodnych tras w migawce." if len(matching)>1 else "Trasa lub jej handler nierozstrzygnięte."
        graph.missing(source,line,kind,reason+" "+verb+" "+label)
        return
    row = matching[0]
    if row.get("methods") is not None and verb not in row["methods"]:
        graph.missing(source,line,kind,"Metoda "+verb+" nie pasuje do deklaracji widoku. "+label)
        return
    target, target_line, _ = row["target"]
    notes = verb+" "+row["path"]
    if condition:
        notes += " · "+condition
    graph.edge(source,line,kind,target,status="derived",notes=notes,
               evidence=[row["config"],*row["chain"],location(target,target_line,label="definicja widoku")])

def django_template_links(graph, path, text, dirs):
    if not dirs:
        return
    block = None
    for match in TAGS.finditer(text):
        args = (match[1] or "").split(None,1)
        if not args:
            continue
        command = args[0]
        if block:
            if command=="end"+block:
                block = None
            continue
        if command in {"comment","verbatim"}:
            block = command
            continue
        if command not in {"extends","include"}:
            continue
        line = text.count("\n",0,match.start())+1
        name = re.match(r"""(['"])(.*?)\1(?:\s|$)""",args[1] if len(args)>1 else "")
        candidates = under_dirs(name[2],dirs,graph.files) if name else []
        graph.pick(path,line,command,candidates)

def python_links(graph, trees, resolver, templates):
    for path, tree in trees.items():
        names = imported_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call):
                continue
            symbol = qualified(node.func,names)
            if symbol=="django.shortcuts.render" and templates:
                value = node.args[1] if len(node.args)>1 else keyword(node,"template_name")
                name = literal(value)
                graph.pick(path,node.lineno,"render",under_dirs(name,templates,graph.files) if name else [])
                continue
            if symbol=="importlib.import_module":
                value = node.args[0] if node.args else keyword(node,"name")
                name = literal(value)
                result = module_files(name,trees) if name and not name.startswith(".") else []
                if len(result)==1:
                    graph.edge(path,node.lineno,"dynamic_import",result[0])
                else:
                    graph.missing(path,node.lineno,"dynamic_import","Brak jednoznacznego celu importlib.import_module.")
                continue
            if isinstance(node.func,(ast.Name,ast.Attribute)):
                definitions = resolver.definitions(path,node.func)
                if len(definitions)==1:
                    target, line, kind = definitions[0]
                    if kind in {"function","class"}:
                        graph.edge(path,node.lineno,"call",target,
                                   evidence=[location(target,line,label="definicja symbolu")])
                elif len(definitions)>1:
                    graph.missing(path,node.lineno,"call","Kilka możliwych definicji symbolu.")

def web_links(graph, facts, routes, templates, static_dirs):
    for item in facts["edges"]:
        target = item["to"]
        evidence = [location(target,item["targetLine"],label="definicja symbolu")] if item.get("targetLine") else []
        graph.edge(item["from"],item["line"],item["kind"],target,evidence=evidence)
    for item in facts["unresolved"]:
        graph.missing(item["from"],item["line"],item["kind"],item["reason"])
    for item in facts["resources"]:
        path,line,kind,value = (item[k] for k in ("from","line","kind","value"))
        template = any(directory=="." or path.startswith(directory+"/") for directory in templates)
        conditions = condition_at(graph.files[path],item["offset"]) if template and "offset" in item else []
        if any(c.startswith(("comment","verbatim")) for c in conditions):
            continue
        note = "Warunek szablonu · "+" / ".join(conditions) if conditions else None
        tag = DJANGO_VALUE.fullmatch(value or "") if template else None
        if tag:
            if tag[1]=="static":
                graph.pick(path,line,kind,under_dirs(unquote(tag[3]),static_dirs,graph.files),note)
            else:
                resolve_request(graph,{**item,"kind":"http"},routes,value=value,method="GET",condition=note)
            continue
        if item.get("relativeOnly") and not (value or "").startswith(("./","../","/")):
            graph.missing(path,line,kind,"Specyfikator modułu wymaga mapy importów.")
            continue
        if template and value and not re.match(r"^[a-z][a-z0-9+.-]*:",value,re.I):
            graph.missing(path,line,kind,"Adres zasobu w szablonie zależy od URL renderowanej strony lub konfiguracji statycznej.")
            continue
        target = local_url(value,item.get("base"))
        if target in graph.files:
            graph.edge(path,line,kind,target,status="derived" if note else "resolved",notes=note)
        elif target or (value and re.search(r"{[{%]",value)):
            graph.missing(path,line,kind,"Lokalny zasób lub wartość tagu nie dają się rozwiązać w migawce.")
    for item in facts["requests"]:
        conditions = condition_at(graph.files[item["from"]],item["offset"]) if "offset" in item and templates else []
        if any(c.startswith(("comment","verbatim")) for c in conditions):
            continue
        if any(item["from"].startswith(directory+"/") for directory in templates):
            # The template's disk location is distinct from the URL of the rendered page.
            item = {**item,"base":None}
        resolve_request(graph,item,routes,condition="Warunek szablonu · "+" / ".join(conditions) if conditions else None)

def analyze_relationships(snapshot):
    files = snapshot["files"]
    graph = Graph(files)
    facts, notice = web_facts(files)
    if notice:
        graph.diagnostics.append(notice)
    for edge in basic_edges(snapshot):
        if facts is None or not WEB.search(edge["from"]):
            graph.edge(edge["from"],edge["line"],edge["kind"],edge["to"])
    trees = python_trees(files)
    resolver = PythonResolver(files,trees)
    with tempfile.TemporaryDirectory(prefix="atlas-python-") as directory:
        if trees:
            try:
                resolver.start(Path(directory))
            except (ImportError, OSError, ValueError):
                graph.diagnostics.append("Jedi niedostępny. Użyto podstawowej analizy Pythona.")
                resolver.jedi = None
        try:
            routes,templates,static_dirs = django_config(trees,resolver)
            python_links(graph,trees,resolver,templates)
            if resolver.partial:
                graph.diagnostics.append("Analiza części symboli Pythona przekroczyła limit lub zwróciła błąd.")
        finally:
            resolver.close()
    if facts:
        web_links(graph,facts,routes,templates,static_dirs)
    for path,text in files.items():
        if path.lower().endswith((".html",".htm")) and any(
                directory=="." or path.startswith(directory+"/") for directory in templates):
            django_template_links(graph,path,text,templates)
    return graph.result()
