// Inlined by structure.py. All panels share the structure's selected task and atom.
const analysis = model.analysis;
const graph = $("graph");
const hues = ["#5148cc", "#07857e", "#d46227", "#3579c4", "#a63c84", "#547146"];
let mode = "structure";
let chartRows = [];

function replaceOptions(id, entries, preferred) {
  const input = $(id);
  const options = entries.map(([value, name]) => new Option(name,value));
  input.replaceChildren(...options);
  if (options.some(option => option.value === String(preferred))) input.value = preferred;
}

function chart(traces, layout, rows, note) {
  chartRows = rows;
  $("caption").textContent = note;
  $("saveChart").disabled = $("csv").disabled = !traces.length;
  graph.hidden = !traces.length;
  if (!traces.length) return;
  const axis = {gridcolor:"#e9edf4", zerolinecolor:"#abb7c9", automargin:true};
  const title = $("chartTitle").textContent;
  Plotly.react(graph,traces,{
    margin:{t:10,b:42,l:55,r:18},
    font:{family:"Microsoft YaHei, Arial, sans-serif",size:12,color:"#33435e"},
    legend:{orientation:"h",y:1.02,yanchor:"bottom",font:{size:11}},
    hoverlabel:{font:{family:"Microsoft YaHei, Arial, sans-serif"}},
    ...layout,
    xaxis:{...axis,...layout.xaxis}, yaxis:{...axis,...layout.yaxis},
    uirevision:[title,layout.yaxis?.title?.text,$("dataset").value,$("projection").value,
                $("orbital").value,$("spin").value,$("origin").value].join("|")
  },{responsive:true,displayModeBar:false});
  if (!graph.dataset.linked) {
    graph.on("plotly_click",event => {
      const point = event.points[0];
      if (mode === "motion") {
        pauseMotion();
        setPhase(point.x-1);
      } else if (mode === "layers") {
        const group = analysis.layers.find(layer => layer.name === point.y);
        activeLayer = activeLayer === group ? null : group;
        $("depth").value = "1";
        draw();
      } else if (mode === "trend" || mode === "energy") {
        const link = point.customdata;
        if (!link?.state) return;
        frame = frames.find(f => f.name === link.state);
        if (link.site !== undefined) selected = link.site;
        draw();
      }
    });
    graph.dataset.linked = "true";
  }
}

function trend() {
  const metric = $("metric").value;
  const column = keys.indexOf(metric);
  $("atom").value = selected;
  const sites = [selected];
  if ($("compare").value && +$("compare").value !== base(selected)) sites.push(+$("compare").value);
  const branches = Object.entries(analysis.branches);
  const ticks = [];
  const traces = [];
  const rows = [["分支","构型","任务","位点",metrics[metric]]];
  for (const [branch,names] of branches) {
    const states = names.map(name => frames.find(f => f.name === name));
    names.forEach((name,i) => {
      if (!ticks[i]) ticks[i] = new Set();
      ticks[i].add(name);
    });
    sites.forEach((site,j) => {
      const y = states.map(f => f.values[base(site)][column]);
      const color = hues[traces.length % hues.length];
      states.forEach((f,i) => rows.push([branch,f.name,f.task,labels[site],y[i]]));
      traces.push({
        type:"scatter",mode:"lines+markers",name:`${branch} · ${labels[site]}`,
        x:states.map((_,i) => i),y,
        line:{color,width:2.5,dash:j ? "dot":"solid"},
        marker:{color,symbol:j ? "diamond":"circle",size:states.map(f => f===frame ? 13:8)},
        text:names, customdata:names.map(state => ({state,site})),
        hovertemplate:"%{text} · %{y:.6f}<extra>%{fullData.name}</extra>"
      });
    });
  }
  $("chartTitle").textContent = `${labels[selected]} · 构型变化`;
  chart(traces,{
    showlegend:true, xaxis:{tickvals:ticks.map((_,i) => i),ticktext:ticks.map(names => [...names].join(" / "))},
    yaxis:{title:{text:metrics[metric]}}
  },rows,`${frame.name} · ${labels[selected]}   ${metrics[metric]}  ${frame.values[base(selected)][column].toFixed(6)}\n点击数据点切换构型和位点。连线仅表示各分支的构型顺序。`);
}

