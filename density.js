// The embedded arrays use C order (Z fastest). All distances are in Å.
const densityNames = {electron:"电子密度",spin:"自旋密度 α − β",delta:"吸附差分 Δρ"};
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const dot = (a,b) => a.reduce((s,x,i) => s+x*b[i],0);
const unit = v => times(v,1/Math.hypot(...v));
let densitySurfaces = [];
let surfaceKey = "";

function volume() {
  const grid = analysis.density[frame.name];
  const field = grid.fields[$("field").value];
  if (!field.array) {
    const text = atob(field.data);
    const bytes = new Uint8Array(text.length);
    for (let i=0;i<text.length;i++) bytes[i]=text.charCodeAt(i);
    field.array = new Float32Array(bytes.buffer);
    delete field.data;
  }
  return {...grid,values:field.array,integral:field.integral};
}

// Surface nets: one vertex per crossing cell, one quad per crossing grid edge.
function isosurface(grid,threshold,color,startZ) {
  const {shape,values,steps,origin} = grid;
  const [nx,ny,nz] = shape;
  const strides = [ny*nz,nz,1];
  const cells = new Int32Array(values.length).fill(-1);
  const mesh = {type:"mesh3d",x:[],y:[],z:[],i:[],j:[],k:[],color,
    hoverinfo:"skip",lighting:{ambient:0.68,diffuse:0.72,roughness:0.6,specular:0.16}};
  const offsets = Array.from({length:8},(_,m) =>
    (m&1)*strides[0]+((m>>1)&1)*nz+(m>>2));
  const point = new Float64Array(3);
  for (let x=0;x<nx-1;x++) for (let y=0;y<ny-1;y++) for (let z=startZ;z<nz-1;z++) {
    const id = (x*ny+y)*nz+z;
    let mask = 0;
    for (let c=0;c<8;c++) if (values[id+offsets[c]]>=threshold) mask |= 1<<c;
    if (mask===0 || mask===255) continue;
    let count = 0;
    point.fill(0);
    for (let c=0;c<8;c++) for (let axis=0;axis<3;axis++) {
      const neighbor = c | (1<<axis);
      if (neighbor===c || !(((mask>>c)^(mask>>neighbor))&1)) continue;
      const a = values[id+offsets[c]], b = values[id+offsets[neighbor]];
      for (let d=0;d<3;d++) point[d] += (c>>d)&1;
      point[axis] += (threshold-a)/(b-a);
      count++;
    }
    const vertex = mesh.x.length;
    cells[id] = vertex;
    mesh.x.push(origin[0]+(x+point[0]/count)*steps[0]);
    mesh.y.push(origin[1]+(y+point[1]/count)*steps[1]);
    mesh.z.push(origin[2]+(z+point[2]/count)*steps[2]);
    for (let axis=0;axis<3;axis++) {
      if (!((mask^(mask>>(1<<axis)))&1)) continue;
      const a=(axis+1)%3, b=(axis+2)%3;
      const local=[x,y,z-startZ];
      if (!local[a] || !local[b]) continue;
      const prev=cells[id-strides[a]], next=cells[id-strides[b]];
      const corner=cells[id-strides[a]-strides[b]];
      const outward = Boolean(mask&1) === (threshold>0);
      mesh.i.push(vertex,vertex);
      mesh.j.push(outward ? prev:next,corner);
      mesh.k.push(corner,outward ? next:prev);
    }
  }
  return mesh;
}

function interpolate(grid,xyz) {
  const [nx,ny,nz] = grid.shape;
  const p = xyz.map((x,i) => (x-grid.origin[i])/grid.steps[i]);
  if (p.some((x,i) => x < -1e-7 || x > grid.shape[i]-1+1e-7)) return null;
  const [i,j,k] = p.map((x,d) => Math.max(0,Math.min(Math.floor(x),grid.shape[d]-2)));
  const [u,v,w] = diff(p,[i,j,k]);
  const start = (i*ny+j)*nz+k;
  const a = grid.values;
  const row = id => (1-w)*a[id]+w*a[id+1];
  const plane = id => (1-v)*row(id)+v*row(id+nz);
  return (1-u)*plane(start)+u*plane(start+ny*nz);
}

