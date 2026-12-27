"use strict";
const $ = id => document.getElementById(id);
const examples = [...$("examples").children];
const kinds = {heatmap:"热力图",bars:"分组柱状图"};
let project, frame, toastTimer, busy=false;

function notify(message, error=false) {
  clearTimeout(toastTimer);
  $("toast").classList.toggle("problem",error);
  $("toast").textContent=message;
  $("toast").hidden=false;
  toastTimer=setTimeout(() => $("toast").hidden=true,error ? 10000:3500);
}

async function request(action, options={}) {
  const response=await fetch(action,{
    method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({revision:project?.revision ?? 0,...options})
  });
  if (!response.ok) throw Error((await response.json()).error);
  return action==="export" ? response.blob():response.json();
}

function updateProject(info) {
  project=info;
  document.title=info.config.view.title+" · DFTViz 1.0";
  $("name").querySelector("h1").textContent=info.config.view.title;
  $("path").textContent=$("path").title=info.path;
  $("history").hidden=!info.recent.length;
  $("recent").replaceChildren();
  for (const path of info.recent) {
    const button=document.createElement("button");
    const text=document.createElement("span");
    const icon=document.createElement("i");
    icon.textContent="\ue8a5";
    text.textContent=path.split(/[\\/]/).pop();
    button.title=path;
    button.append(icon,text);
    button.classList.toggle("active",path===info.path);
    button.onclick=() => run("recent",{path});
    $("recent").append(button);
  }
  examples.forEach((button,i) => {
    button.classList.toggle("active",info.example===i);
  });
}

async function showPreview(pending) {
  const next=document.createElement("iframe");
  next.title="交互式可视化";
  next.style.visibility="hidden";
  const loaded=new Promise(resolve => next.onload=resolve);
  next.src=pending ? "preview":"current";
  $("canvas").append(next);
  try {
    await loaded;
    if (!next.contentWindow.viewerReady) throw Error("预览加载失败，请核对数据和项目配置。");
    await next.contentWindow.viewerReady;
    if (pending) updateProject(await request("commit"));
    frame?.remove();
    frame=next;
    frame.style.visibility="visible";
    $("welcome").hidden=true;
  } catch (error) {
    next.remove();
    throw error;
  }
}

function snapshot() {
  return frame.contentWindow.projectSession();
}

function download(blob) {
  const link=document.createElement("a");
  link.href=URL.createObjectURL(blob);
  link.download=project.config.view.output.split(/[\\/]/).pop();
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),5000);
}

async function run(action, options={}) {
  if (busy) return;
  busy=true;
  document.body.classList.remove("expanded");
  $("toast").hidden=$("error").hidden=true;
  $("loading").hidden=false;
  $("task").textContent=({save:"正在保存项目",export:"正在打包离线页面",open:"请选择本机文件"})[action] ??
    "正在读取数据与绘图，首次生成动画需要约半分钟";
  $("status").textContent="处理中";
  for (const button of document.querySelectorAll("button")) button.disabled=true;
  $("apply").textContent="正在处理…";
  try {
    const result=await request(action,options);
    if (result.cancelled) return;
    if (result.columns) {
      mapColumns(result);
      return;
    }
    if (action==="export") {
      download(result);
      notify("已生成离线 HTML，请在下载记录中查看");
    } else if (action==="save") {
      updateProject(result);
      notify("项目已保存到 "+project.path);
    } else {
      if (!result.preview) updateProject(result);
      await showPreview(Boolean(result.preview));
      $("settings").close();
    }
  } catch (error) {
    if ($("settings").open) {
      $("error").textContent=error.message;
      $("error").hidden=false;
    } else notify(error.message,true);
  } finally {
    $("loading").hidden=true;
    $("status").textContent=project ? "本地运行 · 已就绪":"等待选择项目";
    $("apply").textContent="应用并预览";
    for (const button of document.querySelectorAll("button")) button.disabled=false;
    for (const button of $("actions").children) button.disabled=!project;
    busy=false;
  }
}

function form(title,hint,submit) {
  $("caption").textContent=title;
  $("hint").textContent=hint;
  $("fields").replaceChildren();
  $("settings").classList.remove("wide");
  $("error").hidden=$("advanced").hidden=true;
  $("parameters").onsubmit=event => {
    event.preventDefault();
    try {submit()} catch (error) {
      $("error").hidden=false;
      $("error").textContent=error.message;
    }
  };
  if (!$("settings").open) $("settings").showModal();
}

function field(title, value, options={}) {
  const label=document.createElement("label");
  const input=document.createElement(options.choices ? "select":options.tag ?? "input");
  if (options.choices) {
    for (const [key,text] of Object.entries(options.choices)) input.add(new Option(text,key));
  } else if (options.min!==undefined) {
    input.type="number";
    input.min=options.min;
    input.max=options.max;
    input.step=options.step ?? "any";
  }
  input.required=true;
  input.value=value;
  if (options.full) label.className="full";
  label.append(title,input);
  $("fields").append(label);
  return input;
}

