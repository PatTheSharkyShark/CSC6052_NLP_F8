"use strict";
const archiveData = JSON.parse(document.getElementById("archive-data").textContent);
const sources = archiveData.policy_sources;
const requestedPolicy = new URLSearchParams(location.hash.slice(1)).get("branch");
const sourcePolicy = sources && Object.hasOwn(sources,requestedPolicy) ? requestedPolicy : "llm_guided_search";
const D = sources ? sources[sourcePolicy] : archiveData;
const directMode = !!D.protocol.search?.settings?.llm_direct_only;
const originLabel = directMode ? "Direct proposals" : "Anchors";
function sourceLabel(id){
  const counts=sources[id].sample_counts;
  const name=id==="llm_guided_search"?"LLM":"Historical Basic";
  return name+" · "+(counts.default??"—")+" dev / "+(counts.held_out??"—")+" held-out";
}
document.body.classList.toggle("suite", Boolean(D.suite));
const metricDefinitions = D.registry.metrics;
const W = document.getElementById("workspace");
const I = document.getElementById("inspector");
const NS = "http://www.w3.org/2000/svg";
const branchNames = {llm_guided_search: "LLM", heuristic_local_search: "Basic", archive: "Archive", shared: "Round 0"};
const metrics = ["overall_pass_rate", "tpot_ms", "decode_tps", "package_j_per_100_tokens", "ttft_ms",
  D.suite ? "process_rss_high_water" : "peak_memory_bytes", "trace_repeats", "tpot_ms_stdev", "weighted_score"];
const views = ["Overview", "Config Map", "Feedback", "Replay", "Timeline", "Resources",
  ...(D.suite ? ["Comparison"] : []), "Evidence"];
const params = new URLSearchParams(location.hash.slice(1));
window.addEventListener("hashchange",()=>location.reload());
const state = {
  view: views.includes(params.get("view")) ? params.get("view") : "Overview",
  branch: sources ? sourcePolicy : D.branches[params.get("branch")] ? params.get("branch") : "all",
  focusBranch: D.branches[params.get("focus")] ? params.get("focus") : Object.keys(D.branches)[0],
  round: Number(params.get("round") || 0),
  node: params.get("node"), candidate: params.get("candidate"), metric: "tpot_ms",
  expanded: new Set(), nearby: true, zoom: 1, rejects: false, lineage: false, axis: "",
  graphMode: params.get("graph")==="Candidate lineage"?"Candidate lineage":params.get("graph")==="Decision evidence"?"Decision evidence":"Round overview",
  graphFit: true, graphReveal: false, graphOnly: false, showAllEdges: false, advanced: false, inspector: null,
  origin: "all", outcome: "all", cellFilter: "all", pins: [], slices: {},
  mode: "Request overview", run: null, secondRun: null, event: null, eventPin: null, eventFamily: "", range: null,
  resourceScope: "window", resourceValue: "sum", evidenceSearch: "", overviewBackend: ""
};
if(state.view==="Feedback"&&D.graph.nodes[state.node]?.kind==="candidate"){
  state.expanded.add(`${state.focusBranch}:${state.round}`);
}
const windows = {...D.windows};

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (cls) node.className = cls;
  return node;
}
function svg(tag, attrs, text) {
  const node = document.createElementNS(NS, tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
function set(parent, ...children) { parent.replaceChildren(...children.filter(Boolean)); return parent; }
function pane(title, ...items) { const p = element("section", null, "pane"); return set(p, element("h2", title), ...items); }
function button(text, callback, pressed) {
  const b = element("button", text);
  b.type = "button";
  if (pressed !== undefined) b.setAttribute("aria-pressed", pressed);
  b.addEventListener("click", callback);
  return b;
}
function select(label, options, value, callback) {
  const wrap = element("label", label);
  const input = element("select");
  input.setAttribute("aria-label", label);
  for (const [id, text] of options) {
    const opt = element("option", text); opt.value = id; input.append(opt);
  }
  input.value = value;
  input.addEventListener("change", () => callback(input.value));
  wrap.append(input); return wrap;
}
function link(url, text) {
  if (!url || /^(?:[a-z]+:|\/\/)/i.test(url)) return element("span", text + " unavailable", "muted");
  const a = element("a", text);
  a.href = url;
  return a;
}
function details(title, value) {
  const row = element("details");
  return set(row, element("summary", title), element("pre", JSON.stringify(value, null, 2)));
}
function table(headers, rows, cls = "") {
  const t = element("table", null, "table " + cls);
  const header = element("tr"), thead = element("thead");
  for (const h of headers) {
    const th = element("th", h); th.scope = "col"; header.append(th);
  }
  thead.append(header); t.append(thead);
  const body = element("tbody");
  for (const row of rows) {
    const tr = element("tr");
    for (const value of row) {
      const td = element("td");
      if (value instanceof Node) td.append(value); else td.textContent = value ?? "—";
      tr.append(td);
    }
    body.append(tr);
  }
  t.append(body); return t;
}
function scroll(child, label, cls = "") {
  const d = element("div", null, "scroll " + cls);
  d.tabIndex = 0; d.setAttribute("aria-label", label); d.append(child); return d;
}
function pairs(obj) {
  const dl = element("dl", null, "kv");
  for (const [k,v] of Object.entries(obj || {})){
    const cell=element("dd");
    if(typeof v==="string"&&/^(?:(?:c|r)-)?[0-9a-f]{24,}$/i.test(v)){
      const copy=button("Copy",async ()=>{
        try {
          if(navigator.clipboard)await navigator.clipboard.writeText(v);
          else {
            const input=element("textarea");input.value=v;cell.append(input);
            input.select();const copied=document.execCommand("copy");input.remove();
            if(!copied)throw Error("Clipboard unavailable");
          }
          copy.textContent="Copied";
        }catch{window.prompt("Full ID",v);}
      });
      copy.setAttribute("aria-label",`Copy full ${k}`);
      cell.append(set(element("span",null,"short-value"),element("code",v.slice(0,10)),copy));
    }else cell.textContent=v === null || v === undefined ? "Unavailable" : typeof v === "object" ? JSON.stringify(v) : v;
    dl.append(element("dt", k),cell);
  }
  return dl;
}
function short(id) { return id?.replace(/^c-/, "").slice(0, 8) || "Unknown"; }
function policy(name) { return branchNames[name] || name; }
function activeBranches() { return state.branch === "all" ? Object.keys(D.branches) : [state.branch]; }
function currentBranch() {
  return state.branch !== "all" ? state.branch : D.branches[state.focusBranch] ? state.focusBranch : Object.keys(D.branches)[0];
}
function candidate(cid, branch = currentBranch()) { return D.branches[branch]?.candidates[cid]; }
function describe(cid, branch) {
  const p = candidate(cid, branch)?.parameters || {};
  return [p.runtime, p.backend, p.quantization, p.decoding, p.gpu_layers === undefined ? null : `GPU ${p.gpu_layers}`, `#${short(cid)}`].filter(Boolean).join(" · ");
}
function metricValue(row, name) {
  if (name === "trace_repeats") return row?.diagnostics?.repeats ?? null;
  if (name === "weighted_score") return D.decisions[currentBranch()]?.scores[row?.id]?.at(-1)?.total ?? null;
  if (name === "process_rss_high_water") {
    const values=(row?.process_memory??[]).map(r=>r.values[name]).filter(Number.isFinite);
    return values.length ? Math.max(...values) : null;
  }
  return row?.metrics?.[name] ?? null;
}
function display(value, key = "") {
  if (value === null || value === undefined) return "Unavailable";
  if (key === "overall_pass_rate" || key === "pass_rate") return `${(100 * value).toFixed(1)}%`;
  if (key === "gpu_activity_peak_pct") return `${value.toFixed(1)}%`;
  if (typeof value !== "number") return String(value);
  return Number.isInteger(value) ? value.toLocaleString("en-US") : value.toFixed(3);
}
function highlightCandidate(cid, branch, view) {
  state.candidate = cid; state.focusBranch = branch;
  const row = candidate(cid, branch);
  state.round = row?.round ?? state.round;
  state.node = Object.values(D.graph.nodes).find(n => n.candidate === cid && (n.branch === branch || n.branch === "shared"))?.id ?? null;
  if (view) {
    state.view = view; state.branch = branch;
    if (view === "Config Map") { state.slices = {}; state.cellFilter = "all"; }
  }
  if(state.view==="Feedback"){state.graphMode="Candidate lineage";state.expanded.add(`${branch}:${state.round}`);state.graphReveal=true;}
  showInspector();
  render(view === "Config Map");
}
function save(name, data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type:"application/json"}));
  const a = element("a"); a.download = name; a.href = url; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function toolbar(...items) { return set(element("div", null, "controls"), ...items); }
function heading(title, sub) { return [element("h1", title), sub ? element("p", sub, "status-line") : null]; }

function trajectoryChart(cohorts) {
  const svgChart = svg("svg", {viewBox:"0 0 660 205", role:"img", "aria-label":"Archived incumbent metrics at the same completed candidate counts"});
  const field = {tpot_ms:"tpot_ms", overall_pass_rate:"pass_rate", decode_tps:"tps",
                 package_j_per_100_tokens:"package_energy", ttft_ms:"ttft_ms"}[state.metric] || "tpot_ms";
  const shared = cohorts.length > 1 ? cohorts[0].trajectory.map(r=>r.evaluated).filter(n=>cohorts.every(b=>b.trajectory.some(r=>r.evaluated===n))) : null;
  const series = cohorts.map(cohort => cohort.trajectory.filter(r => (shared === null || shared.includes(r.evaluated)) && r[field]!=null));
  const points = series.flat();
  if (!points.length) return element("p","No comparable recorded trajectory for this metric.","muted");
  const left=65, width=545, top=22, height=140;
  const minX = Math.min(...points.map(p=>p.evaluated)), maxX = Math.max(...points.map(p=>p.evaluated));
  const minY = Math.min(...points.map(p=>p[field])), maxY = Math.max(...points.map(p=>p[field]));
  const x = p => left + width*(maxX===minX ? 0.5 : (p.evaluated-minX)/(maxX-minX));
  const y = p => top + height*(maxY===minY ? 0.5 : (maxY-p[field])/(maxY-minY));
  svgChart.append(svg("path",{d:"M65 22 V162 H610",stroke:"#6d8da0",fill:"none"}),
    svg("text",{x:7,y:27},display(maxY,field)), svg("text",{x:7,y:163},display(minY,field)),
    svg("text",{x:235,y:195},"Completed configurations"));
  [...new Set(points.map(p=>p.evaluated))].forEach(n=>svgChart.append(svg("text",{x:x({evaluated:n}),y:178,"text-anchor":"middle"},n)));
  series.forEach((rows,i)=>{
    const color=i===0?"#94bdff":"#91e6b8";
    if (rows.length) svgChart.append(svg("polyline",{points:rows.map(p=>`${x(p)},${y(p)}`).join(" "),fill:"none",stroke:color,"stroke-width":3}));
    rows.forEach(p=>{ const dot=svg("circle",{cx:x(p),cy:y(p),r:4,fill:color}); dot.append(svg("title",{},`${cohorts[i].name}, ${p.evaluated}: ${display(p[field],field)}`)); svgChart.append(dot); });
  });
  return set(element("div",null,"chart"),svgChart);
}
function overview() {
  const bs=activeBranches().map(name=>({id:name,name:policy(name),...D.branches[name]}));
  const content = heading("Overview & Results", "Archived clean measurements and independent confirmation");
  const kpis = element("div", null, "tiles");
  const selected = candidate(bs[0].trajectory.at(-1)?.candidate_id,bs[0].id);
  if(D.suite){
    const models=new Set(), devices=new Set(), runtimes=new Set();
    for(const branch of bs)for(const run of Object.values(branch.runs)){
      if(run.status!=="COMPLETED"||run.simulation)continue;
      if(run.runtime?.model_id)models.add(run.runtime.model_id);
      if(run.runtime?.backend)devices.add(run.runtime.backend);
      if(run.runtime?.adapter)runtimes.add([run.runtime.adapter,run.runtime.revision?.slice(0,12)].filter(Boolean).join(" @ "));
    }
    const archiveRuns=Object.values(bs[0].runs);
    const profiles=Object.entries(D.protocol.profiles||{}).map(([name,p])=>[
      name,p.workload,p.schedule,p.repeats,archiveRuns.filter(r=>r.profile===name&&r.status==="COMPLETED").length]);
    content.push(pane("Experiment coverage",pairs({
      Cohort:D.archive.includes("_smoke_")?"Hardware smoke":"Formal",
      Benchmark_backend:[...devices].join(", ")||null, Model:[...models].join(", ")||null,
      Runtime:[...runtimes].join(", ")||null, Candidate_budget:D.protocol.candidate_budget,
      Archive_status:D.comparison_source?"Completed comparison":archiveRuns.some(r=>r.status==="Pending commit")?"In progress":"Recorded runs",
      Shared_initial_configurations:D.shared.length||null
    }),scroll(table(["Profile","Workload","Schedule","Repeats per configuration","Completed runs"],profiles),
      "Profile coverage")));
    const backends=D.suite.find(section=>section.name==="CPU, ROCm and Vulkan on llama.cpp");
    if(backends){
      const options=[...new Set(backends.rows.map(row=>row[0]))];
      const selectedBackend=options.includes(state.overviewBackend)?state.overviewBackend:
        options.find(name=>devices.has(name))??options[0];
      content.push(pane("Formal backend measurements",toolbar(select("Backend",options.map(name=>[name,name]),
        selectedBackend,value=>{state.overviewBackend=value;render();})),
        scroll(table(backends.columns,backends.rows.filter(row=>row[0]===selectedBackend)),"Selected backend measurements"),
        link(backends.source,"Verified measurements")));
    }
  }
  for (const m of metrics.slice(0,6)) {
    const [label,unit]=metricDefinitions[m];
    const tile=element("div",null,"tile");
    let value=display(metricValue(selected,m),m);
    if (m==="overall_pass_rate" && selected?.quality?.eligible_count!=null && selected.quality.passed_count!=null)
      value=`${selected.quality.passed_count}/${selected.quality.eligible_count} · ${value}`;
    tile.append(element("span",label,"muted"),element("strong",value),element("small",unit));
    kpis.append(tile);
  }
  content.push(pane(`${bs[0].name} development incumbent`,
    ...(selected?[button(describe(selected.id,bs[0].id),()=>highlightCandidate(selected.id,bs[0].id,"Config Map"))]:[]),kpis));
  if(D.protocol.extra_rows?.length){
    for(const b of bs){
      const rows=Object.entries(b.rounds).map(([round,r])=>{
        const batch=r.candidates.map(id=>b.candidates[id]);
        const counts=new Map();
        for(const c of batch){
          const key=c.parameters.runtime+" / "+c.parameters.backend;
          counts.set(key,(counts.get(key)||0)+1);
        }
        const events=r.decision?.proposal_events||[];
        return [round,Array.from(counts,([key,n])=>key+" × "+n).join(" · "),
          Number(round)?events.length:"—",Number(round)?r.anchors:"—",
          events.filter(e=>!e.accepted).length,r.valid+" / "+batch.length];
      });
      content.push(pane(b.name+" · Runtime coverage",scroll(table(
        ["Round","Runtime / backend","Proposed","Accepted","Rejected","Valid / planned"],rows),"Runtime coverage")));
    }
  }
  const metricOptions=metrics.slice(0,5).map(k=>[k,metricDefinitions[k][0]]);
  content.push(pane(bs.length===1?"Search trajectory":"Same-budget trajectory", toolbar(select("Metric",metricOptions,state.metric,v=>{state.metric=v;render();})),
    toolbar(...bs.map((branch,i)=>{const key=element("span",branch.name,"pill");key.style.color=i?"#91e6b8":"#94bdff";return key;})),
    trajectoryChart(bs)));
  for (const b of bs) {
    const rows=b.trajectory.map(r=>[r.round,r.evaluated,r.candidate_id?button(describe(r.candidate_id,b.id),()=>highlightCandidate(r.candidate_id,b.id)):"—",
      display(r.pass_rate,"pass_rate"), display(r.tpot_ms),display(r.ttft_ms),display(r.package_energy),display(r.weighted_score)]);
    content.push(pane(`${b.name} development trajectory`,scroll(table(["Round","Completed","Incumbent","Pass","TPOT","TTFT","J/100","Score"],rows),"Development trajectory"),
      element("p",`Stop: ${b.stop.stop_reason || "Not recorded"}`,"muted"),
      ...(b.feedback_elapsed_s!=null?[pairs({Feedback_decision_seconds:display(b.feedback_elapsed_s)})]:[]),
      link(D.comparison_source,"Archived comparison")));
    const final=b.final;
    const confirmation=final.confirmation_metrics||{};
    content.push(pane(`${b.name} independent confirmation`,
      pairs({status:final.status||"Not recorded",candidate:final.selected_candidate_id,
        held_out_pass:display(confirmation.overall_pass_rate,"pass_rate"),
        decode_tokens_per_second:display(confirmation.decode_tps),
        TPOT_ms:display(confirmation.tpot_ms), TTFT_ms:display(confirmation.ttft_ms),
        package_J_per_100_tokens:display(confirmation.package_j_per_100_tokens),
        confirmation_runs:final.confirmation_run_ids?.length}),
      ...((final.confirmation_run_ids||[]).map(id=>link(b.runs[id]?.source,short(id)))),
      link(b.final_source,"Archived recommendation")));
  }
  return content;
}