function layerStats() {
  const metric = $("metric").value;
  const column = keys.indexOf(metric);
  const element = $("element").value;
  const average = $("aggregate").value === "mean";
  const rows = [["构型","任务","层","平均 z (Å)","元素","数量","统计方式",metrics[metric],"位点"]];
  const x = [], y = [], text = [], colors = [];
  let total = 0, count = 0;
  for (const group of analysis.layers) {
    const ids = group.ids.filter(i => !element || symbols[i] === element);
    if (!ids.length) continue;
    const sum = ids.reduce((v,i) => v+frame.values[i][column],0);
    const value = average ? sum/ids.length : sum;
    total += sum;
    count += ids.length;
    const names = ids.map(i => labels[i]).join(" ");
    rows.push([frame.name,frame.task,group.name,group.z,element || "全部",ids.length,
               average ? "均值":"求和",value,names]);
    x.push(value);
    y.push(group.name);
    text.push(`${ids.length} 个原子 · z̄ ${group.z.toFixed(2)} Å<br>${names}`);
    colors.push(group === activeLayer ? hues[0] : value<0 ? "#235ac8":"#cb4128");
  }
  $("layer").value = activeLayer?.name ?? "";
  $("depth").disabled = !!activeLayer;
  $("chartTitle").textContent = `${frame.name} · 分层${average ? "均值":"求和"}`;
  const summary = `${element || "全部"} · 原胞 ${count} 个原子 · ${average ? "整体均值":"总和"} ${(average ? total/count : total).toFixed(6)}`;
  const hint = activeLayer ? `当前显示 ${activeLayer.name} 的全部原子` : "点击条形可单独查看该层";
  chart([{
    type:"bar",orientation:"h",x,y,text,textposition:"none",marker:{color:colors},
    hovertemplate:"%{y} · %{x:.6f}<br>%{text}<extra></extra>"
  }],{
    yaxis:{autorange:"reversed",type:"category",dtick:1,showgrid:false},
    xaxis:{title:{text:metrics[metric]}}
  },rows,`${summary}\n按 ${analysis.reference} 的 z 坐标固定成员，层间阈值 ${analysis.settings.layer_gap ?? 0.45} Å。${hint}。`);
}

function energyChart() {
  const primary = +analysis.sets[+$("dataset").value].energy;
  const series = analysis.energies[primary];
  const ref = analysis.energy.reference ?? analysis.reference;
  const [p1,p2] = analysis.energy.products ?? [];
  const showProducts = $("energyMode").value === "products";
  $("energyControl").hidden = showProducts;
  if (showProducts) {
    // Multiple TS guesses often reuse exactly the same endpoint calculations.
    const unique = new Map();
    for (const item of analysis.energies) {
      if (!(p1 in item.values && p2 in item.values)) continue;
      const key = item.tasks ? JSON.stringify([item.tasks[p1],item.tasks[p2]]) : item.name;
      if (!unique.has(key) || item === series) unique.set(key,item);
    }
    const compared = [...unique.values()];
    const delta = compared.map(s => s.values[p2]-s.values[p1]);
    const title = `${p2} − ${p1} (eV)`;
    $("chartTitle").textContent = "产物能差";
    const rows = [["来源","参考态",p1+" 任务",p2+" 任务",`${p1} (eV)`,`${p2} (eV)`,title]];
    compared.forEach((s,i) => rows.push([s.name,s.tasks?.[ref] ?? ref,s.tasks?.[p1] ?? "",
                                        s.tasks?.[p2] ?? "",s.values[p1],s.values[p2],delta[i]]));
    chart([{
      type:"bar",orientation:"h",x:delta,y:compared.map(s => s.name),
      marker:{color:delta.map((x,i) => compared[i]===series ? hues[0]:x < 0 ? "#235ac8":"#cb4128")},
      text:delta.map(x => x.toFixed(3)),textposition:"auto",
      hovertemplate:"%{y}<br>%{x:+.6f} eV<extra></extra>"
    }],{
      xaxis:{title:{text:title}},
      yaxis:{autorange:"reversed",type:"category",dtick:1,tickfont:{size:10},showgrid:false}
    },rows,`负值表示 ${p2} 能量较低，正值表示 ${p1} 能量较低。重复使用相同产物任务的批次只显示一次。`);
    return;
  }
  const overlay = $("overlay").value;
  const chosen = [series];
  if (overlay && +overlay !== primary) chosen.push(analysis.energies[+overlay]);
  const rows = [["来源","构型","任务","参考态","相对电子能 (eV)"]];
  const traces = chosen.map((s,i) => {
    const states = frames.filter(f => f.name in s.values);
    for (const f of states) rows.push([s.name,f.name,s.tasks?.[f.name] ?? "",s.tasks?.[ref] ?? ref,s.values[f.name]]);
    return {
      type:"scatter",mode:i ? "markers":"markers+text",name:s.name,
      x:states.map(f => frames.indexOf(f)+(chosen.length===1 ? 0 : i ? 0.19 : -0.1)),y:states.map(f => s.values[f.name]),
      text:states.map(f => `${s.values[f.name].toFixed(3)}`),textposition:"top center",
      customdata:states.map(f => i ? null : {state:f.name}),
      hovertext:states.map(f => `${f.name} · ${s.tasks?.[f.name] ?? s.name}`),
      hovertemplate:"%{hovertext}<br>%{y:+.6f} eV<extra>%{fullData.name}</extra>",
      marker:{symbol:i ? "diamond-open":"line-ew",size:states.map(f => i ? 10:f===frame ? 27:19),
              color:i ? hues[1]:hues[0],line:{width:i ? 2:4,color:i ? hues[1]:hues[0]}}
    };
  });
  const energies = traces.flatMap(t => t.y);
  const min = Math.min(...energies), max = Math.max(...energies);
  const padding = Math.max(0.05,(max-min)*0.18);
  $("chartTitle").textContent = "相对电子能";
  const delta = p1 in series.values && p2 in series.values ?
    ` · ${p2} − ${p1} = ${(series.values[p2]-series.values[p1]).toFixed(4)} eV`:"";
  const note = analysis.energy.paths ? "CP2K 的 TS 为固定结构单点，鞍点及势垒尚待验证。":"各组分别以自身参考态为零点。";
  chart(traces,{
    showlegend:true,
    xaxis:{tickvals:frames.map((_,i) => i),ticktext:frames.map(f => f.name),range:[-0.5,frames.length-0.4]},
    yaxis:{title:{text:`E − E(${ref}) / eV`},range:[min-padding,max+padding]}
  },rows,`参考 ${series.tasks?.[ref] ?? ref}${delta}\n${note}点击主系列能级查看相应构型。`);
}