function planeGeometry(grid,zMin) {
  const axes = {XY:[0,0,1],XZ:[0,-1,0],YZ:[1,0,0]};
  const normal = axes[$("plane").value] ?? ["nx","ny","nz"].map(id => $(id).valueAsNumber);
  const shift = $("offset").valueAsNumber;
  if (!(Math.hypot(...normal)>1e-10) || !Number.isFinite(shift)) return null;
  const n = unit(normal);
  const u = unit(cross(Math.abs(n[2])>0.95 ? [0,1,0]:[0,0,1],n));
  const v = cross(n,u);
  const center = add(frame.positions[selected],times(n,shift));
  const zMax = $("crop").checked ? Math.min(grid.shape[2]-1,
    Math.ceil((Math.max(...visible().map(i => frame.positions[i][2]))+1.6-grid.origin[2])/grid.steps[2]))
    : grid.shape[2]-1;
  const corners = Array.from({length:8},(_,i) => grid.origin.map((a,d) => {
    const end = d===2 ? zMax:grid.shape[d]-1;
    return a+(((i>>d)&1) ? end : d===2 ? zMin:0)*grid.steps[d];
  }));
  const project = point => [dot(diff(point,center),u),dot(diff(point,center),v)];
  const bounds = corners.map(project);
  const [x0,x1] = extent(bounds,0), [y0,y1] = extent(bounds,1);
  const point = (x,y) => add(center,add(times(u,x),times(v,y)));
  const boundary = [point(x0,y0),point(x1,y0),point(x1,y1),point(x0,y1)];
  return {x0,x1,y0,y1,point,boundary,normal:n,center,project,zMax};
}