function matrix() {
  const M=D.matrix, b=D.branches[currentBranch()], rows=[];
  const cellState=(cell,row)=>cell.legal===false?"illegal":row?.status==="FAILED"||row?.status==="INVALID"?"failed":
    row?.valid?"tested":cell.legal===true&&!row?.attempted?"unmeasured":"unavailable";
  const rowMatches = (values, axes)=>axes.every((axis,i)=>state.slices[axis]==null || String(values[i])===state.slices[axis]);
  const selectedCols=M.columns.map((cols,i)=>rowMatches(cols,M.column_axes)?i:-1).filter(i=>i>=0);
  const values=b ? Object.values(b.candidates).map(r=>metricValue(r,state.metric)).filter(Number.isFinite) : [];
  const min=Math.min(...values),max=Math.max(...values);
  const contents=heading("Configuration Map",`${M.rows.length} × ${M.columns.length}${M.extra_rows?.length ? " + "+M.extra_rows.length : ""} · ${M.theoretical.toLocaleString()} theoretical · ${M.legal_count ?? M.recorded_legal_count ?? "Unknown"} legal${M.mask_verified?" · mask verified against archive":" · mask partial"}`);
  const filters = [["all","All cells"],["tested","Verified measurements"],["failed","Failed or invalid"],
    ["illegal","Unsupported"],["unmeasured","Unmeasured"],["unavailable","Unavailable"],["feasible","Feasible"]];
  contents.push(toolbar(select("Metric",metrics.map(m=>[m,metricDefinitions[m][0]]),state.metric,v=>{state.metric=v;render();}),
    select("Coverage",filters,state.cellFilter,v=>{state.cellFilter=v;render();}),button("Reset slices",()=>{state.slices={};render();})));
  const axes=D.protocol.matrix;
  contents.push(toolbar(...Object.entries(axes).map(([key,opts])=>select(key,[["*","All"],...opts.map(v=>[String(v),String(v)])],
    state.slices[key]??"*",value=>{if(value==="*")delete state.slices[key];else state.slices[key]=value;render();}))));
  const allCells=M.cells.flat().concat(M.extra_rows||[]);
  contents.push(element("p",`Policy: ${policy(currentBranch())} · Attempted ${Object.values(b.candidates).filter(x=>x.attempted).length} · Valid ${Object.values(b.candidates).filter(x=>x.valid).length} · Failed or invalid ${Object.values(b.candidates).filter(x=>["FAILED","INVALID"].includes(x.status)).length} · Unsupported ${allCells.filter(x=>x.legal===false).length}`,"status-line"));
  contents.push(element("p",`${metricDefinitions[state.metric][0]} · ${metricDefinitions[state.metric][1]} · ${values.length ? `${display(min,state.metric)} to ${display(max,state.metric)}`:"No archived values"} · — unmeasured · ? unavailable · × unsupported · ! failed`,"status-line"));
  const filtersMatch=(s,row)=>state.cellFilter==="all"||state.cellFilter===s||
    state.cellFilter==="feasible"&&row?.feasible;
  const t=element("table",null,"table matrix"), thd=element("thead"), tb=element("tbody"), hr=element("tr");
  hr.append(element("th", M.row_axes.join(" / "), "row-label"));
  for(const ci of selectedCols)hr.append(element("th",M.columns[ci].join(" / ")));
  thd.append(hr);t.append(thd,tb);
  M.rows.forEach((row,ri)=>{
    if(!rowMatches(row,M.row_axes))return;
    const tr=element("tr");tr.append(element("th",row.join(" / "),"row-label"));
    let visible=0;
    for(const ci of selectedCols){
      const td=element("td"), cell=M.cells[ri][ci], entry=b.candidates[cell.id], s=cellState(cell,entry);
      if(filtersMatch(s,entry)){
        visible++;
        const v=metricValue(entry,state.metric);
        const pick=button(s==="illegal"?"×":s==="failed"?"!":s==="unavailable"?"?":v===null?"—":display(v,state.metric),()=>{
          state.candidate=cell.id;state.focusBranch=currentBranch();state.cell={row:ri,col:ci};
          if(entry) highlightCandidate(cell.id,currentBranch()); else {state.node=null;renderInspector();}
        },state.candidate===cell.id);
        pick.classList.add(s);pick.dataset.candidate=cell.id;
        pick.title=`${row.join(" / ")} · ${M.columns[ci].join(" / ")} · ${cell.reason || s}`;
        if(Number.isFinite(v) && s==="tested") pick.style.backgroundColor=`hsl(174 45% ${16+24*(max===min?0.5:(v-min)/(max-min))}%)`;
        td.append(pick);
      }
      tr.append(td);
    }
    if(visible)tb.append(tr);
  });
  for(const cell of M.extra_rows||[]){
    const p=cell.parameters, entry=b.candidates[cell.id], kind=cellState(cell,entry);
    if(!filtersMatch(kind,entry)||Object.entries(state.slices).some(([k,v])=>v!=null&&String(p[k])!==v))continue;
    const tr=element("tr"), td=element("td");
    tr.append(element("th",[p.runtime,p.backend,p.quantization].join(" / "),"row-label"));
    td.colSpan=Math.max(1,selectedCols.length);
    const value=metricValue(entry,state.metric);
    const pick=button(value==null?kind:display(value,state.metric),()=>highlightCandidate(cell.id,currentBranch()));
    pick.disabled=!entry;
    pick.classList.add(kind);
    pick.dataset.candidate=cell.id;
    td.append(pick,element("span","  ·  "+p.threads+" threads · "+p.decoding,"muted"));
    tr.append(td);tb.append(tr);
  }
  contents.push(scroll(t,"Configuration matrix"));
  if(state.pins.length)contents.push(pane("Pinned configurations",...state.pins.map(p=>element("p",`${policy(p.branch)} · ${describe(p.id,p.branch)}`)),
    ...(state.pins.length===2?[pairs(comparePinned())]:[]),button("Clear pins",()=>{state.pins=[];render();})));
  return contents;
}
function comparePinned(){
  const [a,b]=state.pins.map(p=>candidate(p.id,p.branch));
  if(!a||!b||!a.partition||a.partition!==b.partition)return {comparison:"Incompatible or unavailable measurement scopes"};
  const delta={};
  for(const metric of metrics){
    if(!a.signatures[metric]||JSON.stringify(a.signatures[metric])!==JSON.stringify(b.signatures[metric]))continue;
    const x=metricValue(a,metric),y=metricValue(b,metric);
    if(Number.isFinite(x)&&Number.isFinite(y))delta[metricDefinitions[metric][0]]=metric==="overall_pass_rate"?`${((y-x)*100).toFixed(2)} pp`:display(y-x);
  }
  return delta;
}

function selectRound(branch, round, expand=false){
  state.focusBranch=branch;state.round=round;state.node=`round:${branch}:${round}`;
  if(state.graphMode==="Decision evidence"&&round)state.node=`decision:${branch}:${round}`;
  if(expand&&state.graphMode==="Round overview"){
    state.graphMode="Candidate lineage";state.expanded.add(`${branch}:${round}`);state.graphFit=true;
  }else if(expand){
    const key=`${branch}:${round}`;
    if(state.expanded.has(key))state.expanded.delete(key);else state.expanded.add(key);
  }
  state.graphReveal=expand?"round":true;
  if(expand)showInspector();
  render();
}
function scrollRound(direction){
  const name=currentBranch(), order=Object.keys(D.branches[name].rounds).map(Number);
  const at=order.indexOf(state.round);const next=order[at+direction];
  if(next!==undefined)selectRound(name,next);
}
function traceLineage(selected){
  const kinds=new Set(["proposed_from","expanded_from","materialized_as"]);
  const marked=new Set(selected?[selected]:[]);
  for(const backwards of [true,false]){
    const queue=selected?[selected]:[], seen=new Set(queue);
    while(queue.length){
      const id=queue.shift();
      for(const e of D.graph.edges){
        const [from,to]=backwards?[e.to,e.from]:[e.from,e.to];
        if(from===id&&kinds.has(e.relation)&&!seen.has(to)){seen.add(to);marked.add(to);queue.push(to);}
      }
    }
  }
  return marked;
}
const lineageRelations = new Set(["proposed_from","expanded_from","materialized_as"]);
const decisionRelations = new Set(["feedback_input","proposal_output","materialized_as","duplicate_of"]);
const graphModes = ["Round overview","Candidate lineage","Decision evidence"];
const graphNodes = Object.values(D.graph.nodes);
const graphByRound = new Map();
for (const n of graphNodes) {
  const key = `${n.branch}:${n.round}`;
  if (!graphByRound.has(key)) graphByRound.set(key,[]);
  graphByRound.get(key).push(n);
}
const anchorIds = new Set(D.graph.edges.filter(e=>e.relation==="materialized_as").map(e=>e.to));
const expandedFrom = new Map(D.graph.edges.filter(e=>e.relation==="expanded_from").map(e=>[e.to,e.from]));

function setGraphMode(mode) {
  state.graphMode = mode;
  if(mode!=="Round overview") state.expanded.add(`${currentBranch()}:${state.round}`);
  if(mode==="Decision evidence") state.node=`decision:${currentBranch()}:${state.round}`;
  state.graphFit = true;
  render();
}