// Unit-area Gaussian kernels; the weights already include the occupation.
function broaden(spin, site, orbital, grid, sigma, zero) {
  const step = grid[1]-grid[0];
  const norm = 1/(Math.sqrt(2*Math.PI)*sigma);
  const weights = spin.sites[site][orbital];
  const density = new Float64Array(grid.length);
  spin.energies.forEach((energy,i) => {
    const center = energy-zero;
    const start = Math.max(0,Math.ceil((center-6*sigma-grid[0])/step));
    const end = Math.min(grid.length-1,Math.floor((center+6*sigma-grid[0])/step));
    for (let j=start; j<=end; j++) {
      const u = (grid[j]-center)/sigma;
      density[j] += weights[i]*norm*Math.exp(-0.5*u*u);
    }
  });
  return Array.from(density);
}

function orbitals(spectrum, site, id) {
  const input = $(id);
  const options = Object.keys(spectrum.ALPHA.sites[site]);
  const preferred = analysis.pdos.orbitals?.[symbols[labels.indexOf(site)]] ?? "Total";
  const choice = input.dataset.site === site ? input.value : preferred;
  replaceOptions(id,options.map(s => [s,s]),choice);
  input.dataset.site = site;
  return input.value;
}

function pdosChart() {
  const spectrum = analysis.spectra[frame.spectrum];
  const site = labels[base(selected)];
  const other = frames.find(f => f.name === $("otherFrame").value);
  const otherSet = analysis.sets[+($("otherSet").value || $("dataset").value)];
  const otherTask = otherSet.fields[other?.name]?.spectrum;
  const second = analysis.spectra[otherTask];
  $("otherSetControl").hidden = !other || analysis.sets.length===1;
  $("otherControl").hidden = $("otherOrbitalControl").hidden = !second;
  const projected = Object.keys(spectrum?.ALPHA.sites ?? {});
  const valid = projected.includes(site);
  replaceOptions("projection",[...(!valid ? [["",`${site} · 缺投影`]] : []),
    ...projected.map(s => [s,s])],valid ? site : "");
  $("orbital").disabled = !valid;
  $("chartTitle").textContent = `${frame.name} · 占据态 PDOS`;
  if (!valid) {
    $("orbital").replaceChildren();
    chart([],{},[],`${frame.name} 的 ${site} 缺少单原子投影。请从投影位点列表选取已有数据的原子。`);
    return;
  }
  const pairs = [{f:frame,site,spectrum,orbital:orbitals(spectrum,site,"orbital")}];
  if (second) {
    const atoms = Object.keys(second.ALPHA.sites);
    replaceOptions("otherSite",atoms.map(s => [s,s]),$("otherSite").value || site);
    const atom = $("otherSite").value;
    pairs.push({f:{name:other.name,spectrum:otherTask},site:atom,spectrum:second,
                orbital:orbitals(second,atom,"otherOrbital")});
  }
  const [sigma,lo,hi] = ["sigma","lo","hi"].map(id => $(id).valueAsNumber);
  if (!(sigma>=0.02 && sigma<=2 && hi>lo && hi-lo<=200)) {
    chart([],{},[],"σ 需为 0.02 至 2 eV，能量上限应高于下限，窗口宽度最多 200 eV。");
    return;
  }
  const n = Math.max(700,Math.ceil((hi-lo)*6/sigma));
  const grid = Array.from({length:n+1},(_,i) => lo+(hi-lo)*i/n);
  const shifted = $("origin").value === "highest";
  const axis = shifted ? "E − 最高占据能量 (eV)" : "CP2K 原始能量 (eV)";
  const traces = [], notes = [], rows = [[axis],...grid.map(x => [x])];
  const spin = $("spin").value;
  pairs.forEach(({f,site,spectrum,orbital},index) => {
    const zero = shifted ? spectrum.zero:0;
    const alpha = broaden(spectrum.ALPHA,site,orbital,grid,sigma,zero);
    const beta = broaden(spectrum.BETA,site,orbital,grid,sigma,zero);
    const name = `${f.spectrum.split("/").pop()} · ${site} ${orbital}`;
    const total = key => spectrum[key].sites[site][orbital].reduce((a,b) => a+b,0).toFixed(4);
    notes.push(`${f.spectrum} · ${site} ${orbital}  α ${total("ALPHA")} / β ${total("BETA")} e · 零点 ${zero.toFixed(4)} eV`);
    function line(label,values,color,mirror=false) {
      rows[0].push(`${f.spectrum} ${name} ${label} (e/eV) σ=${sigma} 零点=${zero} eV`);
      values.forEach((v,i) => rows[i+1].push(v));
      traces.push({
        type:"scatter",mode:"lines",x:grid,y:mirror ? values.map(v => -v) : values,
        customdata:values,name:`${name} ${label}`,
        line:{width:1.9,color,dash:index ? "dot":"solid"},
        hovertemplate:"%{x:.3f} eV · %{customdata:.4f} e/eV<extra>%{fullData.name}</extra>"
      });
    }
    if (spin==="sum") line("α + β",alpha.map((v,i) => v+beta[i]),hues[index]);
    if (spin==="both" || spin==="ALPHA") line("α",alpha,hues[index*2]);
    if (spin==="both" || spin==="BETA") line("β",beta,hues[index*2+1],spin==="both");
  });
  notes.push("占据数按完整投影求和。"+(spin==="both" ? "β 镜像向下，CSV 保留正值。":"")+"峰尾来自高斯展宽。");
  chart(traces,{
    showlegend:true,xaxis:{title:{text:axis},range:[lo,hi]},
    yaxis:{title:{text:"占据态 PDOS (e/eV)"}}
  },rows,notes.join("\n"));
}

