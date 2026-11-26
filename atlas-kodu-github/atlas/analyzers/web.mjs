import { readFileSync } from "node:fs";
import path from "node:path";
import ts from "typescript";
import { parse } from "parse5";

const sources = JSON.parse(readFileSync(0, "utf8"));
const root = "/atlas-snapshot";
const absolute = name => path.posix.resolve(root, name);
const files = new Map(Object.entries(sources).map(([name, text]) => [absolute(name), text]));
const relative = name => path.posix.relative(root, name);
const jsFile = /\.(?:[cm]?[jt]s|[jt]sx)$/i;
const htmlFile = /\.html?$/i;
const edges = [], requests = [], resources = [], unresolved = [];
const projectPaths = [...files.keys()].filter(name => jsFile.test(name));
const virtual = {
  getCurrentDirectory: () => root,
  fileExists: name => files.has(name),
  readFile: name => files.get(name),
  directoryExists: name => [...files.keys()].some(file => file.startsWith(name + "/")),
  realpath: name => name,
  readDirectory: (dir, extensions, excludes, includes, depth) => ts.matchFiles(
    dir, extensions, excludes, includes, true, root, depth,
    directory => {
      const children = [...files.keys()].filter(p => p.startsWith(directory + "/"))
        .map(p => p.slice(directory.length+1));
      return {
        files: children.filter(p => !p.includes("/")),
        directories: [...new Set(children.filter(p => p.includes("/")).map(p => p.split("/")[0]))]
      };
    }, name => name)
};
const defaults = {allowJs:true, noLib:true, noEmit:true, types:[], module:ts.ModuleKind.ESNext,
  moduleResolution:ts.ModuleResolutionKind.Bundler, target:ts.ScriptTarget.Latest};
const configs = new Map();
function configFor(file) {
  const directory = path.posix.dirname(file);
  return ts.findConfigFile(directory, virtual.fileExists) ||
    ts.findConfigFile(directory, virtual.fileExists, "jsconfig.json") || "";
}
const byConfig = new Map();
for (const name of projectPaths) {
  const config = configFor(name);
  if (!byConfig.has(config)) byConfig.set(config,[]);
  byConfig.get(config).push(name);
}
function compilerOptions(config) {
  if (configs.has(config)) return configs.get(config);
  const raw = config ? ts.readConfigFile(config, virtual.readFile) : {};
  const parsed = raw.config ? ts.parseJsonConfigFileContent(raw.config, {
    ...virtual, useCaseSensitiveFileNames:true
  }, path.posix.dirname(config), undefined, config) : {};
  // Use the project resolution mode and aliases, while only reading the snapshot.
  const result = {...defaults, ...parsed.options, allowJs:true, noLib:true, noEmit:true, types:[]};
  configs.set(config,result);
  return result;
}