function graphModel() {
  const overview=state.graphMode==="Round overview", decision=state.graphMode==="Decision evidence";
  const active=currentBranch(), branches=decision?[active]:activeBranches();
  const all=[...new Set(branches.flatMap(key=>Object.keys(D.branches[key].rounds).map(Number)))].sort((a,b)=>a-b);
  const numbers=decision ? all.filter(n=>n===state.round||n===all[all.indexOf(state.round)-1]) :
    all.filter(n=>overview||!state.nearby||Math.abs(n-state.round)<=2);
  const columns=[], starts=new Map(), bands=[], shown=new Set(), aliases=new Map();
  const sharedBaseline=!decision&&branches.length>1&&D.shared.length>0&&numbers.includes(0);
  for(const round of numbers) {
    starts.set(round,columns.length);
    const expanded=!overview&&branches.some(k=>round>0&&state.expanded.has(`${k}:${round}`));
    const labels=decision&&round===state.round ? ["Decision","Attempts",originLabel] :
      expanded ? ["Round / proposals",originLabel,"Candidates"] : [""];
    for(const label of labels) columns.push({round,label});
  }
  const band=(label)=>({label,slots:columns.map(()=>[])});
  function add(lane,id,label,branch,stage=0,sub="") {
    const node=D.graph.nodes[id];
    if(!node||shown.has(id)||!starts.has(node.round))return;
    const slot=starts.get(node.round)+stage;
    if(columns[slot]?.round!==node.round)return;
    lane.slots[slot].push({id,label,sub,slot,branch});shown.add(id);
  }
  const text={
    proposal:n=>`${n.state==="rejected"?"Rejected":"Proposal"} · ${short(n.event.candidate_id)}`,
    candidate:n=>`${anchorIds.has(n.id)?(directMode?"Direct":"Anchor"):n.state==="COMPLETED"?"Measured":n.state} · ${short(n.candidate)}`
  };
  if(sharedBaseline&&overview){
    const baseline=band("Shared baseline");
    const id=`round:${active}:0`, r=D.branches[active].rounds[0];
    if(r){
      add(baseline,id,"Round 0 · Shared",active,0,`${r.valid} valid / ${r.attempted} attempted`);
      for(const key of branches)aliases.set(`round:${key}:0`,id);
    }
    bands.push(baseline);
  }
  for(const key of branches){
    const lane=band(policy(key)), data=D.branches[key];
    for(const number of numbers){
      const r=data.rounds[number];
      if(!r)continue;
      const nodes=graphByRound.get(`${key}:${number}`)||[];
      const roundId=`round:${key}:${number}`;
      if(decision){
        if(number!==state.round) {
          add(lane,roundId,`Round ${number} · F0`,key,0,"Recorded feedback source");
          continue;
        }
        if(!number){add(lane,roundId,"Round 0",key,0,"Baseline measurements");continue;}
        add(lane,`decision:${key}:${number}`,"Policy decision",key,0,`${r.anchors} ${originLabel.toLowerCase()} · ${r.planned} planned`);
        for(const node of nodes.filter(n=>n.kind==="proposal"))
          add(lane,node.id,text.proposal(node),key,1,node.event.reason?.slice(0,23)||node.state);
        for(const node of nodes.filter(n=>anchorIds.has(n.id)))
          add(lane,node.id,text.candidate(node),key,2,node.state);
        continue;
      }
      if(!(sharedBaseline&&overview&&number===0))add(lane,roundId,`Round ${number} · ${policy(key)}`,key,0,
        `${r.valid} valid / ${r.attempted} attempted`);
      if(overview||!state.expanded.has(`${key}:${number}`))continue;
      if(!number&&key!==branches[0]&&state.expanded.has(`${branches[0]}:0`))continue;
      if(number) {
        if(state.showAllEdges)add(lane,`decision:${key}:${number}`,"Policy decision",key,0,`${r.anchors} ${originLabel.toLowerCase()}`);
        for(const n of nodes.filter(n=>n.kind==="proposal"&&(n.state==="accepted"||state.rejects||state.showAllEdges))){
          if(state.outcome!=="all"&&state.outcome!==n.state)continue;
          add(lane,n.id,text.proposal(n),key,0,n.event.reason?.slice(0,23)||n.state);
        }
      }
      const candidates=number?nodes.filter(n=>n.kind==="candidate") :
        [...nodes.filter(n=>n.kind==="candidate"),...(graphByRound.get("shared:0")||[])];
      candidates.sort((a,b)=>(expandedFrom.get(a.id)||a.id).localeCompare(expandedFrom.get(b.id)||b.id)||a.id.localeCompare(b.id));
      for(const n of candidates){
        const expanded=expandedFrom.has(n.id);
        if(state.origin==="anchor"&&!anchorIds.has(n.id)||state.origin==="expansion"&&!expanded)continue;
        if(state.outcome!=="all"&&n.state!==state.outcome)continue;
        add(lane,n.id,text.candidate(n),key,number?(anchorIds.has(n.id)?1:2):0,n.state);
      }
      if(number===Math.max(...Object.keys(data.rounds).map(Number))){
        add(lane,`stop:${key}`,"Search stop",key,0,data.stop.stop_reason);
        add(lane,`confirmation:${key}`,"Confirmation",key,0,data.final.status);
      }
    }
    if(lane.slots.some(list=>list.length))bands.push(lane);
  }
  const edges=[], continuations=[];
  const selected=D.graph.edges.find(e=>e.id===state.node);
  const marked=traceLineage(selected?.from||state.node);
  if(selected)for(const id of traceLineage(selected.to))marked.add(id);
  for(const edge of D.graph.edges){
    const relation=edge.relation;
    if(overview ? relation!=="round_next" : decision ? !decisionRelations.has(relation) :
       !lineageRelations.has(relation)&&!state.showAllEdges)continue;
    if(state.axis&&!overview&&!decision&& !Object.hasOwn(edge.changes||{},state.axis))continue;
    const a=D.graph.nodes[edge.from], b=D.graph.nodes[edge.to];
    if(a.branch!=="shared"&&!branches.includes(a.branch)||b.branch!=="shared"&&!branches.includes(b.branch))continue;
    if(decision && b.round!==state.round && relation!=="duplicate_of")continue;
    const viewFrom=aliases.get(edge.from)||edge.from, viewTo=aliases.get(edge.to)||edge.to;
    const presented={...edge,viewFrom,viewTo,hot:state.lineage&&marked.has(edge.from)&&marked.has(edge.to)};
    if(shown.has(viewFrom)&&shown.has(viewTo))edges.push(presented);
    else if(!overview&&(shown.has(viewFrom)||shown.has(viewTo))){
      const visible=shown.has(viewFrom)?viewFrom:viewTo, other=visible===viewFrom?edge.to:edge.from;
      continuations.push({edge:presented,visible,other});
    }
  }
  const unknown=decision||!overview ? [...shown].filter(id=>D.graph.nodes[id].kind==="proposal"&&
    !D.graph.edges.some(e=>e.to===id&&e.relation==="proposed_from")).length : 0;
  return {columns,bands,edges,continuations,unknown,numbers,branches};
}

function graphAction(node,label,callback) {
  node.setAttribute("role","button");node.setAttribute("tabindex","0");node.setAttribute("aria-label",label);
  node.addEventListener("click",callback);
  node.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();callback();}});
  return node;
}

function graphNodeJump(id) {
  const n=D.graph.nodes[id];
  if(!n)return;
  state.focusBranch=n.branch==="shared"?currentBranch():n.branch;
  state.round=n.round??state.round;
  state.node=id;
  if(n.candidate)state.candidate=n.candidate;
  if(n.kind==="proposal"&&n.state==="rejected")state.rejects=true;
  if(state.graphMode==="Decision evidence"&&n.kind==="candidate")state.graphMode="Candidate lineage";
  state.expanded.add(`${state.focusBranch}:${state.round}`);
  state.graphReveal=true;
  showInspector();
  render();
}

function graphEdgeSelect(edge) {
  state.node=edge.id;
  const n=D.graph.nodes[edge.to];
  if(n.branch!=="shared")state.focusBranch=n.branch;
  showInspector();
  render();
}

function graph(){
  const active=currentBranch(), data=D.branches[active], order=Object.keys(data.rounds).map(Number);
  const overview=state.graphMode==="Round overview", decision=state.graphMode==="Decision evidence";
  const model=graphModel(), layout=layoutGraph(model.columns,model.bands,model.edges);
  const audit=graphGeometry(layout);
  const ranking=D.protocol.goal.weighted_ranking?"Archived weighted score":"Archived objectives";
  const contents=heading("Round-to-Round Graph",`Recorded transitions and decision evidence · ${ranking}`);
  const expandedKeys=model.branches.flatMap(key=>model.numbers.filter(n=>D.branches[key].rounds[n]).map(n=>`${key}:${n}`));
  const allExpanded=expandedKeys.length>0&&expandedKeys.every(key=>state.expanded.has(key));
  contents.push(toolbar(...graphModes.map(mode=>button(mode,()=>setGraphMode(mode),state.graphMode===mode))));
  const advanced=toolbar(
    button("Show rejected",()=>{state.rejects=!state.rejects;render();},state.rejects),
    button("Show all edges",()=>{state.showAllEdges=!state.showAllEdges;render();},state.showAllEdges),
    button(allExpanded?"Collapse visible rounds":"Expand visible rounds",()=>{
      for(const key of expandedKeys)if(allExpanded)state.expanded.delete(key);else state.expanded.add(key);
      state.graphReveal="round";render();
    }),
    select("Origin",[["all","All"],["anchor",originLabel],...(directMode?[]:[["expansion","Expansion"]])],state.origin,v=>{state.origin=v;render();}),
    select("State",[["all","All"],["COMPLETED","Completed"],["FAILED","Failed"],["rejected","Rejected"]],state.outcome,v=>{state.outcome=v;state.rejects||=v==="rejected";render();}),
    select("Changed axis",[["","All"],...Object.keys(D.protocol.matrix).map(k=>[k,k])],state.axis,v=>{state.axis=v;render();}));
  advanced.classList.add("graph-filters");
  contents.push(toolbar(button("Previous",()=>scrollRound(-1)),button("Next",()=>scrollRound(1)),
    select("Round",order.map(r=>[r,`Round ${r}`]),String(state.round),v=>selectRound(active,Number(v))),
    ...(!overview&&!decision?[button("Expand / collapse",()=>selectRound(active,state.round,true),state.expanded.has(`${active}:${state.round}`)),
      button("±2 rounds",()=>{state.nearby=!state.nearby;state.graphFit=true;render();},state.nearby),
      button("Focus lineage",()=>{state.lineage=!state.lineage;render();},state.lineage),
      button("Filters",()=>{state.advanced=!state.advanced;render();},state.advanced)]:[]),
    button("−",()=>zoomGraph(1/1.2)),button("+",()=>zoomGraph(1.2)),
    button("Fit window",()=>fitGraph(false)),button("Fit selected",()=>fitGraph(true)),
    button("Reset",()=>{setGraphZoom(1);const holder=document.getElementById("graph-scroll");holder.scrollTo(0,0);}),
    button(state.graphOnly?"Exit fullscreen":"Fullscreen",()=>toggleGraphOnly())));
  if(!overview&&!decision&&state.advanced)contents.push(advanced);
  const panel=svg("svg",{role:"group","aria-label":"Round graph"});
  const defs=svg("defs",{});
  for(const [id,fill] of [["route-arrow","#628496"],["focus-arrow","#65dfcf"]]){
    const arrow=svg("marker",{id,viewBox:"0 0 8 8",refX:7,refY:4,markerWidth:7,markerHeight:7,orient:"auto"});
    arrow.append(svg("path",{d:"M0 0 L8 4 L0 8 Z",fill}));defs.append(arrow);
  }
  panel.append(defs);
  for(const label of layout.labels)panel.append(svg("text",{x:16,y:label.y,class:"lane-label"},label.text));
  model.columns.forEach((col,i)=>{
    if(i===0||model.columns[i-1].round!==col.round)panel.append(svg("text",{x:layout.starts[i],y:20,class:"column-label"},`ROUND ${col.round}`));
    if(col.label)panel.append(svg("text",{x:layout.starts[i],y:36,class:"column-label"},col.label));
  });
  const routed=layout.routes.slice().sort((a,b)=>Number(a.edge.hot||a.edge.id===state.node)-Number(b.edge.hot||b.edge.id===state.node));
  for(const {edge,points} of routed){
    const d=points.map(([x,y],i)=>`${i?"L":"M"}${x} ${y}`).join(" ");
    const hot=edge.hot||edge.id===state.node;
    const hit=svg("path",{d,class:"link hit","data-edge-id":edge.id});
    if(hot)panel.append(svg("path",{d,class:"route-halo"}));
    panel.append(svg("path",{d,class:`link${hot?" hot":state.lineage?" dim":""}`,"marker-end":`url(#${hot?"focus-arrow":"route-arrow"})`}),
      graphAction(hit,`${edge.relation} ${edge.from} to ${edge.to}`,()=>graphEdgeSelect(edge)));
  }
  for(const box of layout.boxes.values()){
    const n=D.graph.nodes[box.id];
    const colour=box.branch==="llm_guided_search"?"llm":box.branch==="heuristic_local_search"?"basic":"other";
    const group=svg("g",{class:`${colour}${n.state==="rejected"?" rejected":""}`,"data-node-id":box.id});
    const selected=state.node===box.id||(n.kind==="round"&&n.round===state.round&&box.branch===active);
    group.append(svg("rect",{x:box.x,y:box.y,width:box.width,height:box.height,class:`node${selected?" selected":""}`}),
      svg("text",{x:box.x+9,y:box.y+16},box.label.slice(0,24)),svg("text",{x:box.x+9,y:box.y+31,class:"node-sub"},box.sub.slice(0,27)));
    panel.append(graphAction(group,box.label,()=>{
      state.focusBranch=box.branch;
      if(decision&&n.kind==="round"){state.node=n.id;showInspector();render();return;}
      if(n.kind==="round"){selectRound(box.branch,n.round,true);return;}
      graphNodeJump(n.id);
    }));
  }
  const byNode=new Map();
  model.continuations.forEach(item=>{
    if(!byNode.has(item.visible))byNode.set(item.visible,[]);
    byNode.get(item.visible).push(item);
  });
  for(const [id,list] of byNode){
    const p=layout.boxes.get(id);
    const item=list.find(r=>D.graph.nodes[r.other].round<D.graph.nodes[id].round)||list[0];
    const label=D.graph.nodes[item.other].round<D.graph.nodes[id].round?"Jump to older parent":"Open linked record";
    const mark=svg("g",{class:"continuation"});
    mark.append(svg("rect",{x:p.x+p.width-26,y:p.y-10,width:28,height:19,rx:4}),
      svg("text",{x:p.x+p.width-22,y:p.y+4},`↗${list.length}`));
    panel.append(graphAction(mark,label,()=>graphNodeJump(item.other)));
  }
  const holder=scroll(panel,"Interactive search graph","graph");
  holder.id="graph-scroll";holder.tabIndex=0;holder.graphLayout=layout;holder.graphColumns=model.columns;contents.push(holder);
  const verdict=element("p",`${layout.boxes.size} nodes · ${layout.routes.length} routes · ${model.continuations.length} continuations · ${model.unknown} unknown parents · ${audit.nodeOverlaps} box overlaps · ${audit.nodeIntersections} node intersections · ${audit.coincidentSegments} coincident segments`,"status-line graph-audit");
  Object.assign(verdict.dataset,audit); contents.push(verdict);
  const fallback=element("details",null,"graph-fallback");fallback.append(element("summary","Round table, evidence links and export"));
  for(const k of model.branches)fallback.append(table(["Policy","Round","Valid","Attempted","Incumbent"],Object.entries(D.branches[k].rounds)
    .filter(([n])=>model.numbers.includes(Number(n))).map(([n,r])=>[policy(k),button(n,()=>selectRound(k,Number(n),true)),r.valid,r.attempted,short(r.incumbent)])));
  if(!overview)fallback.append(table(["Edge","From","To","Source"],[...model.edges,...model.continuations.map(x=>x.edge)].map(e=>[
    button(e.relation,()=>graphEdgeSelect(e)),button(graphNodeName(D.graph.nodes[e.from]),()=>graphNodeJump(e.from)),
    button(graphNodeName(D.graph.nodes[e.to]),()=>graphNodeJump(e.to)),link(e.source,"Record")])));
  fallback.append(button("Export graph JSON",()=>save("round_graph.json",D.graph)));
  contents.push(fallback);
  return contents;
}

