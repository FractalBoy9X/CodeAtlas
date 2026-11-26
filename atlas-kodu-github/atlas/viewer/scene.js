"use strict";
const PALETTE = {
  Python: ["#9bd5c3", "#60a995", "#387d70"], Web: ["#accdef", "#739ed1", "#4b729e"],
  Dane: ["#f3d698", "#d5ad6b", "#aa884f"], Konfiguracja: ["#d4c3e9", "#b09bc6", "#8b769f"],
  Dokumentacja: ["#cee0cf", "#9ebda6", "#789a83"], Inne: ["#bed7dc", "#8ab1bc", "#618d99"]
};
const countFormat = new Intl.NumberFormat("pl-PL");
const plural = new Intl.PluralRules("pl");
function quantity(n, one, few, many) {
  const form = plural.select(n);
  return countFormat.format(n) + " " + (form === "one" ? one : form === "few" ? few : many);
}
const fileCount = n => quantity(n, "plik", "pliki", "plików");
const lineCount = n => quantity(n, "linia", "linie", "linii");
const directoryOf = path => path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : ".";
const folderTitle = dir => dir === "." ? "Katalog główny" : dir + "/";
function folderIndex(files) {
  const folders = new Map();
  for (const f of files) {
    const path = directoryOf(f.path);
    if (!folders.has(path)) folders.set(path, {path, files: [], lines: 0, types: new Map()});
    const folder = folders.get(path);
    folder.files.push(f);
    folder.lines += f.n;
    folder.types.set(f.group, (folder.types.get(f.group) || 0) + 1);
  }
  return folders;
}
function svgNode(tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  return node;
}
function pathLabel(dir) {
  const label = el("span", "folder-path");
  if (dir === ".") {
    label.textContent = "Katalog główny";
  } else {
    const parts = dir.split("/");
    parts.forEach((part, i)=>{
      label.append(el("span", i+1<parts.length ? "path-parent" : "path-leaf", part+"/"));
      if (i+1<parts.length) label.append(document.createElement("wbr"));
    });
  }
  return label;
}
function drawIsland(folder, onFile, blocks) {
  const svg = svgNode("svg", {class: "island", "aria-label": "Pliki · " + folderTitle(folder.path), role: "group"});
  const columns = Math.ceil(Math.sqrt(folder.files.length));
  const rows = Math.ceil(folder.files.length / columns);
  const point = (x, z, h = 0) => [(x-z)*14, (x+z)*6.6-h];
  const face = (owner, points, fill, cls) => {
    const poly = svgNode("polygon", {points: points.map(p=>p.join(",")).join(" "), fill, class: cls});
    owner.append(poly);
    return poly;
  };
  const pad = .25;
  const floor = [point(-pad,-pad),point(columns+pad,-pad),point(columns+pad,rows+pad),point(-pad,rows+pad)];
  face(svg, floor.map(([x,y])=>[x,y+3]), "#b4c9c0", "platform");
  face(svg, floor, "#e1ebe5", "platform");
  // The fixed projection uses x + z for depth. Draw distant buildings first.
  const positions = folder.files.map((file, i)=>({file, x:i%columns, z:Math.floor(i/columns)}));
  positions.sort((a,b)=>(a.x+a.z)-(b.x+b.z));
  let top = floor[0][1];
  for (const {file, x, z} of positions) {
    const h = 3 + Math.log2(1 + file.n)*3.1;
    const base = [[.12,.12],[.88,.12],[.88,.88],[.12,.88]].map(([dx,dz])=>point(x+dx,z+dz));
    const roof = base.map(([px,py])=>[px,py-h]);
    top = Math.min(top, roof[0][1]);
    const block = svgNode("g", {class:"building", role:"button", tabindex:"-1", "aria-label": file.path});
    const title = svgNode("title");
    title.textContent = file.path + " · " + lineCount(file.n);
    block.append(title);
    const colors = PALETTE[file.group];
    face(block, [base[1],base[2],roof[2],roof[1]], colors[2], "wall-right");
    face(block, [base[2],base[3],roof[3],roof[2]], colors[1], "wall-left");
    face(block, roof, colors[0], "roof");
    block.addEventListener("click", ()=>onFile(file.path));
    block.addEventListener("keydown", ev=>{
      if (ev.key === "Enter" || ev.key === " ") {ev.preventDefault(); onFile(file.path);}
    });
    blocks.set(file.path, block);
    svg.append(block);
  }
  // Keep small folders at a comparable scale; big ones expand to fit all their files.
  const left = floor[3][0], right = floor[1][0], bottom = floor[2][1]+3;
  const width = Math.max(147,right-left+18), height = Math.max(95,bottom-top+16);
  svg.setAttribute("viewBox", [(left+right-width)/2,(top+bottom-height)/2,width,height].join(" "));
  return svg;
}
function folderGrid(host, folders, onFile, onFolder) {
  const blocks = new Map(), tiles = new Map();
  const ordered = [...folders.values()].sort((a,b)=>b.files.length-a.files.length || a.path.localeCompare(b.path,"pl"));
  for (const folder of ordered) {
    const tile = el("article", "island-card");
    const heading = button("", "folder-heading", ()=>onFolder(folder.path));
    heading.append(pathLabel(folder.path));
    const counts = el("span", "folder-counts", fileCount(folder.files.length)+" · "+lineCount(folder.lines));
    const graphic = el("div","island-graphic");
    graphic.append(drawIsland(folder,onFile,blocks));
    const key = el("div", "island-key");
    for (const [type,count] of [...folder.types].sort((a,b)=>b[1]-a[1])) {
      const token = el("span","family"), dot = el("i","dot");
      dot.style.background = PALETTE[type][1];
      token.append(dot, type+" "+count);
      key.append(token);
    }
    tile.append(heading, counts, graphic, key);
    tile.addEventListener("click", ev=>{
      if (!ev.target.closest("button,.building")) onFolder(folder.path);
    });
    tiles.set(folder.path, tile);
    host.append(tile);
  }
  return function select(paths, file, dir) {
    const marked = new Set(paths);
    const markedFolders = new Set(paths.map(directoryOf));
    for (const [path, tile] of tiles) {
      tile.classList.toggle("in-selection",markedFolders.has(path) || path===dir);
    }
    for (const [path, block] of blocks) {
      block.classList.toggle("current",path===file);
      block.classList.toggle("referenced",marked.has(path));
    }
    const tile = tiles.get(file ? directoryOf(file) : dir);
    const viewport = host.parentElement;
    if (tile && !viewport.hidden) {
      const box = tile.getBoundingClientRect(), view = viewport.getBoundingClientRect();
      if (box.top < view.top || box.bottom > view.bottom) viewport.scrollTop += box.top-view.top-8;
    }
  };
}

