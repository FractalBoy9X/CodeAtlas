"use strict";
const D=JSON.parse(document.getElementById("dataset").textContent), A=D.analysis;
const files=new Map(D.files.map(f=>[f.path,f]));
const $=id=>document.getElementById(id);
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
const button=(label,cls,fn)=>{const b=el("button",cls,label);b.type="button";b.onclick=fn;return b;};
const labels={cards:"Jak to działa",areas:"Obszary odpowiedzialności",entries:"Punkty wejścia",hypotheses:"Hipotezy",overview:"O projekcie"};
const verbs = {
  import:"importuje", type_import:"importuje typy", dynamic_import:"importuje dynamicznie",
  reexport:"reeksportuje z", call:"wywołuje", script:"ładuje skrypt",
  stylesheet:"ładuje CSS", render:"renderuje", extends:"dziedziczy po", include:"dołącza",
  form:"wysyła formularz do", http:"wysyła żądanie do"
};
const edgeLabel = e => e.from+" "+(verbs[e.kind] || "odwołuje się do")+" "+e.to;
function relationHint(e) {
  return e.status==="derived" ? "Wyprowadzone z konfiguracji lub frameworka" : "Rozwiązane statycznie";
}
let tab="stories",query="",active="",ticket=null,refIndex=0;
const folders = folderIndex(D.files);
const scene = atlasScene($("sceneCanvas"), folders, D.edges, openFile, openEdge, openFolder, openBundle);
const selectGrid = folderGrid($("map"), folders, openFile, openFolder);
let view = "scene", previousView = "scene", scope = null;
let selection = {paths:[],file:"",folder:null};
let showLinks = true, showCalls = false;
function setView(next) {
  view = next;
  const isScene = view==="scene";
  $("viewScene").checked = isScene;
  $("viewFolders").checked = !isScene;
  $("sceneStage").hidden = $("mapContext").hidden = !isScene;
  $("mapScroll").hidden = isScene;
  $("viewTitle").textContent = isScene ? "Mapa 3D" : "Katalogi";
  if (isScene) scene.refresh();
  else selectGrid(selection.paths,selection.file,selection.folder);
}
function setScope(dir) {
  scope = dir;
  scene.scope(dir);
  updateMapControls();
}
function setSelection(paths=[],file="",folder=null,edge=null) {
  selection = {paths,file,folder:folder ?? (file ? directoryOf(file) : null)};
  if (scope!==null && selection.folder!==null && selection.folder!==scope) setScope(null);
  scene.select(paths,file,selection.folder,edge);
  if (view==="folders") selectGrid(paths,file,selection.folder);
  updateMapControls();
}
function updateMapControls() {
  $("scopeLabel").textContent = scope===null ? "Cały projekt" : folderTitle(scope);
  const focus = $("focusFolder");
  focus.hidden = scope===null && selection.folder===null;
  focus.textContent = scope===null ? "Izoluj katalog" : "Pokaż całość";
  const edges = $("linksButton");
  edges.disabled = !scene.canLink();
  edges.setAttribute("aria-pressed",String(showLinks && !edges.disabled));
}
$("viewScene").onchange = ()=>setView("scene");
$("viewFolders").onchange = ()=>setView("folders");
$("focusFolder").onclick = ()=>setScope(scope===null ? selection.folder : null);
$("zoomIn").onclick = ()=>scene.scale(1.2);
$("zoomOut").onclick = ()=>scene.scale(1/1.2);
$("fitScene").onclick = scene.reset;
$("linksButton").onclick = ()=>{
  showLinks = !showLinks;
  scene.setLinks(showLinks);
  updateMapControls();
};
$("callsButton").hidden = !D.edges.some(e=>e.kind==="call");
$("callsButton").onclick = ()=>{
  showCalls = !showCalls;
  $("callsButton").setAttribute("aria-pressed",String(showCalls));
  scene.setCalls(showCalls);
  updateMapControls();
};
function setScreen(full) {
  const root = document.documentElement;
  const wasFull = root.classList.contains("visual-only");
  root.classList.toggle("visual-only", full);
  $("screenFull").checked = full;
  $("screenInterface").checked = !full;
  if (full && !wasFull) {
    previousView = view;
    setView("scene");
    root.requestFullscreen?.().catch(()=>{});
  } else if (!full && wasFull) {
    setView(previousView);
    if (document.fullscreenElement===root) document.exitFullscreen?.().catch(()=>{});
  }
  scene.refresh();
}
$("screenFull").onchange = ()=>setScreen(true);
$("screenInterface").onchange = ()=>setScreen(false);
document.addEventListener("fullscreenchange",()=>{
  if (!document.fullscreenElement && document.documentElement.classList.contains("visual-only")) setScreen(false);
});
setSelection();
document.title=D.name+" · Atlas kodu";
$("name").textContent=D.name;$("project").textContent=D.name;$("intro").textContent=A.overview.body;
$("counts").textContent=quantity(folders.size,"katalog","katalogi","katalogów")+" · "+fileCount(D.files.length);
$("revision").textContent="Migawka "+D.hash.slice(0,12);$("revision").title=D.origin;
$("basis").onclick=()=>openItem("overview",0);
function setTab(t){tab=t;for(const id of ["files","stories"])$(id).setAttribute("aria-pressed",String(t===id));browse();}
$("stories").onclick=()=>setTab("stories");$("files").onclick=()=>setTab("files");
const legend=$("legend");
legend.append(el("strong","","Jak czytać mapę"),el("p","","Platforma oznacza katalog, a bryła otwiera plik. Wysokość bryły rośnie logarytmicznie z liczbą linii. Przeciągnij scenę, aby ją przesunąć."));
for(const [g,colors] of Object.entries(PALETTE)){
  if(!D.files.some(f=>f.group===g))continue;
  const row=el("div"),dot=el("i","dot");dot.style.background=colors[1];row.append(dot,g);legend.append(row);
}
legend.append(el("p","","Bursztynowy kolor oznacza wybrany plik, a obrys pozostałe źródła karty. Strzałka prowadzi od miejsca odwołania do jego celu. Brązowy łuk oznacza odwołanie wychodzące, a niebieski przychodzące. Po wyborze katalogu liczba na wspólnym łuku wskazuje liczbę odwołań między platformami. Przycisk Wywołania dodaje do sceny wywołania funkcji."),
  el("p","",D.origin+" · "+D.hash.slice(0,12)),el("p","",Object.entries(D.omitted).map(([k,v])=>k+" ("+v+")").join(" · ")||"Wszystkie odczytane pliki w zakresie."));