function graphNodeName(n) {
  if(n.candidate||n.event?.candidate_id)return `${n.kind} · ${short(n.candidate||n.event.candidate_id)}`;
  return `${n.kind} · R${n.round}`;
}

const inspectorMedia=matchMedia("(max-width: 999px)");
let graphObserver;

function inspectorVisible() {
  return state.view!=="Replay"&&!state.graphOnly&&(state.inspector??!inspectorMedia.matches);
}

function updateShell() {
  document.body.classList.toggle("graph-only",state.graphOnly);
  document.body.classList.toggle("show-inspector",inspectorVisible());
  document.body.classList.toggle("feedback-view",state.view==="Feedback");
  document.getElementById("inspector-toggle").setAttribute("aria-expanded",String(inspectorVisible()));
}

function showInspector() {
  state.inspector=true;
  updateShell();
}

function toggleGraphOnly() {
  state.graphOnly=!state.graphOnly;
  updateShell();
  render();
}

function sizeGraph(holder) {
  const {width,height}=holder.graphLayout;
  const actualWidth=Math.max(holder.clientWidth-1,Math.ceil(width*state.zoom));
  const actualHeight=Math.max(holder.clientHeight-1,Math.ceil(height*state.zoom));
  const svg=holder.firstElementChild;
  svg.setAttribute("width",actualWidth);
  svg.setAttribute("height",actualHeight);
  svg.setAttribute("viewBox",`0 0 ${actualWidth/state.zoom} ${actualHeight/state.zoom}`);
}

function setGraphZoom(value, point) {
  const holder=document.getElementById("graph-scroll");
  if(!holder)return;
  const [x,y]=point||[holder.clientWidth/2,holder.clientHeight/2];
  const left=(holder.scrollLeft+x)/state.zoom, top=(holder.scrollTop+y)/state.zoom;
  state.zoom=Math.max(0.72,Math.min(2.6,value));
  sizeGraph(holder);
  holder.scrollTo(left*state.zoom-x,top*state.zoom-y);
}

function zoomGraph(factor, point) { setGraphZoom(state.zoom*factor,point); }

function graphSelection(holder) {
  const boxes=holder.graphLayout.boxes;
  return boxes.get(state.node)||boxes.get(`round:${currentBranch()}:${state.round}`)||
    [...boxes.values()].find(b=>D.graph.nodes[b.id].round===state.round);
}

function revealGraph(holder, fullRound=false) {
  const b=graphSelection(holder);
  if(!b)return;
  const p=22;
  const sameRound=fullRound ? [...holder.graphLayout.boxes.values()].filter(box=>
    D.graph.nodes[box.id].round===state.round&&box.branch===currentBranch()) : [b];
  if(!sameRound.length)sameRound.push(b);
  let x=Math.min(...sameRound.map(box=>box.x)),right=Math.max(...sameRound.map(box=>box.x+box.width));
  if((right-x)*state.zoom>holder.clientWidth-2*p){x=b.x;right=b.x+b.width;}
  let left=holder.scrollLeft, top=holder.scrollTop;
  if(x*state.zoom<left+p)left=x*state.zoom-p;
  if(right*state.zoom>left+holder.clientWidth-p)left=right*state.zoom-holder.clientWidth+p;
  if(x<48)left=0;
  if(b.y*state.zoom<top+p)top=b.y*state.zoom-p;
  else if((b.y+b.height)*state.zoom>top+holder.clientHeight-p)top=(b.y+b.height)*state.zoom-holder.clientHeight+p;
  holder.scrollTo(left,top);
}

function fitGraph(selected) {
  const holder=document.getElementById("graph-scroll");
  if(!holder)return;
  const layout=holder.graphLayout;
  const scale=(w,h)=>Math.min((holder.clientWidth-12)/Math.max(1,w),(holder.clientHeight-12)/Math.max(1,h),1.16);
  let zoom=scale(layout.width,layout.height);
  if(selected||zoom<.72){
    const current=graphSelection(holder);
    const relevant=[...layout.boxes.values()].filter(b=>Math.abs(D.graph.nodes[b.id].round-state.round)<=
      (!selected&&state.graphMode==="Round overview"?2:0));
    if(!relevant.length&&current)relevant.push(current);
    if(relevant.length){
      const ids=new Set(relevant.map(b=>b.id));
      const points=layout.routes.filter(r=>ids.has(r.a.id)&&ids.has(r.b.id)).flatMap(r=>r.points);
      const x=Math.min(...relevant.map(b=>b.x),...points.map(p=>p[0]))-28;
      const right=Math.max(...relevant.map(b=>b.x+b.width),...points.map(p=>p[0]))+28;
      const y=Math.min(18,...relevant.map(b=>b.y),...points.map(p=>p[1]))-12;
      const bottom=Math.max(...relevant.map(b=>b.y+b.height),...points.map(p=>p[1]))+24;
      zoom=scale(right-x,bottom-y);
      setGraphZoom(zoom);
      holder.scrollTo(x*state.zoom,y*state.zoom);
      revealGraph(holder);
      return;
    }
  }
  setGraphZoom(zoom);
  holder.scrollTo(0,0);
  if(zoom<.72)revealGraph(holder);
}

function bindGraphViewport(holder) {
  graphObserver=new ResizeObserver(()=>{
    sizeGraph(holder);
    revealGraph(holder);
  });
  graphObserver.observe(holder);
  let drag;
  holder.addEventListener("pointerdown",e=>{
    if(e.button!==0||e.pointerType!=="mouse"||e.target.closest('[role="button"]')||
       e.offsetX>=holder.clientWidth||e.offsetY>=holder.clientHeight)return;
    drag={x:e.clientX,y:e.clientY,left:holder.scrollLeft,top:holder.scrollTop};
    holder.setPointerCapture(e.pointerId);
    holder.classList.add("panning");
  });
  holder.addEventListener("pointermove",e=>{
    if(drag)holder.scrollTo(drag.left+drag.x-e.clientX,drag.top+drag.y-e.clientY);
  });
  holder.addEventListener("lostpointercapture",()=>{drag=null;holder.classList.remove("panning");});
  holder.addEventListener("wheel",e=>{
    if(!e.ctrlKey&&!e.metaKey)return;
    e.preventDefault();
    const box=holder.getBoundingClientRect();
    zoomGraph(Math.exp(-e.deltaY*.003),[e.clientX-box.left,e.clientY-box.top]);
  },{passive:false});
}

inspectorMedia.addEventListener("change",updateShell);
document.getElementById("inspector-toggle").addEventListener("click",()=>{
  state.inspector=!inspectorVisible();updateShell();
});
document.getElementById("inspector-close").addEventListener("click",()=>{
  state.inspector=false;updateShell();
  document.getElementById("inspector-toggle").focus({preventScroll:true});
});
const sizeHandle=document.getElementById("inspector-resize");
let inspectorDrag;
function setInspectorWidth(width) {
  const size=Math.min(500,Math.max(280,width));
  document.body.style.setProperty("--inspector-width",`${size}px`);
  sizeHandle.setAttribute("aria-valuenow",size);
}
sizeHandle.setAttribute("aria-valuemin","280");
sizeHandle.setAttribute("aria-valuemax","500");
sizeHandle.setAttribute("aria-valuenow","306");
sizeHandle.addEventListener("pointerdown",e=>{
  inspectorDrag={x:e.clientX,width:document.getElementById("inspector-shell").offsetWidth};
  sizeHandle.setPointerCapture(e.pointerId);
});
sizeHandle.addEventListener("pointermove",e=>{
  if(inspectorDrag)setInspectorWidth(inspectorDrag.width+inspectorDrag.x-e.clientX);
});
sizeHandle.addEventListener("lostpointercapture",()=>{inspectorDrag=null;});
sizeHandle.addEventListener("keydown",e=>{
  if(e.key!=="ArrowLeft"&&e.key!=="ArrowRight")return;
  e.preventDefault();e.stopPropagation();
  setInspectorWidth(document.getElementById("inspector-shell").offsetWidth+(e.key==="ArrowLeft"?16:-16));
});