function densityChart() {
  const grid = volume();
  const kind = $("field").value;
  const signed = kind!=="electron";
  const level = $("level").valueAsNumber;
  const lowZ = Math.min(...visible().map(i => frame.positions[i][2]));
  const zMin = $("depth").value==="1" && !$("crop").checked ? 0 :
    Math.max(0,Math.floor((lowZ-1.6-grid.origin[2])/grid.steps[2]));
  $("anchor").value = selected;
  $("normal").hidden = $("plane").value!=="custom";
  $("chartTitle").textContent = `${frame.name} · ${densityNames[kind]}`;
  const geom = planeGeometry(grid,zMin);
  if (!geom || !(level>0)) {
    densitySurfaces = [];
    surfaceKey = "";
    chart([],{},[],"请填写正等值、非零切面法向量和有效的偏移。");
    return;
  }
  const key = [frame.name,kind,level,zMin,$("surface").checked].join("/");
  if (key!==surfaceKey) {
    densitySurfaces = [];
    if ($("surface").checked) {
      densitySurfaces.push(isosurface(grid,level,signed ? "#dc4638":"#128d99",zMin));
      if (signed) densitySurfaces.push(isosurface(grid,-level,"#305ee7",zMin));
      densitySurfaces = densitySurfaces.filter(mesh => mesh.i.length);
    }
    surfaceKey = key;
  }
  densitySurfaces = densitySurfaces.filter(t => t.type==="mesh3d");
  for (const mesh of densitySurfaces) mesh.opacity = +$("opacity").value;
  const empty = $("surface").checked && !densitySurfaces.length;
  if ($("outline").checked) {
    const edges = geom.boundary.map((p,i) => [p,geom.boundary[(i+1)%4]]);
    densitySurfaces.push(lines(edges,"#7653cd",5));
  }
  const {x0,x1,y0,y1,point} = geom;
  const pitch = Math.max(x1-x0,y1-y0)/180;
  function axis(start,end) {
    const count = Math.max(2,Math.ceil((end-start)/pitch));
    return Array.from({length:count+1},(_,i) => start+(end-start)*i/count);
  }
  const x = axis(x0,x1), y = axis(y0,y1);
  const rows = [["构型","锚点","u (Å)","v (Å)","X (Å)","Y (Å)","Z (Å)",densityNames[kind]+" (e/Å³)"]];
  const raw = y.map(v => x.map(u => {
    const xyz = point(u,v);
    const zIndex = (xyz[2]-grid.origin[2])/grid.steps[2];
    const value = zIndex < zMin-1e-7 || zIndex > geom.zMax+1e-7 ? null : interpolate(grid,xyz);
    if (value!==null) rows.push([frame.name,labels[selected],u,v,...xyz,value]);
    return value;
  }));
  const full = `全网格积分 ${grid.integral.toFixed(5)} e · 显示采样步长 ${grid.stride} · 三线性插值`;
  if (rows.length===1) {
    chart([],{},[],`切面与当前体数据无交集，请调整偏移。${full}`);
    return;
  }
  const ticks = signed ? (kind==="delta" ? [-1,-0.1,-0.01,0,0.01,0.1,1]:[-8,-1,-0.1,0,0.1,1,8]) : [0,0.01,0.1,1,10,30];
  const compress = value => Math.asinh(value/(kind==="delta" ? 0.003:0.01));
  const z = raw.map(row => row.map(v => v===null ? null:compress(v)));
  const note = kind==="delta" ? "Δρ = 全体系 − 冻结表面 − 冻结分子组。红色积累，蓝色耗减。" :
    signed ? "红色为正自旋密度，蓝色为负。" : "绿色等值面表示电子密度。";
  const axes = {XY:["X","Y"],XZ:["X","Z"],YZ:["Y","Z"],custom:["u","v"]}[$("plane").value];
  const nearby = visible().filter(i => Math.abs(dot(diff(frame.positions[i],geom.center),geom.normal))<0.22);
  const projections = nearby.map(i => geom.project(frame.positions[i]));
  chart([{
    type:"heatmap",x,y,z,customdata:raw,hoverongaps:false,
    zmin:compress(ticks[0]),zmax:compress(ticks.at(-1)),
    colorscale:signed ? [[0,"#1637a4"],[0.5,"#f9fafc"],[1,"#c3241b"]]:"Viridis",
    colorbar:{tickvals:ticks.map(compress),ticktext:ticks.map(String),title:{text:"e/Å³"},thickness:12},
    hovertemplate:"u %{x:.2f} Å · v %{y:.2f} Å<br>%{customdata:.6f} e/Å³<extra></extra>"
  },{
    type:"scatter",mode:"markers+text",showlegend:false,
    x:projections.map(p => p[0]),y:projections.map(p => p[1]),
    marker:{size:6,color:"#ffffff",line:{color:"#273e55",width:1}},
    text:nearby.map(i => i===selected ? labels[i]:""),textposition:"top center",
    textfont:{size:12,color:signed ? "#17304b":"#ffffff"},
    hovertext:nearby.map(i => labels[i]),hovertemplate:"%{hovertext}<extra></extra>"
  }],{
    showlegend:false,
    xaxis:{title:{text:`相对 ${labels[selected]} · ${axes[0]} (Å)`},constrain:"domain"},
    yaxis:{title:{text:axes[1]+" (Å)"},scaleanchor:"x",constrain:"domain"}
  },rows,`${empty ? "当前等值超出可见范围。":""}${note}\n${full} · asinh 色标\n白点为距切面 0.22 Å 内的原子投影。`);
}

function chooseDensity() {
  selected = analysis.anchor;
  $("depth").value = visibleDepth();
  $("offset").value = "0";
  const fields = analysis.density[frame.name].fields;
  const previous = $("field").value;
  replaceOptions("field",Object.keys(fields).map(k => [k,densityNames[k]]),previous);
  if (previous!==$("field").value) defaultLevel();
}
function visibleDepth() {
  const heights = frame.positions.slice(0,symbols.length).map(p => p[2]);
  const mid = (Math.max(...heights)+Math.min(...heights))/2;
  return symbols.length>40 && heights[selected]>=mid ? "0.5":"1";
}
function defaultLevel() {
  $("level").value = analysis.levels[$("field").value] ?? 0.1;
}
function setupDensity() {
  symbols.forEach((_,i) => $("anchor").add(new Option(labels[i],i)));
  $("anchor").onchange = () => selectSite(+$("anchor").value);
  $("field").onchange = () => {defaultLevel();draw()};
  for (const id of ["level","surface","opacity","offset","plane","outline","crop","nx","ny","nz"]) {
    $(id).onchange = () => draw();
  }
}
