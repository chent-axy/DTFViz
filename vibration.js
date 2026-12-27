let animationTimer = null;
let frameDistances = [];
const motionSettings = model.analysis?.vibration;
const motionCamera = camera([1.66,-0.55,1.10]);
const currentMode = () => motionSettings.modes[+$("normalMode").value];
const amplitude = () => $("amplitude").valueAsNumber;

function pauseMotion() {
  clearTimeout(animationTimer);
  animationTimer = null;
  $("play").textContent = "播放";
}

function chooseMode() {
  pauseMotion();
  const choices = motionSettings.modes.flatMap((item,i) =>
    item.state===frame.name ? [[i,`${item.number} · ${item.frequency.toFixed(3)}i cm⁻¹`]]:[]);
  replaceOptions("normalMode",choices,$("normalMode").value);
  $("phase").value = 0;
  $("depth").value = "0.25";
  const ids = visible();
  const vectors = currentMode().vectors;
  if (vectors.some((v,i) => Math.hypot(...v)>0 && !ids.includes(i))) $("depth").value = "1";
  $("gif").hidden = $("mp4").hidden = !currentMode().movies;
}

function displaced(index) {
  const displacement = amplitude()*Math.sin(2*Math.PI*index/motionSettings.frames);
  return currentMode().vectors.map((v,i) => add(frame.positions[i],times(v,displacement)));
}

function modeDistances(positions) {
  const matrix = frame.basis;
  const reciprocal = [cross(matrix[1],matrix[2]),cross(matrix[2],matrix[0]),cross(matrix[0],matrix[1])];
  const determinant = dot(matrix[0],reciprocal[0]);
  return currentMode().pairs.map(([a,b]) => {
    const delta = diff(positions[b],positions[a]);
    const shift = reciprocal.map((v,i) => frame.pbc[i] ? Math.floor(dot(v,delta)/determinant) : 0);
    const wrapped = diff(delta,translate(shift,matrix));
    return Math.min(...frame.offsets.map(t => Math.hypot(...add(wrapped,t))));
  });
}

function motionChart() {
  const item = currentMode();
  const count = motionSettings.frames;
  const pairNames = item.pairs.map(([a,b]) => `${labels[a]}–${labels[b]}`);
  const steps = Array.from({length:count},(_,i) => i+1);
  frameDistances = steps.map(i => modeDistances(displaced(i-1)));
  const traces = pairNames.map((name,i) => ({
    type:"scatter",mode:"lines",name,x:steps,y:frameDistances.map(row => row[i]),
    line:{color:hues[i%hues.length],width:2.5},
    hovertemplate:"第 %{x} 帧 · %{y:.4f} Å<extra>%{fullData.name}</extra>"
  }));
  const rows = [["结构","模式","虚频绝对值 (cm^-1)","峰值 (Å)","帧",...pairNames.map(s => s+" (Å)")]];
  steps.forEach((step,i) => rows.push([frame.name,item.number,item.frequency,amplitude(),step,...frameDistances[i]]));
  $("chartTitle").textContent = `${frame.name} · 虚频位移`;
  const note = item.movies ? `GIF、MP4 使用配置振幅 ${motionSettings.amplitude} Å 和 ${motionSettings.fps} fps。`:"";
  chart(traces,{
    showlegend:true,xaxis:{title:{text:"模式帧"},range:[1,count]},yaxis:{title:{text:"原子间距 (Å)"}}
  },rows,`按简正模式往复位移，显示局部运动，帧序号不代表反应时间。点击曲线跳转。\n${note}XYZ 和 CSV 按当前振幅导出。`);
}