for (const note of D.diagnostics || []) legend.append(el("p","muted",note));
$("legendButton").onclick=()=>{legend.hidden=!legend.hidden;$("legendButton").setAttribute("aria-expanded",String(!legend.hidden));};
function fileRows(host){
  host.replaceChildren();const found=D.files.filter(f=>f.path.toLowerCase().includes(query.toLowerCase()));
  if(!found.length)host.append(el("p","muted","Brak pasujących plików."));
  for(const f of found){
    const b=button("","row file",()=>openFile(f.path));b.dataset.key="file:"+f.path;
    const dot=el("i","dot");dot.style.background=PALETTE[f.group][1];b.append(dot,f.path);host.append(b);
  }
  mark();
}
function mark(){for(const b of document.querySelectorAll(".row"))b.classList.toggle("active",b.dataset.key===active);}
function browse(){
  const host=$("browse");host.replaceChildren();
  if(tab==="files"){
    const input=el("input","search");input.type="search";input.placeholder="Szukaj po ścieżce…";input.setAttribute("aria-label","Szukaj pliku");input.value=query;
    const list=el("div");host.append(input,list);input.oninput=()=>{query=input.value;fileRows(list);};fileRows(list);return;
  }
  for(const k of ["cards","entries","areas","hypotheses"]){
    if(!A[k].length)continue;
    const group=el("section","group");group.append(el("h3","",labels[k]));
    A[k].forEach((it,i)=>{const b=button("","row",()=>openItem(k,i));b.dataset.key=k+":"+i;
      b.append(el("span","glyph",{cards:"◇",entries:"⌖",areas:"▦",hypotheses:"?"}[k]),it.title);group.append(b);});host.append(group);
  }
  if(!host.children.length)host.append(el("p","muted","Opis projektu jest dostępny u góry. Pliki znajdziesz w sąsiedniej zakładce."));
  mark();
}
function openItem(k,i){
  const it=k==="overview"?A.overview:A[k][i];active=k+":"+i;
  show({title:it.title,body:it.body,kind:labels[k]+" · interpretacja LLM",refs:it.evidence});
}
function openFile(path){active="file:"+path;show({title:path,kind:"Plik · "+files.get(path).group,refs:[{path,start:0,end:0}]});}
function openFolder(path) {
  active = "folder:"+path;
  show({title:folderTitle(path),kind:"Katalog",folder:path});
}
function inspectFolder(folder, body) {
  setSelection([], "", folder.path);
  const paths = new Set(folder.files.map(f=>f.path));
  const outgoing = D.edges.filter(e=>paths.has(e.from) && !paths.has(e.to));
  const incoming = D.edges.filter(e=>!paths.has(e.from) && paths.has(e.to));
  const summary = el("p","folder-summary",fileCount(paths.size)+" · "+lineCount(folder.lines)+" bezpośrednio w katalogu");
  body.append(summary);
  body.append(button("Pokaż katalog na mapie 3D","context-action",()=>{
    setView("scene");
    if (scope!==null && scope!==folder.path) setScope(null);
    $("sceneCanvas").focus();
  }));
  const columns = el("div","folder-info");
  const list = el("section","folder-files");
  list.append(el("h3","","Pliki według liczby linii"));
  for (const file of [...folder.files].sort((a,b)=>b.n-a.n || a.path.localeCompare(b.path))) {
    const b = button("", "folder-file", ()=>openFile(file.path));
    const dot = el("i","dot");
    dot.style.background=PALETTE[file.group][1];
    b.title=file.path+" · "+file.group;
    b.append(dot, el("span","filename",file.path.split("/").pop()), el("small","",lineCount(file.n)));
    list.append(b);
  }
  columns.append(list);
  const context = el("section","folder-context");
  // Link the nearest displayed ancestor, including paths with empty intermediate directories.
  function parentOnMap(path) {
    while (path !== ".") {
      path = directoryOf(path);
      if (folders.has(path)) return path;
    }
    return null;
  }
  const parent = parentOnMap(folder.path);
  const children = [...folders.keys()].filter(p=>p!==folder.path && parentOnMap(p)===folder.path);
  if (parent !== null || children.length) {
    context.append(el("h3","","W strukturze mapy"));
    if (parent !== null) context.append(button("Wyżej · "+folderTitle(parent),"context-link",()=>openFolder(parent)));
    for (const child of children) context.append(button(folderTitle(child),"context-link",()=>openFolder(child)));
  }
  const related = ["areas","entries","cards"].flatMap(k=>A[k].map((it,i)=>({k,it,i})))
    .filter(({it})=>it.evidence.some(e=>paths.has(e.path)));
  if (related.length) {
    context.append(el("h3","","W przewodniku"));
    for (const {k,it,i} of related) {
      context.append(button(it.title,"context-link",()=>openItem(k,i)));
    }
  }
  context.append(el("h3","","Odwołania między katalogami"));
  for (const [label, relations] of [["Wychodzące",outgoing],["Przychodzące",incoming]]) {
    if (!relations.length) {context.append(el("p","muted",label+" · 0"));continue;}
    const group=el("details","links");
    group.append(el("summary","",label+" · "+relations.length));
    for (const e of relations) group.append(button(edgeLabel(e)+" · L"+e.line,"sourcebtn",()=>openEdge(e)));
    context.append(group);
  }
  columns.append(context);
  body.append(columns);
}
function openBundle(bundle, folder) {
  active="";
  show({title:folderTitle(bundle.from)+" → "+folderTitle(bundle.to),kind:"Odwołania między katalogami",bundle,folder});
}
function openEdge(e){
  active="";
  show({title:edgeLabel(e),kind:relationHint(e),body:e.detail,
    refs:e.evidence || [{path:e.from,start:e.line,end:e.line}],related:[e.to],edge:e});
}
function show(t){
  ticket=t;refIndex=0;$("detail").hidden=false;$("detailKind").textContent=t.kind;$("detailTitle").textContent=t.title;
  inspect();mark();$("detail").scrollTop=0;
  if(matchMedia("(max-width:760px)").matches)$("detail").scrollIntoView({block:"nearest"});
}
function appendRelationList(body, title, related) {
  if (!related.length) return;
  const list = el("details","links");
  list.append(el("summary","",title+" ("+related.length+")"));
  for (const e of related) {
    list.append(button(edgeLabel(e)+" · L"+e.line,"sourcebtn",()=>openEdge(e)));
  }
  body.append(list);
}
function inspect(){
  const body=$("detailBody");body.replaceChildren();
  if(ticket.bundle) {
    setSelection([], "", ticket.folder);
    body.append(el("p","folder-summary",quantity(ticket.bundle.edges.length,"odwołanie","odwołania","odwołań")));
    for (const e of ticket.bundle.edges) {
      body.append(button(edgeLabel(e)+" · L"+e.line,"context-link",()=>openEdge(e)));
    }
    return;
  }
  if(ticket.folder !== undefined) {inspectFolder(folders.get(ticket.folder),body);return;}
  if(ticket.body)body.append(el("p","",ticket.body));
  const ref=ticket.refs[refIndex], f=files.get(ref.path);
  setSelection([...ticket.refs.map(r=>r.path),...(ticket.related||[])],ref.path,null,ticket.edge);
  const refs=el("div","refs");ticket.refs.forEach((r,i)=>{
    const label = (r.label ? r.label+" · " : "")+r.path+(r.start?" · L"+r.start+(r.end>r.start?"–"+r.end:""):"");
    const b=button(label,"sourcebtn",()=>{refIndex=i;inspect();});
    b.setAttribute("aria-pressed",String(i===refIndex));refs.append(b);
  });body.append(refs);
  body.append(button("Katalog · "+folderTitle(directoryOf(ref.path)),"folder-back",()=>openFolder(directoryOf(ref.path))));
  const related=D.edges.filter(e=>e.from===ref.path||e.to===ref.path);
  appendRelationList(body,"Powiązania",related.filter(e=>e.kind!=="call"));
  appendRelationList(body,"Wywołania funkcji",related.filter(e=>e.kind==="call"));
  const pending = (D.unresolved || []).filter(item=>item.from===ref.path);
  if (pending.length && !ticket.pending) {
    const details=el("details","links");
    details.append(el("summary","","Nierozstrzygnięte ("+pending.length+")"));
    for (const item of pending) {
      details.append(button("L"+item.line+" · "+item.reason,"sourcebtn",()=>{
        show({title:item.from,kind:"Nierozstrzygnięte odwołanie",body:item.reason,pending:true,
              refs:[{path:item.from,start:item.line,end:item.line}]});
      }));
    }
    body.append(details);
  }
  if(!f.n){body.append(el("p","muted","Pusty plik."));return;}
  const rows=f.text.replace(/\n$/,"").split("\n");
  const bar=el("div","codebar"),range=el("span"),jump=el("input"),lbl=el("label","","Linia ");
  jump.type="number";jump.min="1";jump.max=String(f.n);jump.setAttribute("aria-label","Przejdź do linii");lbl.append(jump);
  const code=el("div","code"),pre=el("pre");code.append(pre);
  function page(n){
    const target=Math.min(f.n,Math.max(1,Math.trunc(n)||1));
    const pageStart=Math.floor((target-1)/80)*80+1,stop=Math.min(f.n,pageStart+79);
    range.textContent="Linie "+pageStart+"–"+stop+" z "+f.n;jump.value=String(target);
    prev.disabled=pageStart===1;next.disabled=stop===f.n;pre.replaceChildren();
    for(let i=pageStart;i<=stop;i++){
      const row=el("span","line"+(i>=ref.start&&i<=ref.end?" hit":""));
      const number=el("span","ln",String(i));
      number.setAttribute("aria-hidden","true");
      row.append(number,syntaxLine(rows[i-1] || " ",f.syntax?.[i]));
      pre.append(row);
    }
    code.scrollTop=Math.max(0,(target-pageStart-2)*(pre.firstChild?.getBoundingClientRect().height||20));
  }
  const prev=button("Wstecz","small",()=>page((Math.ceil(Number(jump.value)/80)-2)*80+1));
  const next=button("Dalej","small",()=>page(Math.ceil(Number(jump.value)/80)*80+1));
  jump.onchange=()=>page(Number(jump.value));jump.onkeydown=e=>{if(e.key==="Enter")page(Number(jump.value));};
  if (f.language) bar.append(el("span","code-language",f.language));
  bar.append(range,prev,next,lbl);body.append(bar,code);page(ref.start||1);
}
function syntaxLine(text,spans) {
  const content = el("span","line-content");
  let end = 0;
  for (const [column,length,style] of spans || []) {
    if (column>end) content.append(document.createTextNode(text.slice(end,column)));
    end=column+length;
    content.append(el("span","syntax-"+style,text.slice(column,end)));
  }
  content.append(document.createTextNode(text.slice(end)));
  return content;
}
function closeInspector(){$("detail").hidden=true;active="";ticket=null;setSelection();mark();}
$("close").onclick=closeInspector;
document.addEventListener("keydown",e=>{
  if (e.key!=="Escape") return;
  if (document.documentElement.classList.contains("visual-only")) {
    if (!document.fullscreenElement) setScreen(false);
    return;
  }
  if (!legend.hidden) {
    legend.hidden=true;
    $("legendButton").setAttribute("aria-expanded","false");
  } else closeInspector();
});
browse();