function mapColumns({columns,name}) {
  form("选择 CSV 列",name+" · 每个构型与位点组合需要一个有效数值。",() => {
    run("csv",{state:state.value,site:site.value,metric:metric.value,kind:kind.value});
  });
  const choices=Object.fromEntries(columns.map(name => [name,name]));
  const state=field("构型列",columns.find(c => /^(state|构型|状态)$/i.test(c)) ?? columns[0],{choices});
  const site=field("位点列",columns.find(c => /^(site|原子|位点)$/i.test(c)) ?? columns[1],{choices});
  const metric=field("数值指标",columns.find(c => ![state.value,site.value].includes(c)),{choices});
  const kind=field("图表类型","heatmap",{choices:kinds});
}

function editProject() {
  const config=structuredClone(project.config);
  const view=config.view;
  const structure=view.kind==="structure";
  const changes=[];
  form("项目参数","修改后点击应用查看效果。使用「另存项目」将参数和当前视图写入 TOML。",() => {
    config.session=snapshot();
    for (const apply of changes) apply();
    run("apply",{config});
  });
  $("advanced").hidden=false;
  $("advanced").onclick=editText;
  const title=field("项目名称",view.title,{full:true});
  changes.push(() => view.title=title.value.trim());
  if (structure) {
    const settings=config.structure ??= {};
    const repeat=field("扩胞倍数 · a, b, c",(settings.repeat ?? [1,1,1]).join(", "));
    const bond=field("默认成键半径系数",settings.bond_factor ?? 1.16,{min:0,max:3});
    changes.push(() => {
      settings.repeat=repeat.value.split(/[,，\s]+/).map(Number);
      settings.bond_factor=+bond.value;
      if (settings.repeat.length!==3 || settings.repeat.some(v => !Number.isInteger(v) || v<1)) {
        throw Error("请填写三个正整数作为扩胞倍数。");
      }
    });
    if (config.metrics) {
      const gap=field("分层高度差 (Å)",config.analysis?.layer_gap ?? 0.45,{min:0.001,max:100});
      changes.push(() => {(config.analysis ??= {}).layer_gap=+gap.value});
    }
    if (config.density) {
      const stride=field("密度显示采样步长",config.density.stride ?? 2,{min:1,max:100,step:1});
      changes.push(() => config.density.stride=+stride.value);
    }
    if (config.vibration) {
      const amplitude=field("动画导出振幅 (Å)",config.vibration.amplitude ?? 0.3,{min:0.01,max:2});
      const fps=field("动画导出帧率 (fps)",config.vibration.fps ?? 20,{min:1,max:60,step:1});
      changes.push(() => {
        config.vibration.amplitude=+amplitude.value;
        config.vibration.fps=+fps.value;
        if (config.vibration.amplitude!==project.config.vibration.amplitude) {
          config.session.controls.amplitude=amplitude.value;
        }
      });
    }
    if (settings.bond_cutoffs) {
      for (const [pair,cutoff] of Object.entries(settings.bond_cutoffs)) {
        const input=field(`${pair} 截止距离 (Å)`,cutoff,{min:0,max:20});
        changes.push(() => settings.bond_cutoffs[pair]=+input.value);
      }
    }
  } else {
    const kind=field("图表类型",view.kind,{choices:kinds});
    const digits=field("小数位数",view.digits ?? 3,{min:0,max:10,step:1});
    const sites=field("位点筛选 · 逗号分隔，支持 Fe* 等通配符",(view.sites ?? ["*"]).join(", "),{full:true});
    const states=field("构型顺序 · 逗号分隔",config.data.states.join(", "),{full:true});
    const list=input => input.value.split(/[,，]/).map(x => x.trim()).filter(Boolean);
    changes.push(() => {
      view.kind=kind.value;
      view.digits=+digits.value;
      view.sites=list(sites);
      config.data.states=list(states);
    });
  }
}

function editText() {
  form("编辑 TOML","此处显示已应用的配置。文件路径相对于当前项目目录解析。",() => run("apply",{text:editor.value}));
  $("settings").classList.add("wide");
  const editor=field(project.path,project.text,{tag:"textarea",full:true});
  editor.spellcheck=false;
}

$("open").onclick=$("browse").onclick=() => run("open");
$("edit").onclick=editProject;
$("save").onclick=() => run("save",{session:snapshot()});
$("export").onclick=() => run("export",{session:snapshot()});
$("cancel").onclick=() => $("settings").close();
$("settings").oncancel=event => {if (busy) event.preventDefault()};
$("toggle").onclick=() => document.body.classList.toggle(innerWidth>1200 ? "folded":"expanded");
$("shade").onclick=() => document.body.classList.remove("expanded");
examples.forEach((button,index) => button.onclick=() => run("example",{index}));
window.addEventListener("pagehide",() => navigator.sendBeacon("close",""));
setInterval(() => request("ping").catch(() => {
  $("status").textContent="服务已断开";
  notify("本地服务已断开，请重新打开 DFTViz.cmd。",true);
}),15000);
run("start");