function availableWindows() {
  return Object.entries(windows).filter(([key])=>state.branch==="all"||key.startsWith(state.branch+":")||key.startsWith("external:"));
}
function pickWindow(key){
  state.run=key;state.event=null;state.eventFamily="";state.range=null;state.request=null;render();
}
function openRun(run, branch, view="Timeline"){
  const key=`${branch}:${run.id}`;
  if (!windows[key]) {
    windows[key]={run_id:run.id,profile:run.profile,request:run.requests[0]?.id,requests:run.requests,
      lanes:[],series:{},families:{},window_ms:[0,1],manifest:run.source,
      events:run.artifacts["events.jsonl"],archived_attribution:null};
    state.mode="Request overview";
  }
  state.view=view;state.branch=branch;pickWindow(key);
}
function requestEntry(w){
  return w.requests.find(r=>r.id===(state.request || w.request)) || w.requests[0];
}
function matchingWindow(){
  const entries=availableWindows();
  return entries.find(([key])=>key===state.run) || entries[0];
}
function timelineTools(){
  const choices=availableWindows().map(([id,w])=>[id,`${policy(id.split(":")[0])} · ${w.profile} · ${short(w.run_id)}`]);
  const file=element("input");file.type="file";file.accept=".json,application/json";file.setAttribute("aria-label","Open archived timeline window");
  file.addEventListener("change",async ()=>{
    try{
      const w=JSON.parse(await file.files[0].text());
      if(w.schema_version!==1||!w.run_id||!Array.isArray(w.lanes)||!Array.isArray(w.requests))
        throw Error("Invalid timeline window");
      const key=`external:${w.run_id}`;windows[key]=w;pickWindow(key);
    }catch(err){I.replaceChildren(element("p",err.message||"Unable to open window"));}
  });
  return toolbar(select("Run",choices,matchingWindow()?.[0],pickWindow),select("Compare with",[
    ["","No comparison"],...choices.filter(([key])=>key!==matchingWindow()?.[0])],state.secondRun||"",
    key=>{state.secondRun=key;render();}),file);
}
function visibleRange(w){return state.range || w.window_ms;}
function eventEntry(w){
  for(const lane of w.lanes){const at=lane.events.findIndex(e=>e.id===state.event);if(at>=0)return {lane,at,event:lane.events[at]};}
  return null;
}
function selectEvent(event){state.event=event.id;showInspector();render();}
function stepEvent(delta){
  const w=matchingWindow()?.[1], at=w&&eventEntry(w);
  if(!at)return;
  const events=state.eventFamily&&at.lane.name==="GPU kernels" ?
    at.lane.events.filter(e=>e.family===state.eventFamily) : at.lane.events;
  const index=events.indexOf(at.event);
  const event=index<0 ? null : events[index+delta];
  if(event)selectEvent(event);
}
function rangeTools(w){
  const a=element("input"),b=element("input");
  for(const item of [a,b]){item.type="number";item.step="0.001";item.style.width="6rem";}
  const [left,right]=visibleRange(w);a.value=left;b.value=right;
  a.setAttribute("aria-label","Window start milliseconds");b.setAttribute("aria-label","Window end milliseconds");
  const status=element("small","ms · exported window only");
  const setRange=(x,y)=>{
    if(Number.isFinite(x)&&Number.isFinite(y)&&x>=w.window_ms[0]&&y<=w.window_ms[1]&&y>x){state.range=[x,y];render();}
    else status.textContent="Choose an increasing range inside the exported window.";
  };
  const width=right-left;
  return toolbar(a,b,button("Set window",()=>setRange(Number(a.value),Number(b.value))),
    button("Zoom window",()=>setRange(left+width/4,right-width/4)),
    button("Pan left",()=>{const x=Math.max(w.window_ms[0],left-width/2);setRange(x,x+width);}),
    button("Pan right",()=>{const y=Math.min(w.window_ms[1],right+width/2);setRange(y-width,y);}),
    button("Reset window",()=>{state.range=null;render();}),status);
}
function phaseOverview(w, r){
  if(!r?.window)return element("p","Request boundaries are unavailable.","muted");
  const [start,first,end]=r.window;
  const rows=[["Request start",0],["First content chunk",first==null?null:(first-start)/1e6],["Request end",(end-start)/1e6],
    ["Native prefill (duration)",r.timings?.prompt_ms],["Native decode (duration)",r.timings?.predicted_ms]];
  return pane("Request boundaries",table(["Event or phase","Milliseconds"],rows.map(([key,v])=>[key,display(v)])),
    pairs({prompt_tokens:r.input_tokens,output_tokens:r.output_tokens,finish:r.finish,
      startup:"See run manifest and runtime log",warmup:"Separate from request boundaries"}),
    link(r.source,"Archived HTTP output"),element("p","Prefill and decode durations come from server timings. Verify and recovery require native boundaries.","status-line"));
}
function partitionTracks(lanes,left,right) {
  const groups=[];
  for(const lane of lanes){
    const tracks=new Map();
    for(const event of lane.events){
      if(event.start>=right||event.end<left)continue;
      const identity=event.thread ? "Thread "+event.thread :
        [event.queue?"Queue "+event.queue:"",event.stream?"Stream "+event.stream:""].filter(Boolean).join(" · ");
      if(!tracks.has(identity))tracks.set(identity,[]);
      tracks.get(identity).push(event);
    }
    for(const [identity,events] of tracks){
      const rows=[];
      for(const event of events.slice().sort((a,b)=>a.start-b.start||a.end-b.end||a.id.localeCompare(b.id))){
        let row=rows.find(r=>r.end<=event.start);
        if(!row){row={end:0,events:[]};rows.push(row);}
        row.end=event.end;row.events.push(event);
      }
      groups.push({name:lane.name,identity,rows,aligned:lane.aligned});
    }
  }
  return groups;
}
function resourceChart(w, lanes, label, alternative=false){
  const [start,end]=alternative?w.window_ms:visibleRange(w),left=182,width=615;
  const tracks=partitionTracks(lanes,start*1e6,end*1e6);
  const height=tracks.reduce((n,t)=>n+27+t.rows.length*15,24);
  const s=svg("svg",{viewBox:`0 0 812 ${height}`,role:"group","aria-label":"Trace timeline"});
  const x=value=>left+width*(value/1e6-start)/(end-start);
  let y=15;
  for(const track of tracks){
    s.append(svg("text",{x:8,y,class:"timeline-label"},track.name));
    if(track.identity)s.append(svg("text",{x:8,y:y+13,class:"timeline-track"},track.identity.slice(0,28)));
    track.rows.forEach((row,index)=>{
      const ry=y+index*15;
      s.append(svg("line",{x1:left,y1:ry+9,x2:left+width,y2:ry+9,stroke:"#294052"}));
      for(const e of row.events){
        const a=Math.max(left,x(e.start)),b=Math.min(left+width,x(e.end));
        const rect=svg("rect",{x:a,y:ry-2,width:Math.max(e.start===e.end?2:0.5,b-a),height:9,
          fill:e.id===state.event?"#ffd495":track.aligned?"#6bcfce":"#9a9fca",
          "data-event":e.id,"data-track":track.identity,"data-row":index,"data-start":e.start,"data-end":e.end});
        rect.append(svg("title",{},e.name||e.id));
        s.append(alternative?rect:graphAction(rect,e.name||e.id,()=>selectEvent(e)));
      }
    });
    y+=27+track.rows.length*15;
  }
  return pane((alternative?"Comparison · ":"")+label,scroll(s,"Timeline lanes","timeline"),
    element("p",`${start.toFixed(3)}–${end.toFixed(3)} ms, relative to this clock's origin`,"status-line"),
    ...(lanes.some(l=>l.truncated)?[element("p","Displayed event list is bounded. Full exported-window aggregates include all matching events.","status-line")]:[]));
}
function resourceCharts(w, alternative=false){
  const charts=new Map();
  for(const lane of w.lanes){
    const group=lane.aligned ? "Request clock" : `Profiler capture ${lane.capture?.split("/").at(-1)||lane.name}`;
    if(!charts.has(group))charts.set(group,[]);
    charts.get(group).push(lane);
  }
  return charts.size ? Array.from(charts,([group,lanes])=>resourceChart(w,lanes,group,alternative)) :
    [element("p","No interval events were archived for this window. Sampled telemetry may still be available.","muted")];
}
function traceEvents(w){
  const filter = element("select"); filter.setAttribute("aria-label","Event lane");
  for(const lane of w.lanes){const opt=element("option",lane.name);opt.value=lane.name;filter.append(opt);}
  const results=element("div");
  const families=[...new Set(w.lanes.flatMap(l=>l.name==="GPU kernels"?l.events.map(e=>e.family):[]))].sort();
  function show(){
    const lane=w.lanes.find(l=>l.name===filter.value);
    if(!lane)return set(results,element("p","No events in this window.","muted"));
    const events=lane.events.filter(e=>!state.eventFamily||lane.name!=="GPU kernels"||e.family===state.eventFamily);
    const at=events.findIndex(e=>e.id===state.event);
    const start=at<0?0:Math.max(0,at-2),end=at<0?15:at+3;
    set(results,table(["Event","Family","Start ms","Duration µs","Queue"],events.slice(start,end).map(e=>[
      button(e.name||e.id,()=>selectEvent(e),e.id===state.event),e.family,(e.start/1e6).toFixed(3),((e.end-e.start)/1e3).toFixed(2),e.queue||"—"])));
  }
  filter.value=eventEntry(w)?.lane.name||(state.eventFamily?"GPU kernels":w.lanes[0]?.name)||"";
  filter.addEventListener("change",show);show();
  return pane("Event detail",toolbar(filter,select("Kernel family",[["","All"],...families.map(name=>[name,name])],state.eventFamily,
    value=>{state.eventFamily=value;state.event=null;filter.value=value?"GPU kernels":filter.value;show();renderInspector();}),
    button("Previous event",()=>stepEvent(-1)),button("Next event",()=>stepEvent(1)),
    button("Pin event",()=>{state.eventPin=eventEntry(w)?.event;renderInspector();})),results);
}
let playbackTimer, replayStep=0, replaySpeed=1, replayBranch;
function replay(){
  const branch=currentBranch(), data=D.branches[branch], graph=D.graph;
  const rounds=data.trajectory||[];
  if(!rounds.length)return [pane("Decision replay",element("p","No archived rounds for this policy."))];
  if(replayBranch!==branch){replayBranch=branch;replayStep=0;}
  const direct=branch==="llm_guided_search"&&D.protocol.search?.settings?.llm_direct_only;
  const stages=direct?["Measured batch","Feedback summary","LLM proposals","Accepted configurations","Measured result"]:["Measured batch","Feedback summary","Anchor selection","Candidate expansion","Measured result"];
  const initialStages=["Configuration pool","Seed selection","Benchmark","Scoring","Initial winner"];
  const steps=rounds.flatMap((row,index)=>(row.round===0?initialStages:stages).map((_,phase)=>({index,phase})));
  const last=steps.length-1;
  const slider=element("input");
  slider.type="range";slider.min=0;slider.max=last;slider.setAttribute("aria-label","Decision progress");
  const frame=element("div"), status=element("strong"), ticks=toolbar();
  const play=button("▶ Play",()=>playbackTimer?pause():start());
  function pause(){
    clearInterval(playbackTimer);playbackTimer=null;
    play.textContent=replayStep===last?"↻ Replay":"▶ Play";
  }
  function start(){
    pause();
    if(replayStep===last){replayStep=0;draw();}
    play.textContent="Ⅱ Pause";
    playbackTimer=setInterval(()=>{replayStep++;draw();if(replayStep===last)pause();},2000/replaySpeed);
  }
  function seek(i){replayStep=Math.max(0,Math.min(last,i));pause();draw();}
  slider.oninput=()=>seek(Number(slider.value));
  rounds.forEach((r,i)=>ticks.append(button("R"+r.round,()=>seek(steps.findIndex(step=>step.index===i)))));
  const controls=toolbar(play,button("‹ Step",()=>seek(replayStep-1)),button("Step ›",()=>seek(replayStep+1)),
    select("Speed",[.5,1,2,4].map(v=>[v,v+"×"]),replaySpeed,v=>{replaySpeed=Number(v);if(playbackTimer)start();}),status);
  function draw(){
    const {index,phase}=steps[replayStep];
    const result=rounds[index], r=result.round, prev=data.trajectory.find(t=>t.round===r-1);
    slider.value=replayStep;
    status.textContent="R"+(r-1)+" → R"+r+"  /  "+stages[phase];
    Array.from(ticks.children).forEach((b,i)=>b.setAttribute("aria-pressed",i===index));
    const nodes=Object.values(graph.nodes);
    const batch=num=>nodes.filter(n=>n.kind==="candidate"&&n.round===num&&(n.branch===branch||n.branch==="shared"));
    const anchors=nodes.filter(n=>n.kind==="proposal"&&n.branch===branch&&n.round===r&&
      graph.edges.some(e=>e.from===n.id&&e.relation==="materialized_as"));
    const before=batch(r-1),after=batch(r);
    const chart=svg("svg",{viewBox:"0 0 900 292",class:"replay-flow","aria-label":"Archived decision flow"});
    const mint="#65dfcf", violet="#c59aff", muted="#9ab1c3";
    function label(x,y,text,fill=muted){
      chart.append(svg("text",{x,y,fill,"text-anchor":"middle"},text));
    }
    function line(x,y,u,v,color,stage){
      if(phase<stage)return;
      const mid=(x+u)/2;
      chart.append(svg("path",{d:`M${x} ${y} C${mid} ${y} ${mid} ${v} ${u} ${v}`,stroke:color,
        fill:"none","stroke-width":2,pathLength:1,class:phase===stage?"flow-in":""}));
    }
    function dot(x,y,color,tip,radius=7){
      const c=svg("circle",{cx:x,cy:y,r:radius,fill:color,stroke:"#12212c"});
      c.append(svg("title",{},tip));chart.append(c);
    }
    const pos=(i,list)=>151+(i-(list.length-1)/2)*Math.min(23,202/Math.max(1,list.length-1));
    if(r===0){
      status.textContent="R0  /  "+initialStages[phase];
      const seeds=data.rounds[0]?.candidates||[];
      const winner=seeds.indexOf(result.candidate_id);
      const pool=D.matrix.legal_count??D.matrix.recorded_legal_count;
      const gold="#ffd495";
      const cards=element("div",null,"grid2");
      label(91,25,"Legal pool",mint);
      label(267,25,"Initial seeds",mint);
      label(447,25,"Benchmark");
      label(627,25,"Ranking");
      label(803,25,"Round 0",gold);
      chart.append(svg("rect",{x:22,y:118,width:138,height:66,rx:10,fill:"#192e42",stroke:mint}));
      label(91,147,pool?.toLocaleString()??"—",mint);
      label(91,169,"configs");
      line(512,151,562,151,mint,3);
      if(winner>=0)line(692,151,803,151,gold,4);
      seeds.forEach((id,i)=>{
        const y=pos(i,seeds);
        line(160,151,267,y,mint,1);
        line(267,y,382,151,mint,2);
      });
      for(const [x,text,stage] of [[447,"Measure",2],[627,"Score",3]]){
        chart.append(svg("rect",{x:x-65,y:126,width:130,height:50,rx:10,fill:"#192e42",stroke:phase>=stage?violet:"#41566a"}));
        label(x,156,text,phase>=stage?"white":muted);
      }
      if(phase>=1)seeds.forEach((id,i)=>{
        const c=data.candidates[id], p=c.parameters, m=c.metrics;
        const selected=phase===4&&i===winner;
        const y=pos(i,seeds);
        const title=[p.runtime,p.backend,p.quantization].filter(Boolean).join(" / ");
        dot(267,y,selected?gold:mint,title,11);
        label(267,y+5,i+1,"#151e32");
        const card=pane((selected?"★ Selected · ":"")+"Seed "+(i+1)+" · "+title,
          element("p",Object.entries(p).filter(([k])=>!["runtime","backend","quantization"].includes(k))
            .map(([k,v])=>k+"="+v).join(" · "),"muted"));
        if(phase>=2)card.append(element("p",metricsText(m.decode_tps,m.overall_pass_rate)+
          " · TTFT "+display(m.ttft_ms)+" ms · "+display(m.package_j_per_100_tokens)+" J/100 tok","replay-result"));
        card.append(button("Inspect configuration",()=>highlightCandidate(id,branch,"Config Map")));
        cards.append(card);
      });
      if(phase>=1)label(267,280,seeds.length+" seeds",mint);
      if(phase===4&&winner>=0){
        dot(803,151,gold,"Selected seed",16);
        label(803,156,winner+1,"#151e32");
        label(803,202,"Seed "+(winner+1),gold);
      }
      const notes=["Start with the archived legal configuration space.",
        seeds.length+" initial configurations before policy feedback.",
        "Clean timing and task quality · Independent energy measurements",
        "Rank eligible configurations using the archived objective.",
        "Selected through R0 · "+metricsText(result.tps,result.pass_rate)+" · Score "+(result.weighted_score?.toFixed(3)??"—")];
      set(frame,chart,element("p",notes[phase],"replay-result"),cards);
      return;
    }
    label(85,25,"Round "+(r-1),mint);label(304,25,"Evidence");label(468,25,policy(branch)+" policy");
    label(634,25,direct?"LLM picks":"Anchors",violet);label(813,25,"Round "+r);
    before.forEach((n,i)=>line(85,pos(i,before),238,151,mint,1));
    line(370,151,405,151,mint,2);
    const cards=element("div",null,"grid2");
    anchors.forEach((n,i)=>{
      const y=151+(i-(anchors.length-1)/2)*Math.min(102,208/Math.max(1,anchors.length-1));
      const parent=graph.edges.find(e=>e.to===n.id&&e.relation==="proposed_from");
      const target=graph.edges.find(e=>e.from===n.id&&e.relation==="materialized_as").to;
      const children=graph.edges.filter(e=>e.from===target&&e.relation==="expanded_from").map(e=>e.to);
      line(531,151,634,y,violet,2);
      after.forEach((c,j)=>{if(c.id===target||children.includes(c.id))line(634,y,813,pos(j,after),c.id===target?violet:"#748cb2",3);});
      if(phase<2)return;
      dot(634,y,violet,(direct?"Proposal ":"Anchor ")+(i+1),anchors.length>7?11:13);label(634,y+5,i+1,"#151e32");
      const changes=Object.entries(parent?.changes||{}).map(([k,v])=>k+"  "+v.join(" → ")).join(" · ");
      const p=graph.nodes[parent?.from], config=candidate(p?.candidate,branch)?.parameters;
      const targetConfig=candidate(graph.nodes[target]?.candidate,branch)?.parameters;
      const title="LLM "+(i+1)+" · "+[targetConfig?.runtime,targetConfig?.backend,targetConfig?.quantization].filter(Boolean).join(" / ");
      const card=pane(direct?title:"Anchor "+(i+1)+(phase>=3?" · "+children.length+" expansions":""),
        element("strong",changes||"No archived delta"),element("p",config?"Parent R"+p.round+" · "+Object.entries(config).map(([k,v])=>k+"="+v).join(" · "):"Parent unavailable","muted"),
        element("div",n.event?.rationale||"No archived rationale."));
      if(phase===4){
        const m=candidate(graph.nodes[target]?.candidate,branch)?.metrics;
        card.append(element("p",metricsText(m?.decode_tps,m?.overall_pass_rate),"replay-result"));
      }
      card.append(button("Inspect decision",()=>{state.view="Feedback";state.graphMode="Decision evidence";graphNodeJump(n.id);}));
      cards.append(card);
    });
    function metricsText(tps,pass){
      return (tps==null?"—":tps.toFixed(2))+" TPS  ·  "+(pass==null?"—":(100*pass).toFixed(1)+"%")+" pass";
    }
    function batchDots(list,x,winner){
      list.forEach((n,i)=>{
        const c=candidate(n.candidate,branch);
        dot(x,pos(i,list),winner===n.candidate?"#ffd495":mint,Object.entries(c?.parameters||{}).map(([k,v])=>k+"="+v).join(" · "));
      });
    }
    batchDots(before,85,prev?.candidate_id);
    if(phase>=3)batchDots(after,813,phase===4?result.candidate_id:null);
    for(const [x,title,stage] of [[304,"F0 + history",1],[468,branch==="llm_guided_search"?"LLM Advisor":"Local search",2]]){
      chart.append(svg("rect",{x:x-65,y:126,width:130,height:50,rx:10,fill:"#192e42",stroke:phase>=stage?violet:"#41566a"}));
      label(x,156,title,phase>=stage?"white":muted);
    }
    label(85,280,before.length+" measured");if(phase>=3)label(813,280,after.length+" candidates");
    const best=phase===4?result:prev;
    set(frame,chart,element("p","Selected through R"+best?.round+"   ·   "+metricsText(best?.tps,best?.pass_rate)+
      "   ·   Score "+(best?.weighted_score?.toFixed(3)??"—")+"   ·   "+(best?.evaluated??"—")+" evaluated","replay-result"),cards);
  }
  draw();
  return [pane(policy(branch)+" · Decision replay",controls,slider,ticks,frame,
    element("small","Stage playback, not wall time. Gold marks the selected configuration when present in the batch. Purple links identify direct proposals."))];
}