function resolveModule(name, from, options, mode) {
  const result = ts.resolveModuleName(name,from,options,virtual,undefined,undefined,mode);
  if (!result.resolvedModule && /^\.[./].*\.m?js[?#]/.test(name) && /\.m?js$/.test(from)) {
    // Browser ESM allows query strings on relative script URLs.
    const clean = name.split(/[?#]/,1)[0];
    return ts.resolveModuleName(clean,from,options,virtual,undefined,undefined,mode);
  }
  return result;
}
function addEdge(from,line,kind,to,targetLine) {
  if (from!==to) edges.push({from,line,kind,to,targetLine});
}
function stringValue(node) {
  return node && (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) ? node.text : null;
}
function requestURL(node) {
  const direct = stringValue(node);
  if (direct!==null) return direct;
  if (node && ts.isTemplateExpression(node) && /[?#]/.test(node.head.text)) return node.head.text;
  return null;
}

function scanJS(file, options, checker, origin, offset=0, inlineBase=null) {
  const source = relative(origin.fileName);
  const lineOf = node => origin.getLineAndCharacterOfPosition(offset+node.getStart(file)).line+1;
  function globalName(node, name) {
    if (!ts.isIdentifier(node) || node.text!==name) return false;
    const declarations = checker?.getSymbolAtLocation(node)?.declarations || [];
    return declarations.every(d=>d.getSourceFile()!==file && ts.isPropertyAccessExpression(d) &&
      ts.isIdentifier(d.expression) && ["globalThis","window"].includes(d.expression.text));
  }
  function moduleEdge(node, specifier, kind, mode) {
    const name = stringValue(specifier);
    if (name===null) {
      unresolved.push({from:source,line:lineOf(node),kind,reason:"Ścieżka modułu zależy od wartości obliczanej."});
      return;
    }
    const resolution = resolveModule(name,origin.fileName,options,mode);
    const target = resolution.resolvedModule?.resolvedFileName;
    if (target && files.has(target)) addEdge(source,lineOf(node),kind,relative(target));
    else if (name.startsWith(".") || Object.keys(options.paths || {}).some(pattern=>{
      const [prefix,suffix] = pattern.split("*");
      return suffix===undefined ? name===prefix : name.startsWith(prefix) && name.endsWith(suffix);
    })) unresolved.push({from:source,line:lineOf(node),kind,reason:"Brak lokalnego celu modułu "+name+"."});
  }
  function visit(node) {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      if (node.moduleSpecifier) {
        const kind = ts.isExportDeclaration(node) ? "reexport" :
          node.importClause?.isTypeOnly ? "type_import" : "import";
        if (inlineBase) resources.push({from:source,line:lineOf(node),kind,value:stringValue(node.moduleSpecifier),base:inlineBase.href,relativeOnly:true});
        else moduleEdge(node,node.moduleSpecifier,kind);
      }
    } else if (ts.isCallExpression(node)) {
      const callee = node.expression;
      const first = node.arguments[0];
      if (callee.kind===ts.SyntaxKind.ImportKeyword || (checker && globalName(callee,"require"))) {
        const kind = callee.kind===ts.SyntaxKind.ImportKeyword ? "dynamic_import" : "import";
        if (inlineBase && stringValue(first)!==null) {
          resources.push({from:source,line:lineOf(node),kind,value:stringValue(first),base:inlineBase.href,relativeOnly:true});
        } else if (!inlineBase || stringValue(first)===null) {
          moduleEdge(node,first,kind,callee.kind===ts.SyntaxKind.ImportKeyword?ts.ModuleKind.ESNext:ts.ModuleKind.CommonJS);
        }
      } else if (checker && (globalName(callee,"fetch") || (ts.isPropertyAccessExpression(callee) &&
                 callee.name.text==="fetch" && ["window","globalThis"].some(name=>globalName(callee.expression,name))))) {
        const url = requestURL(first);
        const optionsNode = node.arguments[1];
        let method = "GET";
        if (optionsNode) {
          method = null;
          if (ts.isObjectLiteralExpression(optionsNode)) {
            const props = optionsNode.properties;
            if (props.every(p => ts.isPropertyAssignment(p) && (ts.isIdentifier(p.name) || ts.isStringLiteral(p.name)))) {
              const property = props.findLast(p=>p.name.text==="method");
              method = property ? stringValue(property.initializer)?.toUpperCase() : "GET";
            }
          }
        }
        requests.push({from:source,line:lineOf(node),kind:"http",url,method:method || null});
      } else if (checker) {
        const declaration = checker.getResolvedSignature(node)?.getDeclaration();
        const target = declaration?.getSourceFile();
        if (target && target!==file && files.has(target.fileName) && !target.isDeclarationFile) {
          addEdge(source,lineOf(node),"call",relative(target.fileName),
            target.getLineAndCharacterOfPosition(declaration.getStart(target)).line+1);
        }
      }
    }
    ts.forEachChild(node,visit);
  }
  visit(file);
}

for (const [config,names] of byConfig) {
  const options = compilerOptions(config);
  const host = {
    ...virtual,
    getCanonicalFileName: name => name,
    useCaseSensitiveFileNames: () => true,
    getNewLine: () => "\n",
    getDefaultLibFileName: () => "",
    writeFile: () => {},
    resolveModuleNameLiterals(literals, from, _redirect, options, sourceFile) {
      return literals.map(literal=>resolveModule(literal.text,from,options,
        ts.getModeForUsageLocation(sourceFile,literal,options)));
    },
    getSourceFile(name, languageVersion) {
      const text = files.get(name);
      return text===undefined ? undefined : ts.createSourceFile(name,text,languageVersion,true);
    }
  };
  const program = ts.createProgram(names,options,host);
  const checker = program.getTypeChecker();
  for (const name of names) {
    const file = program.getSourceFile(name);
    if (file) scanJS(file,options,checker,file);
  }
}

function htmlNodes(node) {
  const children = node.childNodes || [];
  // Template elements are inert until cloned by code.
  return [node,...children.flatMap(htmlNodes)];
}
for (const [name,text] of files) {
  if (!htmlFile.test(name)) continue;
  const doc = parse(text,{sourceCodeLocationInfo:true});
  const origin = ts.createSourceFile(name,text,ts.ScriptTarget.Latest);
  const nodes = htmlNodes(doc).filter(node=>node.sourceCodeLocation?.startTag);
  const attrs = node => Object.fromEntries(node.attrs.map(a=>[a.name,a.value]));
  const baseNode = nodes.find(node=>node.tagName==="base" && attrs(node).href!==undefined);
  const defaultBase = new URL(relative(name).split("/").map(encodeURIComponent).join("/"),"https://atlas.invalid/");
  let base = defaultBase;
  if (baseNode) {
    const href = attrs(baseNode).href;
    try { base = /\{[{%]/.test(href) ? null : new URL(href,defaultBase); }
    catch { base = null; }
  }
  for (const node of nodes) {
    const a = attrs(node), loc = node.sourceCodeLocation;
    const line = loc.startLine;
    const tag = node.tagName;
    if (!node.namespaceURI.endsWith("/xhtml")) continue;
    if (tag==="script" && a.src) resources.push({from:relative(name),line,offset:loc.startOffset,kind:"script",value:a.src,base:base?.href});
    if (tag==="link" && a.rel?.toLowerCase().split(/\s+/).includes("stylesheet") && a.href) {
      resources.push({from:relative(name),line,offset:loc.startOffset,kind:"stylesheet",value:a.href,base:base?.href});
    }
    if (tag==="form" && a.action && a.method?.toLowerCase()!=="dialog") {
      const method = a.method?.toLowerCase();
      requests.push({from:relative(name),line,offset:loc.startOffset,kind:"form",url:a.action,
        method:method && /\{[{%]/.test(method) ? null : method==="post" ? "POST":"GET",
        base:base?.href,externalBase:base?.origin!==defaultBase.origin});
    }
    if (tag==="script" && a.type?.trim().toLowerCase()==="module" && a.src===undefined) {
      const offset = loc.startTag.endOffset;
      const actual = text.slice(offset, loc.endTag?.startOffset ?? loc.endOffset);
      const embedded = ts.createSourceFile(name+".inline.mjs",actual,ts.ScriptTarget.Latest,true);
      // Preserve original line positions while parsing only the inline script body.
      scanJS(embedded,defaults,null,origin,offset,base || new URL("https://unresolved.invalid/"));
    }
  }
}
process.stdout.write(JSON.stringify({edges,resources,requests,unresolved}));