function refreshAnalysis() {
  if (mode==="trend") trend();
  if (mode==="layers") layerStats();
  if (mode==="energy") energyChart();
  if (mode==="pdos") pdosChart();
  if (mode==="density") densityChart();
}

function switchView(next, session) {
  const wasMotion = mode==="motion";
  if (wasMotion) pauseMotion();
  mode = next;
  activeLayer = null;
  $("depth").disabled = false;
  $("depth").value = "1";
  const structure = mode==="structure";
  document.querySelector(".workbench").classList.toggle("split",!structure);
  $("inspector").hidden = !structure;
  $("panel").hidden = structure;
  for (const item of $("views").children) item.classList.toggle("active",item.dataset.view===mode);
  $("common").hidden = mode!=="trend" && mode!=="layers";
  $("atomControl").hidden = $("compareControl").hidden = mode!=="trend";
  $("elementControl").hidden = $("aggregateControl").hidden = $("layerControl").hidden = mode!=="layers";
  $("energyTools").hidden = mode!=="energy";
  $("spectrumTools").hidden = mode!=="pdos";
  $("densityTools").hidden = mode!=="density";
  $("motionTools").hidden = $("readout").hidden = mode!=="motion";
  $("dataset").hidden = analysis.sets.length<2 || mode==="motion" || mode==="density";
  const available = f => {
    if (mode==="motion") return analysis.vibration.modes.some(item => item.state===f.name);
    if (mode==="density") return !!analysis.density[f.name];
    return true;
  };
  frames.forEach((f,i) => {$("states").children[i].disabled=!available(f)});
  if (!available(frame)) frame=frames.find(available);
  if (mode==="motion") chooseMode();
  if (mode==="density") chooseDensity();
  if (!$("common").hidden) $("colors").value = $("metric").value;
  if (["pdos","energy","density","motion"].includes(mode)) $("colors").value = "element";
  const view = mode==="motion" ? motionCamera : wasMotion ? initial:undefined;
  if (session) restoreControls(session);
  return draw(session?.camera ?? view).then(() => {
    Plotly.Plots.resize(plot);
    if (!structure && !graph.hidden) Plotly.Plots.resize(graph);
  });
}