function timeline(){
  const content=heading("Execution Replay","Archived requests, bounded events and source records");
  content.push(button("▶ Decision replay",()=>{state.view="Replay";render();}),timelineTools());
  const item=matchingWindow();
  if(!item)return [...content,element("p","No representative intervals are available for this archive.","muted")];
  const [,w]=item;
  const modes=["Request overview","Resource timeline","Dynamic event detail","Dependency navigator"];
  content.push(toolbar(select("Mode",modes.map(x=>[x,x]),state.mode,value=>{state.mode=value;render();}),
    select("Request",w.requests.map(x=>[x.id,x.id]),state.request||w.request,value=>{state.request=value;render();}),
    button("Export visible evidence",()=>save(`${w.run_id}-events.json`,boundedWindow(w)))));
  const req=requestEntry(w);
  if(state.mode==="Request overview")content.push(phaseOverview(w,req));
  else if(state.mode==="Dependency navigator"){
    const selected=eventEntry(w);
    const correlation=selected?.event.correlation;
    const correlated=req?.id===w.request&&selected?.lane.capture&&correlation&&correlation!=="0" ?
      w.lanes.filter(l=>l!==selected.lane&&l.capture===selected.lane.capture)
        .flatMap(l=>l.events.filter(e=>e.correlation===correlation).map(e=>[l,e])) : [];
    content.push(pane("Evidence chain",pairs({run:w.run_id,profile:w.profile,request:req?.id,
      event:selected?.event.id, token_link:"Unavailable",stage_link:"Only captured boundaries"}),
      link(w.manifest,"Run manifest"),link(w.events,"Raw request events"),
      ...w.lanes.map(l=>link(l.source,`${l.name} raw trace`)),
      ...(correlated.length?[table(["Capture lane","Event","Raw artifact"],correlated.map(([lane,e])=>[
        lane.name,button(e.name||e.id,()=>selectEvent(e)),link(e.source,`CSV row ${e.line}`)]))]:
        [element("p","Select an event to look for recorded correlation IDs in other lanes of the same capture.","status-line")])));
  }else if(req?.id!==w.request){
    content.push(element("p","The exported interval belongs to a different request. Export the selected request to inspect its trace.","status-line"));
  }else if(state.mode==="Dynamic event detail")content.push(traceEvents(w));
  else content.push(rangeTools(w),...resourceCharts(w),...seriesChart(w,visibleRange(w)));
  if(state.secondRun&&windows[state.secondRun]&&windows[state.secondRun]!==w)content.push(...resourceCharts(windows[state.secondRun],true));
  return content;
}
function boundedWindow(w){
  if(!state.range)return w;
  const [start,end]=visibleRange(w);
  return {...w,window_ms:[start,end],overlap:null,capture_overlaps:[],families:{},lanes:w.lanes.map(l=>({...l,
    stats:l.truncated ? null : stats(l.events,start*1e6,end*1e6,l.name==="CPU samples"),
    events:l.events.filter(e=>e.start<end*1e6&&(e.end>start*1e6||(e.end===e.start&&e.start===start*1e6)))}))};
}
function stats(events,start,end,pointSamples=false){
  if(pointSamples)return {count:events.filter(e=>e.start>=start&&e.start<end).length};
  const spans=events.filter(e=>e.start<end&&e.end>start).map(e=>[Math.max(e.start,start),Math.min(e.end,end)]).sort((a,b)=>a[0]-b[0]);
  let sum=0,union=0,prior=start;
  for(const [a,b] of spans){sum+=b-a;union+=Math.max(0,b-Math.max(a,prior));prior=Math.max(prior,b);}
  return {count:spans.length,duration_sum_ms:sum/1e6,union_ms:union/1e6};
}
function seriesChart(w,range=null){
  const content=[];
  for(const [name,samples] of Object.entries(w.series)){
    const series=range?samples.filter(s=>s.time>=range[0]*1e6&&s.time<range[1]*1e6):samples;
    if(!series.length)continue;
    const lo=Math.min(...series.map(s=>s.value)),hi=Math.max(...series.map(s=>s.value));
    const first=series[0].time,last=series.at(-1).time;
    const chart=svg("svg",{viewBox:"0 0 600 100",role:"img","aria-label":name+" archived telemetry"});
    chart.append(svg("path",{d:"M42 10 V80 H590",stroke:"#5e7a87",fill:"none"}),
      svg("text",{x:1,y:18},display(hi)),svg("text",{x:1,y:80},display(lo)));
    const coordinates=series.map(s=>[43+544*(last===first?.5:(s.time-first)/(last-first)),13+62*(hi===lo?.5:(hi-s.value)/(hi-lo))]);
    chart.append(svg("polyline",{stroke:"#65dfcf","stroke-width":2,fill:"none",points:coordinates.map(p=>p.join(",")).join(" ")}));
    series.forEach((item,i)=>{const [x,y]=coordinates[i],dot=svg("circle",{cx:x,cy:y,r:2,fill:"#65dfcf"});
      dot.append(svg("title",{},`${item.value} ${item.unit} at ${(item.time/1e6).toFixed(2)} ms`));chart.append(dot);});
    content.push(pane(name,chart,element("small",`${series[0].domain} · ${series[0].unit} · ${series.length} archived samples`),
      link(series[0].source,"Raw samples")));
  }
  return content;
}

function sustainedEvidence(){
  const reports=activeBranches().flatMap(branch=>(D.sustained[branch]||[]).map(report=>[branch,report]));
  if(!reports.length)return pane("10-minute stability",element("p","No completed sustained run is archived for the selected policies.","status-line"));
  return pane("10-minute stability",...reports.map(([branch,report])=>pane(policy(branch),
    toolbar(link(report.manifest,"Run manifest"),link(report.source,"Window summary")),
    scroll(table(["Elapsed (s)","Requests","Output tokens","Completion TPS","Decode TPOT (ms/token)","TPOT tokens"],
      report.windows.map(w=>[`${w.start_s}–${w.end_s}`,w.requests,display(w.output_tokens),display(w.completion_tps),
        display(w.tpot_ms),w.tpot_output_tokens])),"Sustained speed windows"),
    scroll(table(["Elapsed (s)","Telemetry","Mean","Range","Samples"],report.windows.flatMap(w=>w.telemetry.map(item=>[
      `${w.start_s}–${w.end_s}`,item.metric,`${display(item.mean)} ${item.unit}`,`${display(item.min)}–${display(item.max)}`,item.samples
    ]))),"Sustained telemetry"),
    element("p","Requests are assigned by completion time. Decode TPOT includes requests with matching native and reported token counts.","status-line"))));
}