function drawMotion(view) {
  const index = +$("phase").value;
  const item = currentMode();
  const positions = displaced(index);
  const ids = visible();
  const shown = new Set(ids);
  const traces = [atomMesh(ids,palette(ids),positions)];
  const links = frame.bonds.filter(([i,j]) => shown.has(i) && shown.has(j));
  if ($("bonds").checked && links.length) {
    traces.push(lines(links.map(([i,j,end]) => {
      if (!end) return [positions[i],positions[j]];
      const shift = times(add(diff(positions[i],frame.positions[i]),diff(positions[j],frame.positions[j])),0.5);
      return [positions[i],add(end,shift)];
    }),"#a0b0c6",6));
  }
  const annotations = [];
  const arrows = [];
  item.pairs.forEach(([a,b],i) => {
    if (shown.has(a) && shown.has(b) && Math.abs(Math.hypot(...diff(positions[a],positions[b]))-frameDistances[index][i])<1e-4) {
      traces.push(lines([[positions[a],positions[b]]],hues[i%hues.length],7));
    }
  });
  const heads = {type:"cone",x:[],y:[],z:[],u:[],v:[],w:[],anchor:"tip",sizemode:"absolute",
                 sizeref:0.17,colorscale:[[0,"#253c62"],[1,"#253c62"]],showscale:false,hoverinfo:"skip"};
  for (const i of ids) {
    const v = item.vectors[i];
    if (Math.hypot(...v)<0.09) continue;
    const [x,y,z] = positions[i];
    annotations.push({x,y,z,text:labels[i],showarrow:false,yshift:22,bgcolor:"#fffffff0",font:{size:11}});
    if (!$("arrows").checked) continue;
    const tip = add(positions[i],times(unit(v),0.5+Math.hypot(...v)*0.8));
    arrows.push([positions[i],tip]);
    ["x","y","z"].forEach((key,j) => heads[key].push(tip[j]));
    ["u","v","w"].forEach((key,j) => heads[key].push(v[j]));
  }
  if (arrows.length) traces.push(lines(arrows,"#253c62",5),heads);
  const bounds = [0,1,2].map(d => extent(ids.map(i => frame.positions[i]),d));
  const width = Math.max(...bounds.map(([a,b]) => b-a))+2+2*amplitude();
  const scene = {aspectmode:"cube",dragmode:"orbit",annotations,
                 camera:view ?? plot.layout?.scene.camera ?? initial,bgcolor:"rgba(0,0,0,0)"};
  ["xaxis","yaxis","zaxis"].forEach((axis,i) => {
    const mid = (bounds[i][0]+bounds[i][1])/2;
    scene[axis]={visible:false,range:[mid-width/2,mid+width/2],autorange:false};
  });
  $("counter").textContent = `第 ${index+1} / ${motionSettings.frames} 帧`;
  $("readout").replaceChildren();
  item.pairs.forEach(([i,j],k) => {
    const text = document.createElement("span");
    text.textContent = `${labels[i]}–${labels[j]} ${frameDistances[index][k].toFixed(3)} Å`;
    text.style.color = hues[k%hues.length];
    $("readout").append(text);
  });
  $("details").textContent = `${ids.length} / ${symbols.length} 个原子 · 彩线标记测距对`;
  return Plotly.react(plot,traces,{scene,showlegend:false,margin:{l:0,r:0,t:0,b:0},
    paper_bgcolor:"rgba(0,0,0,0)"},{displayModeBar:false,scrollZoom:true,responsive:true});
}

function motionView(view) {
  info();
  motionChart();
  return drawMotion(view);
}

function setPhase(index) {
  $("phase").value = (index+motionSettings.frames)%motionSettings.frames;
  return drawMotion();
}

function playMotion() {
  if (animationTimer!==null) return pauseMotion();
  $("play").textContent = "暂停";
  const tick = async () => {
    const start = performance.now();
    const token = animationTimer;
    await setPhase(+$("phase").value+1);
    if (animationTimer!==token || mode!=="motion") return;
    const period = 1000/(motionSettings.fps*(+$("speed").value));
    animationTimer = setTimeout(tick,Math.max(0,period-(performance.now()-start)));
  };
  animationTimer = setTimeout(tick,0);
}

function exportMode(format) {
  const item = currentMode();
  const link = document.createElement("a");
  link.download = `${frame.name}-mode${item.number}.${format}`;
  if (format==="xyz") {
    const lines = [];
    for (let i=0;i<motionSettings.frames;i++) {
      lines.push(symbols.length,`${frame.name} mode ${item.number} frame ${i+1} amplitude ${amplitude()} Angstrom`);
      displaced(i).forEach((p,j) => lines.push(symbols[j]+" "+p.map(x => x.toFixed(8)).join(" ")));
    }
    link.href = URL.createObjectURL(new Blob([lines.join("\n")+"\n"],{type:"text/plain"}));
  } else {
    const bytes = Uint8Array.from(atob(item.movies[format]),ch => ch.charCodeAt(0));
    link.href = URL.createObjectURL(new Blob([bytes],{type:format==="mp4" ? "video/mp4":"image/gif"}));
  }
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),1000);
}

function setupMotion() {
  $("phase").max = motionSettings.frames-1;
  $("amplitude").value = motionSettings.amplitude;
  $("normalMode").onchange = () => {chooseMode();draw()};
  $("amplitude").onchange = () => {
    if (!(amplitude()>=0.01 && amplitude()<=2)) $("amplitude").value = motionSettings.amplitude;
    draw();
  };
  $("arrows").onchange = () => drawMotion();
  $("phase").oninput = () => {pauseMotion();drawMotion()};
  $("prev").onclick = () => {pauseMotion();setPhase(+$("phase").value-1)};
  $("next").onclick = () => {pauseMotion();setPhase(+$("phase").value+1)};
  $("play").onclick = playMotion;
  for (const id of ["gif","mp4","xyz"]) $(id).onclick = () => exportMode(id);
}