function downloadRows() {
  const escape = value => `"${String(value).replaceAll('"','""')}"`;
  const data = chartRows.map(row => row.map(escape).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff",data],{type:"text/csv;charset=utf-8"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `DFTViz-${mode}-${frame.name}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url),1000);
}

function setupAnalysis() {
  const views = {structure:"三维结构"};
  if (keys.length) Object.assign(views,{trend:"位点变化",layers:"分层统计"});
  if (analysis.energies.length) views.energy = "反应能量";
  if (Object.keys(analysis.spectra).length) views.pdos = "PDOS";
  if (Object.keys(analysis.density ?? {}).length) {
    views.density = "电子密度";
    setupDensity();
  }
  if (analysis.vibration?.modes.length) {
    views.motion = "振动动画";
    setupMotion();
  }
  $("views").hidden = false;
  for (const [id,name] of Object.entries(views)) {
    button("views",name,() => switchView(id));
    const item = $("views").lastElementChild;
    item.dataset.view = id;
    item.classList.toggle("active",id===mode);
  }
  replaceOptions("dataset",analysis.sets.map((s,i) => [i,s.note]),0);
  $("dataset").hidden = analysis.sets.length<2;
  $("dataset").onchange = () => {loadDataset();draw()};
  replaceOptions("metric",Object.entries(metrics),analysis.settings.metric ?? keys[0]);
  replaceOptions("atom",labels.map((s,i) => [i,s]),selected);
  symbols.forEach((_,i) => $("compare").add(new Option(labels[i],i)));
  for (const symbol of Object.keys(styles)) $("element").add(new Option(symbol,symbol));
  $("metric").onchange = () => {$("colors").value=$("metric").value;draw()};
  $("atom").onchange = () => selectSite(+$("atom").value);
  for (const group of analysis.layers) $("layer").add(new Option(group.name,group.name));
  $("layer").onchange = () => {
    activeLayer = analysis.layers.find(group => group.name===$("layer").value);
    $("depth").value = "1";
    draw();
  };
  $("element").onchange = () => {activeLayer=null;draw()};
  analysis.energies.forEach((s,i) => $("overlay").add(new Option(s.name,i)));
  if (!analysis.energy.products) $("energyMode").options[1].disabled = true;
  $("projection").onchange = () => {
    if ($("projection").value) selectSite(labels.indexOf($("projection").value));
  };
  for (const f of frames) if (f.spectrum) $("otherFrame").add(new Option(f.name,f.name));
  analysis.sets.forEach((set,i) => $("otherSet").add(new Option(set.note.split(" · 参考")[0],i)));
  $("sigma").value = analysis.pdos.sigma ?? 0.15;
  [$("lo").value,$("hi").value] = analysis.pdos.range ?? [-10,1];
  for (const id of ["compare","aggregate","energyMode","overlay","orbital","spin","origin",
                    "otherFrame","otherSet","otherSite","otherOrbital","sigma","lo","hi"]) {
    $(id).onchange = refreshAnalysis;
  }
  $("saveChart").onclick = () => Plotly.downloadImage(graph,{
    format:"png",scale:2,filename:`DFTViz-${mode}-${frame.name}`
  });
  $("csv").onclick = downloadRows;
  const resize = new ResizeObserver(() => {
    if (!$("panel").hidden && graph.data && !graph.hidden) Plotly.Plots.resize(graph);
    if (plot.data) Plotly.Plots.resize(plot);
  });
  resize.observe($("chart"));
  resize.observe(plot.parentElement);
}

function loadDataset() {
  const set = analysis.sets[+$("dataset").value];
  model.note = set.note;
  for (const f of frames) Object.assign(f,set.fields[f.name]);
  domains = keys.map(domain);
}