function captureEvidence(w){
  const branch = matchingWindow()?.[0].split(":")[0];
  const arm = D.branches[branch];
  const candidate = arm?.runs[w.run_id];
  const config = candidate && arm.candidates[candidate.candidate];
  const request = requestEntry(w);
  const content = [pane("Run scope",pairs({
    Profile:w.profile, Configuration:config ? describe(config.id,branch) : null,
    Requested_GPU_layers:config?.parameters.gpu_layers, Effective_GPU_layers:candidate?.runtime?.offloaded_layers,
    Input_tokens:request?.input_tokens, Actual_output_tokens:request?.output_tokens,
    Prefill_ms:request?.timings?.prompt_ms, Decode_ms:request?.timings?.predicted_ms,
    Native_TPOT_ms:request?.timings?.predicted_per_token_ms
  }),link(w.manifest,"Run manifest"))];
  for(const capture of w.dispatches||[]){
    const requestScope=state.resourceScope==="request";
    const report=requestScope ? (request?.id===w.request?capture.request:null) : capture.capture;
    content.push(pane("Kernel families",
      ...(report?[scroll(table(["Family","Dispatches","Sum ms","P10 µs","P50 µs","P90 µs","P99 µs","ms/output token"],
        Object.entries(report.families).map(([name,row])=>[name,row.count,display(row.duration_sum_ns/1e6),
          display(row.duration_us?.p10),display(row.duration_us?.p50??row.median_duration_ns/1e3),
          display(row.duration_us?.p90),display(row.duration_us?.p99),display(row.ms_per_output_token)])),
        "Dispatch duration quantiles"),
        element("p",`${report.scope} · ${report.dispatch_count} dispatches · active union ${display(report.active_union_ms)} ms · ${capture.rejected_rows} rejected rows`,"status-line")]:
        [element("p","Request scope unavailable for this profiler clock.","status-line")]),
      link(capture.source,"Raw dispatch CSV")));
  }
  const memory=w.process?.memory||[], perf=w.process?.perf||[];
  content.push(pane("CPU counters and process memory",
    ...(perf.length?perf.map(attachment=>pane(attachment.scope,
      pairs({Server_PID:attachment.pid, Perf_exit_codes:attachment.exit_codes}),
      ...(attachment.interval_summary?[pairs(attachment.interval_summary)]:[]),
      table(["Event","Value","Unit","% running","Reason"],attachment.counters.map(row=>
        [row.counter,display(row.value),row.unit,display(row.running_pct),row.reason])),
      link(attachment.source,"Raw perf stat"),link(attachment.receipt,"Collector receipt"))):
      [element("p","CPU counters unavailable for this run.","status-line")]),
    ...(memory.length?[table(["Domain","Bytes","Scope","Source"],memory.flatMap(row=>Object.keys(row.metrics).length
      ? Object.entries(row.metrics).map(([name,reading])=>[name,reading.bytes,row.scope,link(row.source,reading.procfs)])
      : [[row.reason,null,row.scope,link(row.source,"Raw snapshot")]]))]:
      [element("p","Process RSS/PSS was not recorded in this run.","status-line")])));
  if(w.energy?.length)content.push(pane("Independent package energy",
    table(["Metric","Value","Unit","Domain","Reason"],w.energy.map(row=>
      [row.metric==="package_peak_w"?"Peak within clipped integral":metricDefinitions[row.metric]?.[0]||row.metric,
        display(row.value),row.unit,row.domain,row.reason])),
    link(w.energy[0].artifact,"Power samples"),link(w.energy[0].receipt,"Package sensor receipt")));
  return content;
}

function resources(){
  const content=heading("Resource & Impact","Wall-time unions, workload-normalized aggregates and paired evidence");
  content.push(button("▶ Decision replay",()=>{state.view="Replay";render();}),timelineTools());
  const w=matchingWindow()?.[1],req=w&&requestEntry(w);
  content.push(toolbar(select("Scope",[["window","Selected window"],["request","Archived request"],["capture","Whole trace capture"]],state.resourceScope,v=>{state.resourceScope=v;render();}),
    select("Statistic",[["sum","Duration sum"],["union","Active union"],["token","Sum per output token"]],state.resourceValue,v=>{state.resourceValue=v;render();})));
  if(w){
    if(state.resourceScope==="window")content.push(rangeTools(w));
    let source=[];
    if(state.resourceScope==="capture"){
      source=(w.capture_stats||[]).map(l=>[l.name,l.stats,l.source]);
    }else if(state.resourceScope==="request"&&req?.id===w.request&&w.rocprof_request_alignment){
      source=Object.entries(w.archived_attribution?.rocprof_windows||{}).map(([name,row])=>[name,row.request]);
    }else if(state.resourceScope==="window"&&!state.range){
      source=w.lanes.map(l=>[l.name,l.stats,l.source]);
    }else if(state.resourceScope==="window"){
      const [a,b]=visibleRange(w).map(x=>x*1e6);
      source=w.lanes.filter(l=>!l.truncated).map(l=>[l.name,stats(l.events,a,b,l.name==="CPU samples"),l.source]);
      if(w.lanes.some(l=>l.truncated))content.push(element("p","Capped lanes are excluded from subwindow aggregates. Export a smaller window for exact results.","status-line"));
    }
    const denominator=req?.output_tokens;
    const rows=source.filter(([,data])=>data).map(([name,data,raw])=>{
      let value=state.resourceValue==="union"?data.union_ms:data.duration_sum_ms;
      // The archive preserves request tokens. It does not give token counts within arbitrary subwindows.
      if(state.resourceValue==="token")value=state.resourceScope==="request"&&denominator>0 ? value/denominator:null;
      return [name,data.count,display(value),display(data.duration_sum_ms),display(data.union_ms),raw?link(raw,"Raw capture"):null];
    });
    const scopeNotes={
      capture:"Each file covers its captured process activity, which may include startup and warmup. No verified token denominator covers that capture.",
      request:w.rocprof_request_alignment ? `Denominator: ${denominator??"unavailable"} actual output tokens in the archived request.` :
        "The archive has no verified mapping from the profiler clock to request time. Request-normalized profiler intervals are unavailable.",
      window:"Arbitrary subwindows have no verified token denominator."
    };
    content.push(pane("Measured intervals",table(["Resource","Events",state.resourceValue==="token"?"ms/token":"Selected ms","Sum ms","Union ms","Source"],rows),
      element("p",scopeNotes[state.resourceScope],"status-line"),
      ...(w.archived_attribution?.unlocated?.length?[element("p","Unlocated: "+w.archived_attribution.unlocated.join(", "),"muted")]:[]),
      details("Native counters and draft statistics",w.archived_attribution)));
    if(state.resourceScope==="window"&&!state.range&&Object.keys(w.families).length){
      content.push(pane("Kernel duration and start gaps",
        table(["Family","Events","Sum ms","Union ms","Complete events","Median duration µs","P95 duration µs","Median start gap µs"],
          Object.entries(w.families).map(([name,row])=>[w.lanes.some(l=>l.events.some(e=>e.family===name))?
            button(name,()=>{state.eventFamily=name;state.event=null;state.view="Timeline";state.mode="Dynamic event detail";render();}):name,
            row.count,display(row.duration_sum_ms),display(row.union_ms),row.complete_events,display(row.median_duration_us),
            display(row.p95_duration_us),display(row.median_start_gap_us)])),
        element("p","Only complete events in the exported window contribute to these statistics.","status-line")));
    }
    if(state.resourceScope==="window"&&!state.range&&w.overlap){
      content.push(pane("Clock-aligned activity",table(["Measurement","Value"],[
        ["HIP API and GPU active interval intersection (ms)",display(w.overlap.hip_gpu_union_overlap_ms)],
        ...(w.capture_overlaps||[]).map(row=>[`Capture ${row.capture.split("/").at(-1)} · HIP/GPU intersection (ms)`,display(row.hip_gpu_union_overlap_ms)]),
        ["CPU sample points inside GPU activity",display(w.overlap.cpu_samples_on_active_gpu)],
        ["CPU sample points in window",display(w.overlap.cpu_samples)]
      ]),element("p","CPU perf samples are point observations. The intersection describes concurrent activity in this capture.","status-line")));
    }
    content.push(...captureEvidence(w));
    content.push(...seriesChart(w));
  }
  const axes=Object.keys(D.impact.pairs);const axis=axes.includes(state.impactAxis)?state.impactAxis:axes[0];
  const policyScope=keys=>keys.every(key=>{
    const point=D.impact.endpoints[key];
    return point.shared||activeBranches().includes(point.branch);
  });
  const pairsList=(D.impact.pairs[axis]||[]).filter(row=>policyScope(row.configurations));
  const interactions=(D.impact.interactions[axis]||[]).filter(row=>policyScope(row.configurations));
  content.push(pane("Single-axis impact",...(
    axes.length?[toolbar(select("Axis",axes.map(k=>[k,k]),axis,v=>{state.impactAxis=v;state.impact=null;render();})),
      scroll(table(["Pair","From","To","Pass Δ pp","TPOT Δ","Energy Δ"],pairsList.map(pair=>[
        button(pair.id,()=>{state.impact=pair;renderInspector();}),String(pair.from),String(pair.to),
        display(pair.delta.overall_pass_rate==null?null:pair.delta.overall_pass_rate*100),
        display(pair.delta.tpot_ms),display(pair.delta.package_j_per_100_tokens)])),"Paired evidence")]:[]),
    element("p",pairsList.length?`${pairsList.length} archived comparable pairs.`:"No single-axis pairs are recorded for this view.","status-line"),
    ...(D.impact.unavailable_pairs[axis]?[element("p",`${D.impact.unavailable_pairs[axis]} archived pairs lacked verifiable endpoints or comparable measurements.`,"status-line")]:[]),
    toolbar(...(D.deterministic_impact_report?[link(D.deterministic_impact_report,"Deterministic impact report")]:[]),
      link(D.impact.report,"Archived Advisor report"),link(D.impact.source,"Raw pair evidence"),
      button("Export pair evidence",()=>save("configuration_impact.json",D.impact)))));
  if(interactions.length)content.push(pane("Multi-axis observations",
    element("p","These proposals changed multiple parameters. The decision record shows the combined change.","status-line"),
    scroll(table(["From","To","Changed settings","Source"],interactions.map(row=>[
      ...row.configurations.map(key=>short(D.impact.endpoints[key].candidate)),
      row.changed_axes.join(", "),link(row.decision,"Archived decision")
    ])),"Multi-axis proposals")));
  content.push(sustainedEvidence());
  return content;
}

function impactInspector(pair){
  const paneItems=[];
  paneItems.push(pairs({"Pair":pair.id,"From":pair.from,"To":pair.to}));
  paneItems.push(table(["Metric","Change (to − from)","Unit"],Object.entries(pair.delta).map(([key,value])=>{
    const meta=metricDefinitions[key];
    return [meta?.[0]||key,display(key==="overall_pass_rate"?value*100:value),key==="overall_pass_rate"?"pp":meta?.[1]];
  })));
  pair.configurations.forEach((key,index)=>{
    const point=D.impact.endpoints[key];
    const branch=D.branches[point.branch],row=branch.candidates[point.candidate];
    const title=index===0?"From":"To";
    paneItems.push(pane(title,pairs({"Policy":point.shared?"Shared Round 0":policy(point.branch),"Candidate":point.candidate,
      "TPOT repeat standard deviation (ms/token)":display(pair.repeat_tpot_stdev[index])}),
      toolbar(button("Config map",()=>highlightCandidate(point.candidate,point.branch,"Config Map")),
        link(row.source,"Archived config"),link(row.outcome_source,"Recorded outcome")),
      ...Object.entries(point.run_groups).filter(([,runs])=>runs.length).map(([label,runs])=>
        toolbar(element("span",label),...runs.map(id=>link(branch.runs[id].source,short(id)))))));
  });
  if(Object.keys(pair.stages).length)paneItems.push(table(["Diagnostic evidence","From","To"],
    Object.entries(pair.stages).map(([name,values])=>[metricDefinitions[name]?.[0]||name,...values.map(v=>display(v))])));
  if(pair.unverified_stages.length)paneItems.push(element("p","Legacy post-first-token profiler totals lack a verified clock mapping and are available in the raw evidence.","status-line"));
  return pane("Selected paired evidence",...paneItems,link(D.impact.source,"Original pair file"));
}

function evidence(){
  const content=heading("Evidence & Coverage","Sources, availability and definitions for archived metrics");
  const search=element("input");search.type="search";search.value=state.evidenceSearch;
  search.placeholder="Metric, run or request ID";search.setAttribute("aria-label","Search evidence");
  const result=element("div");
  function update(){
    state.evidenceSearch=search.value;
    const term=search.value.toLowerCase();
    const b=D.branches[currentBranch()],selected=candidate(state.candidate);
    const measured=D.registry.coverage[currentBranch()].measured_candidate_counts;
    const matched=Object.entries(metricDefinitions).filter(([key,meta])=>[key,...meta].some(v=>String(v).toLowerCase().includes(term)));
    const rows=matched.map(([key,m])=>{
      const feature=selected?.diagnostics?.features?.find(x=>x.signal===key);
      const value=metricValue(selected,key)??feature?.median??null;
      const available=value!=null?"Available":key==="hardware_occupancy"||key==="memory_bandwidth"?"Unverified capability":"Not collected or unavailable";
      return [key,m[0],m[1],display(value,key),m[2],selected?available:(measured[key] ? `${measured[key]} candidates` : available),selected?.missing?.[key]||m[3],
        selected&&value!=null?link(key==="process_rss_high_water"?
          selected.process_memory.find(r=>r.values[key]===value)?.source:selected.outcome_source,"Source"):null];
    });
    const runs=Object.entries(b.runs).filter(([id,run])=>term ?
      id.includes(term)||run.profile.includes(term)||run.requests.some(r=>r.id.toLowerCase().includes(term)) :
      selected?.runs.includes(id));
    set(result,scroll(table(["Metric ID","Metric","Unit","Value","Denominator","Status","Definition or reason","Source"],rows),"Metric registry"),
      ...(runs.length?[pane("Run evidence",element("p",`Showing ${Math.min(50,runs.length)} of ${runs.length} matching runs.`),
        scroll(table(["Run","Profile","Repeat","State","Source"],runs.slice(0,50).map(([id,r])=>[
        button(short(id),()=>{state.inspectRun=id;renderInspector();}),r.profile,r.repeat,r.status,link(r.source,"Manifest")])),"Run registry"))]:[]));
  }
  search.addEventListener("input",update);update();
  const collectors=activeBranches().flatMap(branch=>D.registry.coverage[branch].collectors.map(row=>[
    policy(branch),row.collector,row.profile,row.availability,row.receipts.length,row.reason||"—",
    row.simulated?"Simulated":"Archived",link(row.receipts[0]?.source,"Example receipt")]));
  return [...content,toolbar(search,button("Export metric registry",()=>save("evidence_registry.json",D.registry))),result,
    ...(Object.keys(D.matrices||{}).length?[pane("Capability and validation matrices",
      toolbar(...Object.entries(D.matrices).map(([name,source])=>link(source,name))))]:[]),
    pane("Archived collector coverage",collectors.length ?
      scroll(table(["Policy","Collector","Profile","Availability","Runs","Reason","Evidence","Raw receipt"],collectors),"Collector receipts") :
      element("p","No collector receipts are present in this archive.","status-line")),
    ...(D.cold_archive ? [pane("Cold native trace availability",
      scroll(table(["Experiment","Archived files","Availability"],D.cold_archive.rows),"Cold traces"),
      toolbar(link(D.cold_archive.manifest,"Per-file manifest and restore commands"),
        link(D.cold_archive.instructions,"Restoration instructions")))] : []),
    pane("Archive provenance",pairs({protocol_lock_sha256:D.archive_lock_sha256,legal_pool_sha256:D.matrix.legal_pool_sha256,
      shared_verified_seeds:D.shared.length}),link(D.protocol.source,"Pinned experiment"),details("Resolved experiment",D.protocol))];
}