function atlasScene(canvas, folders, edges, onFile, onEdge, onFolder, onBundle) {
  const ctx = canvas.getContext("2d");
  const stage = canvas.parentElement;
  const labels = $("mapLabels");
  const tooltip = $("mapTip");
  const buildings = new Map();
  const platforms = [];
  const layouts = [...folders.values()].map(folder => {
    const columns = Math.ceil(Math.sqrt(folder.files.length));
    return {folder, columns, width:columns*1.55+.9, depth:Math.ceil(folder.files.length/columns)*1.55+.9};
  }).sort((a,b)=>b.folder.files.length-a.folder.files.length || a.folder.path.localeCompare(b.folder.path,"pl"));
  const rowWidth = Math.sqrt(layouts.reduce((sum,p)=>sum+(p.width+1.45)*(p.depth+1.45),0))*1.18;
  let x = 0, z = 0, rowDepth = 0;
  for (const layout of layouts) {
    if (x && x+layout.width > rowWidth) {
      x = 0;
      z += rowDepth+1.45;
      rowDepth = 0;
    }
    const {folder, columns, width, depth} = layout;
    const label = button("", "scene-label", ()=>onFolder(folder.path));
    label.append(pathLabel(folder.path));
    label.title = folderTitle(folder.path)+" · "+fileCount(folder.files.length)+" · "+lineCount(folder.lines);
    labels.append(label);
    const platform = {path:folder.path, label, x:x+width/2, z:z+depth/2, width, depth};
    platforms.push(platform);
    folder.files.forEach((file,i)=>{
      buildings.set(file.path,{
        file, platform, x:x+1.2+(i%columns)*1.55, z:z+1.2+Math.floor(i/columns)*1.55,
        height:.26+Math.log2(1+file.n)*.32
      });
    });
    x += width+1.45;
    rowDepth = Math.max(rowDepth,depth);
  }

  const platformByPath = new Map(platforms.map(p=>[p.path,p]));
  const sortedBuildings = [...buildings.values()].sort((a,b)=>(a.x+a.z)-(b.x+b.z));
  let scope = null, selectedFolder = null, selectedFile = "", marked = new Set(), selectedEdge = null;
  let links = true, calls = false, zoom = 1, panX = 0, panY = 0, frame = 0, drag = null;
  let targets = [];
  const raw = (px,height,pz)=>[.866*(px-pz),.44*(px+pz)-.83*height];
  const corners = (x,z,width,depth,height)=>[
    raw(x-width/2,height,z-depth/2), raw(x+width/2,height,z-depth/2),
    raw(x+width/2,height,z+depth/2), raw(x-width/2,height,z+depth/2)
  ];
  function schedule() {
    if (!frame) frame = requestAnimationFrame(draw);
  }
  function reset() {
    zoom = 1;
    panX = panY = 0;
    schedule();
  }
  function scale(factor) {
    zoom = Math.min(7,Math.max(.65,zoom*factor));
    schedule();
  }
  function draw() {
    frame = 0;
    const {width,height} = canvas.getBoundingClientRect();
    if (!ctx || !width || !height) return;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(width*dpr) || canvas.height !== Math.round(height*dpr)) {
      canvas.width = Math.round(width*dpr);
      canvas.height = Math.round(height*dpr);
    }
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,width,height);
    targets = [];
    const visible = platforms.filter(p=>scope===null || p.path===scope);
    const solids = sortedBuildings.filter(b=>scope===null || b.platform.path===scope);
    const bounds = visible.flatMap(p=>corners(p.x,p.z,p.width,p.depth,-.2));
    for (const b of solids) bounds.push(...corners(b.x,b.z,1.04,1.04,b.height));
    if (!bounds.length) return;
    const xs = bounds.map(p=>p[0]), ys = bounds.map(p=>p[1]);
    const left = Math.min(...xs), right = Math.max(...xs);
    const top = Math.min(...ys), bottom = Math.max(...ys);
    const fit = Math.min((width-28)/Math.max(6,right-left),(height-48)/Math.max(4.5,bottom-top),scope===null ? 42 : 65)*zoom;
    const project = ([px,py])=>[width/2+panX+(px-(left+right)/2)*fit,height/2+panY+(py-(top+bottom)/2)*fit];
    function polygon(points, fill, stroke, lineWidth=1) {
      ctx.beginPath();
      points.forEach(([px,py],i)=>i ? ctx.lineTo(px,py) : ctx.moveTo(px,py));
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      if (stroke) {
        ctx.strokeStyle = stroke;
        ctx.lineWidth = lineWidth;
        ctx.stroke();
      }
    }
    for (const p of visible) {
      const base = corners(p.x,p.z,p.width,p.depth,-.18).map(project);
      const surface = corners(p.x,p.z,p.width,p.depth,0).map(project);
      const highlighted = p.path===selectedFolder;
      const stroke = highlighted ? "#28725e" : "#9db3a7";
      polygon([base[1],base[2],surface[2],surface[1]],"#afc4ba",stroke);
      polygon([base[2],base[3],surface[3],surface[2]],"#c2d4ca",stroke);
      polygon(surface,highlighted?"#d6e9de":"#e4ede7",stroke,highlighted?1.7:1);
      targets.push({points:surface, folder:p.path});
    }
    for (const b of solids) {
      const path = b.file.path;
      const bottomFace = corners(b.x,b.z,1.04,1.04,0).map(project);
      const roof = corners(b.x,b.z,1.04,1.04,b.height).map(project);
      const colors = path===selectedFile ? ["#ffd58a","#ecaa4f","#b97c34"] : PALETTE[b.file.group];
      const stroke = marked.has(path) ? "#173f36" : "#476b60";
      const faces = [[bottomFace[1],bottomFace[2],roof[2],roof[1]],[bottomFace[2],bottomFace[3],roof[3],roof[2]],roof];
      faces.forEach((points,i)=>{
        polygon(points,colors[2-i],stroke,marked.has(path)?1.55:.8);
        targets.push({points, file:path});
      });
    }
    if (links) {
      const counts = [];
      const bundleByFolder = !selectedFile && scope===null;
      const activeEdges = relations();
      const segments = [];
      if (bundleByFolder) {
        const groups = new Map();
        for (const edge of activeEdges) {
          const from = directoryOf(edge.from), to = directoryOf(edge.to);
          const key = JSON.stringify([from,to]);
          if (!groups.has(key)) groups.set(key,{from,to,edges:[]});
          groups.get(key).edges.push(edge);
        }
        const anchor = path=>{
          const p = platformByPath.get(path);
          return project(raw(p.x+p.width*.32,.12,p.z+p.depth*.32));
        };
        for (const bundle of groups.values()) {
          segments.push({bundle,a:anchor(bundle.from),b:anchor(bundle.to)});
        }
      } else {
        for (const edge of activeEdges) {
          const a = buildings.get(edge.from), b = buildings.get(edge.to);
          segments.push({edge,a:project(raw(a.x,a.height,a.z)),b:project(raw(b.x,b.height,b.z))});
        }
      }
      for (const {edge,bundle,a,b} of segments) {
        const lift = Math.min(86,14+Math.hypot(a[0]-b[0],a[1]-b[1])*.22);
        const c = [(a[0]+b[0])/2,Math.min(a[1],b[1])-lift];
        const from = bundle ? bundle.from : directoryOf(edge.from);
        const outgoing = selectedFile ? edge.from===selectedFile : from===selectedFolder;
        const color = outgoing ? "#9a4e13" : "#176a80";
        ctx.beginPath();
        ctx.moveTo(...a);
        ctx.quadraticCurveTo(...c,...b);
        ctx.lineWidth = 4;
        ctx.strokeStyle = "#f8fcf8";
        ctx.stroke();
        ctx.lineWidth = edge===selectedEdge ? 3 : 1.75;
        ctx.strokeStyle = color;
        ctx.stroke();
        const angle = Math.atan2(b[1]-c[1],b[0]-c[0]);
        const flank = offset=>[b[0]-8*Math.cos(angle+offset),b[1]-8*Math.sin(angle+offset)];
        polygon([b,flank(.52),flank(-.52)],color);
        const points = [a];
        for(let i=1;i<=16;i++){
          const t=i/16, k=1-t;
          points.push(a.map((value,j)=>k*k*value+2*k*t*c[j]+t*t*b[j]));
        }
        targets.push({edge,bundle,points});
        if (bundle && bundle.edges.length>1) counts.push({point:points[8],num:bundle.edges.length,color});
      }
      ctx.font = "600 11px system-ui";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const {point:[x,y],num,color} of counts) {
        const w = ctx.measureText(num).width+11;
        ctx.fillStyle = "#fff";
        ctx.fillRect(x-w/2,y-8,w,16);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(x-w/2,y-8,w,16);
        ctx.fillStyle = color;
        ctx.fillText(num,x,y);
      }
    }
    const positions = [];
    const shown = [...visible].sort((a,b)=>Number(b.path===selectedFolder)-Number(a.path===selectedFolder));
    const shownSet = new Set(shown);
    for (const p of platforms) if (!shownSet.has(p)) p.label.hidden = true;
    for (const p of shown) {
      const [px,py] = project(raw(p.x,.04,p.z+p.depth/2));
      // Measure the intrinsic label within the scene, then choose a free position.
      p.label.hidden = false;
      p.label.classList.toggle("active-folder",p.path===selectedFolder);
      const w = p.label.offsetWidth, h = p.label.offsetHeight;
      const left = Math.max(4,Math.min(width-w-4,px-w/2));
      const options = [py+7,py+7+h+4,py-h-6];
      const y = options.find(y=>y>=4 && y+h<=height-4 &&
        !positions.some(r=>left<r.x+r.w+4 && r.x<left+w+4 && y<r.y+r.h+3 && r.y<y+h+3));
      if (px<0 || px>width || py<0 || py>height || y===undefined) {
        p.label.hidden = true;
        continue;
      }
      p.label.style.transform = "translate("+left+"px,"+y+"px)";
      positions.push({x:left,y,w,h});
    }
  }
  function relations() {
    return edges.filter(e=>{
      if (!calls && e.kind==="call") return false;
      if (e.from===e.to || !buildings.has(e.from) || !buildings.has(e.to)) return false;
      const from = directoryOf(e.from), to = directoryOf(e.to);
      if (scope!==null && (from!==scope || to!==scope)) return false;
      if (selectedFile) return e.from===selectedFile || e.to===selectedFile;
      if (selectedFolder===null) return false;
      return scope===null ? from!==to && (from===selectedFolder || to===selectedFolder) : true;
    });
  }
  function hit(x,y) {
    for (let k=targets.length-1;k>=0;k--) {
      const target = targets[k], points = target.points;
      if (target.edge || target.bundle) {
        for(let i=1;i<points.length;i++){
          const [ax,ay]=points[i-1], [bx,by]=points[i];
          const dx=bx-ax, dy=by-ay, length=dx*dx+dy*dy;
          const t=length ? Math.max(0,Math.min(1,((x-ax)*dx+(y-ay)*dy)/length)) : 0;
          if(Math.hypot(x-ax-t*dx,y-ay-t*dy)<3) return target;
        }
        continue;
      }
      let inside = false;
      for (let i=0,j=points.length-1;i<points.length;j=i++) {
        const [ax,ay]=points[i], [bx,by]=points[j];
        if ((ay>y)!==(by>y) && x<(bx-ax)*(y-ay)/(by-ay)+ax) inside=!inside;
      }
      if (inside) return target;
    }
  }
  function point(ev) {
    const box = canvas.getBoundingClientRect();
    return [ev.clientX-box.left,ev.clientY-box.top];
  }
  canvas.onpointerdown = ev=>{
    if (ev.button!==0) return;
    const [x,y] = point(ev);
    drag = {x,y,ox:x,oy:y,id:ev.pointerId,moved:false};
    canvas.setPointerCapture(ev.pointerId);
    tooltip.hidden = true;
  };
  canvas.onpointermove = ev=>{
    const [x,y] = point(ev);
    if (drag) {
      if (drag.id!==ev.pointerId) return;
      if (Math.hypot(x-drag.ox,y-drag.oy)>4) drag.moved=true;
      if (drag.moved) {
        panX+=x-drag.x;
        panY+=y-drag.y;
        drag.x=x;
        drag.y=y;
        schedule();
      }
      return;
    }
    const item = hit(x,y);
    canvas.style.cursor = item ? "pointer" : "grab";
    tooltip.hidden = !item;
    if (!item) return;
    if (item.bundle) {
      tooltip.textContent = folderTitle(item.bundle.from)+" → "+folderTitle(item.bundle.to)+" · "+
        quantity(item.bundle.edges.length,"odwołanie","odwołania","odwołań");
    } else if (item.edge) {
      tooltip.textContent = edgeLabel(item.edge)+" · L"+item.edge.line;
    } else {
      tooltip.textContent = item.file || folderTitle(item.folder);
    }
    tooltip.style.left = Math.max(4,Math.min(stage.clientWidth-tooltip.offsetWidth-4,x+12))+"px";
    tooltip.style.top = Math.max(4,Math.min(stage.clientHeight-tooltip.offsetHeight-4,y+12))+"px";
  };
  canvas.onpointerup = ev=>{
    if (!drag || ev.pointerId!==drag.id) return;
    const moved = drag.moved;
    drag = null;
    if (moved) return;
    const item = hit(...point(ev));
    if (item?.bundle) onBundle(item.bundle,selectedFolder);
    else if (item?.edge) onEdge(item.edge);
    else if (item?.file) onFile(item.file);
    else if (item?.folder) onFolder(item.folder);
  };
  canvas.onpointercancel = canvas.onlostpointercapture = ()=>{drag=null;};
  canvas.onpointerleave = ()=>{tooltip.hidden=true;};
  canvas.onkeydown = ev=>{
    const delta = {ArrowLeft:[27,0],ArrowRight:[-27,0],ArrowUp:[0,27],ArrowDown:[0,-27]}[ev.key];
    if (delta) {
      panX+=delta[0];
      panY+=delta[1];
      schedule();
    } else if (ev.key==="Home") reset();
    else if (ev.key==="+" || ev.key==="=" || ev.key==="-") scale(ev.key==="-"?1/1.2:1.2);
    else return;
    ev.preventDefault();
  };
  new ResizeObserver(schedule).observe(canvas);
  return {
    select(paths,file,folder,edge){
      marked=new Set(paths);
      selectedFile=file;
      selectedFolder=folder;
      selectedEdge=edge;
      tooltip.hidden=true;
      schedule();
    },
    scope(value){scope=value;reset();},
    setLinks(value){links=value;schedule();},
    setCalls(value){calls=value;schedule();},
    canLink(){return relations().length>0;},
    scale, reset, refresh:schedule
  };
}