function runInspector(run, branch){
  const wkey=`${branch}:${run.id}`;
  const panel=pane("Run evidence",pairs({Run:run.id,Profile:run.profile,Workload:run.workload,Repeat:run.repeat+1,
    Warmups:run.warmups,State:run.status,Error:run.error??"None recorded",Started:run.started_at,Ended:run.finished_at}),
    link(run.source,"Original manifest"));
  panel.append(button("Open timeline",()=>openRun(run,branch)));
  if(!windows[wkey]?.lanes?.length)panel.append(element("small","This run has no embedded interval slice. Its request overview is available. Export a window for the profiler events."),element("code",
    `bench observatory results/${D.archive} --run ${run.id} --branch ${branch}`));
  panel.append(details("Runtime and effective placement",run.runtime),details("Device and start conditions",{hardware:run.hardware,conditions:run.conditions}));
  if(Object.keys(run.receipts).length)panel.append(table(["Collector","Availability","Reason","Source"],Object.entries(run.receipts).map(([name,receipt])=>
    [name,receipt.availability||"Unknown",receipt.reason||"—",link(receipt.source,"Receipt")])));
  const refs=element("details");refs.append(element("summary","Raw artifacts"));
  for(const [name,url] of Object.entries(run.artifacts))refs.append(set(element("div"),link(url,name)));
  panel.append(refs);
  return panel;
}
function candidateInspector(row, branch){
  const k=D.branches[branch], profileRuns=row.runs.map(id=>k.runs[id]).filter(Boolean);
  const summary=element("div");
  summary.append(element("h2",describe(row.id,branch)),
    pairs({"Candidate":row.id,"State":row.status,"Round":row.round,"Development passes":
      row.quality.passed_count==null?"Unavailable":`${row.quality.passed_count}/${row.quality.eligible_count}`,
      "TPOT (ms/token)":display(metricValue(row,"tpot_ms")),"TTFT (ms)":display(metricValue(row,"ttft_ms")),
      "Package J/100":display(metricValue(row,"package_j_per_100_tokens"))}));
  const diagnostic=profileRuns.find(r=>r.profile==="deep_profile"&&windows[`${branch}:${r.id}`]);
  summary.append(toolbar(button("Config map",()=>highlightCandidate(row.id,branch,"Config Map")),
    button("Round",()=>{state.branch=branch;state.view="Feedback";state.expanded.add(`${branch}:${row.round}`);highlightCandidate(row.id,branch);}),
    button("Evidence",()=>highlightCandidate(row.id,branch,"Evidence")),
    button("Pin",()=>{if(!state.pins.find(item=>item.id===row.id&&item.branch===branch))
      state.pins=[...state.pins.slice(-1),{id:row.id,branch}];render();}),
    ...(diagnostic?[button("Timeline",()=>{state.view="Timeline";state.branch=branch;pickWindow(`${branch}:${diagnostic.id}`);})]:[])));
  summary.append(link(row.source,"Candidate record"),element("span"," · "),link(row.outcome_source,"Verified outcome"),
    details("Exact configuration",row.parameters),details("Measurement scope, uncertainty and quality",{
      metrics:row.metrics,quality:row.quality,missing:row.missing,signatures:row.signatures}));
  summary.append(details("Diagnostics and energy evidence",row.diagnostics));
  if(row.development_scores.length)summary.append(details("Development sample scores",row.development_scores));
  if(profileRuns.length)summary.append(pane("Recorded runs",scroll(table(["Profile","Run","State"],profileRuns.map(r=>[
    r.profile,button(short(r.id),()=>{state.inspectRun=r.id;renderInspector();}),r.status])),"Candidate runs")));
  const recorded=profileRuns.find(r=>r.id===state.inspectRun) || profileRuns.find(r=>r.profile==="deep_profile") || profileRuns[0];
  if(recorded)summary.append(runInspector(recorded,branch));
  return summary;
}
function renderInspector(){
  const branch=currentBranch(), data=D.branches[branch], n=D.graph.nodes[state.node], edge=D.graph.edges.find(e=>e.id===state.node);
  if(state.view==="Feedback"){
    const scoped=n?.branch&&n.branch!=="shared"?n.branch:branch;
    set(I,element("h2","Score & Decision Inspector","decision-heading"),...scoreDecisionInspector(scoped,n,edge));
    return;
  }
  set(I,element("p","Inspector","status-line"));
  if(state.view==="Timeline"){
    const w=matchingWindow()?.[1],item=w&&eventEntry(w);
    if(item){
      const e=item.event;
      I.append(pane("Selected event",pairs({ID:e.id,Request:e.request,Token:e.token,Clock:e.clock,Queue:e.queue,Stream:e.stream,
        Correlation:e.correlation,Start_ms:e.start/1e6,End_ms:e.end/1e6,Source_row:e.line}),link(e.source,"Original event artifact")));
      if(state.eventPin)I.append(pane("Pinned event",pairs({ID:state.eventPin.id,Name:state.eventPin.name}),link(state.eventPin.source,"Original pinned event")));
      return;
    }
    if(w){I.append(pane("Trace receipt",link(w.manifest,"Run manifest"),link(w.events,"Request archive"),details("Window evidence",w.archived_attribution)));return;}
  }
  if(state.view==="Resources"&&state.impact){I.append(impactInspector(state.impact));return;}
  if(state.view==="Evidence"&&state.inspectRun&&data.runs[state.inspectRun]){I.append(runInspector(data.runs[state.inspectRun],branch));return;}
  const row=candidate(state.candidate,branch);
  if(row){I.append(candidateInspector(row,branch));return;}
  if(state.view==="Config Map"&&state.cell){
    const {row:ri,col:ci}=state.cell,m=D.matrix,cell=m.cells[ri][ci];
    I.append(pane("Configuration cell",pairs({ID:cell.id,Legality:cell.legal===null?"Unverified":cell.legal?"Legal":"Unsupported",
      Evidence:cell.reason||"No verified measurements in this policy"}),
      pairs({...D.protocol.fixed,...Object.fromEntries(m.row_axes.map((k,i)=>[k,m.rows[ri][i]])),
        ...Object.fromEntries(m.column_axes.map((k,i)=>[k,m.columns[ci][i]]))})));
    return;
  }
  I.append(element("p","Select a configuration, round, edge or trace event to inspect its source.","inspector-empty"));
}

function comparison(){
  const content=heading("Experiment Comparison","Measured formal cohorts with their original protocols");
  for(const {name,columns,rows,source,details} of D.suite){
    const csv=value=>`"${String(value??"").replaceAll('"','""')}"`;
    const filename=name.toLowerCase().replaceAll(/[^a-z0-9]+/g,"-");
    const visible=rows.map((row,index)=>[
      ...row.map(value=>typeof value==="number"?Number(value.toFixed(6)):value),
      ...(details?[toolbar(...details[index].map(entry=>link(entry.href,entry.label)))]:[])
    ]);
    content.push(pane(name,scroll(table(details?[...columns,"Evidence"]:columns,visible),name),
    toolbar(link(source,"Archived evidence"),button("Export JSON",()=>save(filename+".json",{columns,rows})),
      button("Export CSV",()=>{
        const data=[columns,...rows].map(row=>row.map(csv).join(",")).join("\n");
        const url=URL.createObjectURL(new Blob([data],{type:"text/csv"}));
        const a=element("a");a.href=url;a.download=filename+".csv";a.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
      }))));
  }
  return content;
}
const renderers={Overview:overview,"Config Map":matrix,Feedback:graph,Replay:replay,Timeline:timeline,Resources:resources,
  Comparison:comparison,Evidence:evidence};
function render(jump=false){
  clearInterval(playbackTimer);playbackTimer=null;
  document.body.classList.toggle("replaying",state.view==="Replay");
  const oldGraph=document.getElementById("graph-scroll"),oldGraphLeft=oldGraph?.scrollLeft??state.graphLeft??0;
  const oldGraphTop=oldGraph?.scrollTop??state.graphTop??0;
  if(oldGraph){state.graphLeft=oldGraphLeft;state.graphTop=oldGraphTop;}
  graphObserver?.disconnect();
  updateShell();
  document.getElementById("branch").value=state.branch;
  const nextHash=new URLSearchParams({view:state.view,branch:state.branch,focus:state.focusBranch,round:state.round,graph:state.graphMode});
  if(state.node)nextHash.set("node",state.node);
  if(state.candidate)nextHash.set("candidate",state.candidate);
  history.replaceState(null,"","#"+nextHash.toString());
  document.querySelectorAll("#navigation button").forEach(btn=>btn.setAttribute("aria-current",btn.textContent===state.view?"page":"false"));
  const content=renderers[state.view]();
  if(sources)content.unshift(element("div",sourceLabel(sourcePolicy)+"  ·  "+(directMode?"Direct generation":"Anchor + expansion")+"  ·  Separate experiments, unmatched budgets","source-note"));
  set(W,...content);
  const newGraph=document.getElementById("graph-scroll");
  if(newGraph){
    sizeGraph(newGraph);
    newGraph.scrollTo(oldGraphLeft,oldGraphTop);
    if(state.graphFit){fitGraph(false);state.graphFit=false;}
    if(state.graphReveal){revealGraph(newGraph,state.graphReveal==="round");state.graphReveal=false;}
    bindGraphViewport(newGraph);
  }
  if(jump&&state.view==="Config Map"){
    const button=Array.from(W.querySelectorAll("[data-candidate]")).find(n=>n.dataset.candidate===state.candidate);
    button?.scrollIntoView({block:"nearest",inline:"center"});
  }
  renderInspector();
}
const nav=document.getElementById("navigation");
for(const view of views)nav.append(button(view,()=>{state.view=view;state.graphOnly=false;render();W.focus({preventScroll:true});}));
const branchSelect=document.getElementById("branch");
const choices=sources ? Object.keys(sources).map(id=>[id,sourceLabel(id)]) :
  [["all","Both policies"],...Object.keys(D.branches).map(k=>[k,policy(k)])];
for(const [id,name] of choices){
  const o=element("option",name);o.value=id;branchSelect.append(o);
}
branchSelect.addEventListener("change",()=>{
  if(sources){
    // Reload the same embedded document to reset all archive-bound indexes and selections.
    location.hash=new URLSearchParams({view:state.view,branch:branchSelect.value}).toString();
    return;
  }
  state.branch=branchSelect.value;
  if(state.branch!=="all")state.focusBranch=state.branch;
  const rounds=D.branches[currentBranch()].rounds;
  if(!rounds[state.round])state.round=Number(Object.keys(rounds).at(-1)??0);
  state.node=`${state.graphMode==="Decision evidence"&&state.round?"decision":"round"}:${currentBranch()}:${state.round}`;
  if(state.graphMode!=="Round overview")state.expanded.add(`${currentBranch()}:${state.round}`);
  state.graphReveal=true;state.event=null;state.inspectRun=null;state.impact=null;render();
});
const cohort=document.getElementById("cohort");
if(sources)cohort.closest("label").style.display="none";
const current=element("option",D.archive);current.value="";cohort.append(current);
for(const [name,url] of Object.entries(D.other_archives||{})){const row=element("option",name);row.value=url;cohort.append(row);}
cohort.addEventListener("change",()=>{if(cohort.value)location.href=cohort.value;});
document.getElementById("archive-title").textContent=sources ? D.experiment+" · Independent datasets" : D.experiment;
const scope=document.getElementById("scope");
scope.append(element("p","READ-ONLY ARCHIVE"),pairs({Backend:D.protocol.extra_rows?.length?"Multiple":D.protocol.fixed.backend||"Varies",Context:D.protocol.fixed.context_capacity_tokens||"Recorded per run",
  ...(sources?{"Legal configs":D.matrix.legal_count}:{"Verified shared seeds":D.shared.length}),Ranking:D.protocol.goal.weighted_ranking?"Archived weighted score":"Archived objectives"}));
document.addEventListener("keydown",event=>{
  if(event.key==="Escape"){
    if(state.graphOnly){event.preventDefault();toggleGraphOnly();}
    else if(inspectorMedia.matches&&inspectorVisible()){state.inspector=false;updateShell();}
    return;
  }
  if(event.target.matches("input, select, textarea, button, a"))return;
  if(event.key!=="ArrowLeft"&&event.key!=="ArrowRight")return;
  if(state.view==="Feedback"){event.preventDefault();scrollRound(event.key==="ArrowLeft"?-1:1);}
  else if(state.view==="Timeline"){event.preventDefault();stepEvent(event.key==="ArrowLeft"?-1:1);}
});
render();
