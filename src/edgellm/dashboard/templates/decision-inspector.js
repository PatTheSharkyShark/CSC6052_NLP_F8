const decisionMetrics = [
  ["overall_pass_rate","Pass rate","pp","pass_rate_weight"],
  ["tpot_ms","TPOT","ms/token","tpot_weight"],
  ["ttft_ms","TTFT","ms","ttft_weight"],
  ["package_j_per_100_tokens","Energy","J/100 tokens","energy_weight"]
];

function decisionScore(branch,id,kind,round) {
  const scores=D.decisions[branch]?.scores[id]||[];
  if(kind)return scores.find(item=>item.kind===kind&&item.round===round);
  return scores.at(-1);
}

function scoresForPair(branch,before,after) {
  const left=D.decisions[branch]?.scores[before]||[],right=D.decisions[branch]?.scores[after]||[];
  const common=right.find(r=>r.kind==="feedback"&&left.some(l=>l.kind==="feedback"&&l.round===r.round));
  if(common)return [left.find(l=>l.kind==="feedback"&&l.round===common.round),common];
  return [left.at(-1),right.at(-1)];
}

function sameScoreBasis(a,b) {
  if(!a||!b)return false;
  if(a.kind===b.kind&&a.round===b.round)return true;
  return a.components&&b.components&&decisionMetrics.every(([key])=>a.components[key]?.weight===b.components[key]?.weight);
}

function signed(value,digits=2) {
  return Number.isFinite(value)?(value>0?"+":"")+value.toFixed(digits):"—";
}

function compactMetrics(branch,before,after,leftTitle,rightTitle,beforeScore,afterScore) {
  const a=candidate(before,branch),b=candidate(after,branch);
  const hasBaseline=Boolean(before);
  const scoped=a?.valid&&b?.valid&&a.partition&&a.partition===b.partition;
  const value=(v,key)=>Number.isFinite(v)?key==="overall_pass_rate"?(v*100).toFixed(1)+"%":v.toFixed(2):"—";
  const rows=decisionMetrics.filter(([key])=>key!=="ttft_ms").map(([key,label,unit])=>{
    const left=a?.valid?metricValue(a,key):null,right=b?.valid?metricValue(b,key):null;
    const signature=a?.signatures[key];
    const comparable=scoped&&signature&&JSON.stringify(signature)===JSON.stringify(b.signatures[key]);
    const delta=comparable&&Number.isFinite(left)&&Number.isFinite(right)?
      signed((right-left)*(key==="overall_pass_rate"?100:1))+" "+unit:"—";
    return hasBaseline?[label,value(left,key),value(right,key),delta]:[label,value(right,key)];
  });
  if(beforeScore||afterScore) {
    const delta=sameScoreBasis(beforeScore,afterScore)&&(scoped||before===after)?
      signed(afterScore.total-beforeScore.total)+" pts":"—";
    const total=score=>Number.isFinite(score?.total)?score.total.toFixed(2):"—";
    rows.push(hasBaseline?["Score",total(beforeScore),total(afterScore),delta]:["Score",total(afterScore)]);
  }
  return pane("Measured result",scroll(table(hasBaseline?["Metric",leftTitle,rightTitle,"Change"]:["Metric",rightTitle],rows),"Measured comparison"),
    element("p","Energy in J/100 output tokens. A dash indicates unavailable or incomparable evidence.","decision-note"));
}

function scoreDetail(score,title="Score & weights",comparison=null) {
  const goal=D.protocol.goal, weights=goal.weighted_ranking;
  if(!weights)return pane(title,element("p","This archive did not record weighted scoring.","decision-note"),
    element("p","Archived priorities · "+goal.objectives.map(o=>metricDefinitions[o.metric]?.[0]||o.metric).join(" → "),"decision-note"));
  const basis=score?.components;
  const compare=basis&&comparison?.components&&sameScoreBasis(comparison,score);
  const remapped=basis&&decisionMetrics.some(([key,,,weight])=>Math.abs(basis[key].weight-weights[weight])>1e-8);
  return pane(title,
    element("p",score?`${score.total.toFixed(2)} / 100`:"Total score not archived","decision-total"),
    scroll(table(["Component",remapped?"Weight → effective":"Weight","Points",...(compare?["Δ pts"]:[])],
      decisionMetrics.map(([key,label,,weight])=>{
        const nominal=Math.round(weights[weight]*100)+"%";
        const effective=remapped?nominal+" → "+(basis[key].weight*100).toFixed(1)+"%":nominal;
        const row=[label,effective,basis?basis[key].points.toFixed(2):"—"];
        if(compare)row.push(signed(basis[key].points-comparison.components[key].points));
        return row;
      })),"Score contributions"),
    element("p",basis?"Component points reconstructed from archived weights and metrics and reconciled to the archived total.":
      "Component points require a recorded total and a uniquely verifiable scoring basis.","decision-note"),
    ...(score?[link(score.source,score.kind==="feedback"?`Archived score · decision round ${score.round}`:
      score.kind==="round"?`Archived score · round ${score.round}`:"Archived recommendation score")]:[]));
}

function decisionOrigin(event) {
  switch(event?.source){
    case "llm_guided_search":return "Direct LLM proposal";
    case "heuristic_neighbor":return "Basic · ranked-parent neighbor";
    case "heuristic_restart":return "Basic · seeded restart";
    default:return event?.source||"Origin not recorded";
  }
}

function decisionReason(event) {
  return ({
    already_measured:"Already measured in this policy",
    tested_duplicate_or_unsupported:"Previously tested, duplicate, or unsupported",
    invalid_axis_or_value:"Invalid parameter or value",
    unknown_parent:"Parent not recognized",
    limit:"Proposal limit reached"
  })[event.reason]||event.reason;
}

function decisionLinks(branch,id,source) {
  const entry=candidate(id,branch);
  const arm=D.branches[branch];
  const trace=entry?.runs.map(run=>arm.runs[run]).find(run=>run?.profile==="deep_profile"&&windows[`${branch}:${run.id}`])||
    entry?.runs.map(run=>arm.runs[run]).find(run=>run?.profile==="deep_profile")||arm.runs[entry?.runs[0]];
  return toolbar(
    ...(entry?[button("Config",()=>highlightCandidate(id,branch,"Config Map")),
      ...(trace?[button("Resources",()=>{state.impact=null;openRun(trace,branch,"Resources");})]:[]),
      button("Evidence",()=>{state.inspectRun=null;highlightCandidate(id,branch,"Evidence");})]:[]),
    ...(source?[link(source,"Archived decision")]:[]));
}

function parameterComparison(changes,before) {
  const rows=Object.entries(changes||{}).map(([key,value])=>[
    key.replaceAll("_"," "),before?.parameters[key]??"—",String(value)]);
  return rows.length?scroll(table(["Parameter","Parent","Proposed"],rows),"Proposed parameters"):
    element("p","No parameter changes recorded for this selection.","decision-note");
}

function recordedText(value) {
  if(typeof value==="string")return value;
  if(typeof value==="number"||typeof value==="boolean")return String(value);
  if(Array.isArray(value))return value.map(recordedText).join(" · ");
  if(value&&typeof value==="object")return Object.entries(value).map(([key,item])=>key.replaceAll("_"," ")+": "+recordedText(item)).join(" · ");
  return "";
}

function advisorReply(decision,attempt=null,showProposals=true) {
  const responses=(decision?.requests||[]).flatMap((request,i)=>(request.reply||request.completions?.length)&&
    (attempt===null||attempt===i)?[[i,request.reply,request.completions]]:[]);
  if(!responses.length)return element("p","No matching LLM reply was archived.","decision-note");
  const section=pane("Archived LLM response");
  for(const [number,reply,completions] of responses) {
    const body=element("div");
    body.append(element("h3",`Attempt ${number+1}`));
    const observed=decision.requests[number];
    if(observed.advisor_launch?.exited && observed.advisor_model?.model_id) {
      body.append(element("p",observed.advisor_model.model_id,"decision-note"));
    }
    if(!reply) {
      body.append(element("p","No complete response accepted.","decision-note"),
        details(`Raw generations · attempt ${number+1}`,completions));
      section.append(body);
      continue;
    }
    if(reply.proposals?.some(item=>item.evidence_refs))
      body.append(element("p","Model interpretation. Evidence reference status applies to the cited values only.","decision-note"));
    for(const [label,key] of [["Observations","observations"],["Bottleneck hypotheses","bottleneck_hypotheses"],["Conclusions","conclusions"],["Conclusion","conclusion"],["Uncertainties","uncertainties"],["Expected improvements","expected_improvements"]]){
      const text=recordedText(reply[key]);
      if(text)body.append(element("strong",label),element("p",text,"decision-quote"));
    }
    for(const [index,proposal] of (showProposals?reply.proposals||[]:[]).entries()) {
      body.append(element("p",`Proposal ${index+1} · ${recordedText(proposal.changes)}`,"decision-note"));
      if(proposal.rationale)body.append(element("p",proposal.rationale,"decision-quote"));
      const expected=recordedText(proposal.expected_impact??proposal.expected_improvements??proposal.expected_improvement);
      if(expected)body.append(element("p","Expected improvement · "+expected,"decision-note"));
      if(proposal.validation_focus)body.append(element("p","Validation focus · "+proposal.validation_focus,"decision-note"));
      const event=decision?.proposal_events?.find(item=>item.request_attempt===number&&
        item.parent===proposal.parent&&item.rationale===proposal.rationale);
      if(event?.resolved_evidence?.length)body.append(table(["Resolved evidence","Measured value","Unit","Scope"],
        event.resolved_evidence.map(ref=>[ref.evidence_id,ref.value,ref.unit,ref.scope])));
      else if(proposal.evidence_refs?.length)body.append(table(["Evidence reference","Value","Unit"],
        proposal.evidence_refs.map(ref=>[ref.evidence_id,ref.value,ref.unit])));
    }
    body.append(details(`Original archived response · attempt ${number+1}`,completions??reply));
    section.append(body);
  }
  return section;
}

function proposalFacts(node,branch) {
  const event=node.event;
  const id=event.candidate_id;
  const parent=event.parent_candidate_id||
    (candidate(event.parent,branch)?event.parent:null);
  const round=D.branches[branch].rounds[node.round];
  const attempt=D.decisions[branch].reply_attempts[node.round]?.[Number(node.id.split(":").at(-1))];
  const reply=attempt===undefined?null:round.decision?.requests?.[attempt]?.reply;
  const proposal=reply?.proposals?.find(item=>item.parent===event.parent&&item.rationale===event.rationale&&
    JSON.stringify(item.changes)===JSON.stringify(event.changes));
  return {event,id,parent,round,attempt,reply,proposal};
}

function proposalInspector(node,branch,headingText="Proposal") {
  const {event,id,parent,round,attempt,reply,proposal}=proposalFacts(node,branch);
  const measured=event.accepted||event.reason==="already_measured"?id:null;
  const [before,after]=scoresForPair(branch,parent,measured);
  const llm=event.source==="llm_guided_search";
  const expected=recordedText(proposal?.expected_impact??proposal?.expected_improvements??proposal?.expected_improvement??
    event.expected_improvements??reply?.expected_improvements);
  const reason=event.rationale||
    (event.source==="heuristic_neighbor"?"The archived policy selected an eligible one-parameter neighbor of a ranked parent.":
      event.source==="heuristic_restart"?"The archived policy used its seeded restart to select an untested configuration.":"");
  return [pane(headingText,
    element("p",decisionOrigin(event),"decision-origin"),
    element("p",event.accepted?"Accepted":`Rejected · ${decisionReason(event)||"No reason recorded"}`,"decision-note"),
    ...(parent?[element("p",`Parent ${short(parent)} · Proposed ${short(id)}`,"decision-note")]:[]),
    parameterComparison(event.changes,candidate(parent,branch)),
    ...(reason?[element("strong",llm?"Archived rationale":"Selection rule"),element("p",reason,"decision-quote")]:[]),
    ...(expected?[element("p","Archived expectation · "+expected,"decision-note")]:
      [element("p",llm?"No numerical improvement target was archived.":"No predicted improvement was recorded by the heuristic.","decision-note")]),
    ...(proposal?.validation_focus?[element("p","Validation focus · "+proposal.validation_focus,"decision-note")]:[]),
    ...(event.resolved_evidence?.length?[table(["Resolved evidence","Measured value","Unit","Scope"],
      event.resolved_evidence.map(ref=>[ref.evidence_id,ref.value,ref.unit,ref.scope]))]:
      proposal?.evidence_refs?.length?[table(["Evidence reference","Value","Unit"],proposal.evidence_refs.map(ref=>
      [ref.evidence_id,ref.value,ref.unit]))]:[]),
    ...(event.reason==="already_measured"?[element("p","The result shown is the existing archived measurement.","decision-note")]:[]),
    ...(event.accepted&&measured?[button("Open candidate",()=>{
      state.expanded.add(`${branch}:${node.round}`);highlightCandidate(measured,branch);
    })]:[]),
    decisionLinks(branch,measured,round.source)),
    compactMetrics(branch,parent,measured,"Parent","Actual",before,after),
    scoreDetail(after,"Result score & weights",before),
    ...(llm?[attempt===undefined?element("p","The exact LLM attempt could not be linked to this proposal.","decision-note"):
      advisorReply(round.decision,attempt,false)]:[])];
}

function candidateDecision(node,branch) {
  const id=node.candidate;
  const own=D.graph.edges.filter(e=>e.to===node.id&&
    (node.branch!=="shared"||D.graph.nodes[e.from].branch===branch));
  const direct=own.find(e=>e.relation==="materialized_as");
  if(direct)return proposalInspector(D.graph.nodes[direct.from],branch,directMode?"Accepted proposal":"Accepted anchor");
  const lineage=own.find(e=>e.relation==="expanded_from")||own.find(e=>e.relation==="proposed_from");
  const parent=lineage?D.graph.nodes[lineage.from].candidate:null;
  const round=D.branches[branch].rounds[node.round];
  const changes=lineage?.changes&&Object.fromEntries(Object.entries(lineage.changes).map(([k,v])=>[k,v[1]]));
  const [before,after]=scoresForPair(branch,parent,id);
  const origin=lineage?.relation==="expanded_from"?"Expansion-generated candidate":
    lineage?"Recorded follow-up":node.round===0?(node.branch==="shared"?"Shared baseline candidate":"Baseline candidate"):"Origin not recorded";
  return [pane(`Candidate ${short(id)}`,element("p",origin,"decision-origin"),
    ...(parent?[element("p",`Parent ${short(parent)} · Round ${node.round}`,"decision-note")]:[]),
    ...(changes?[parameterComparison(changes,candidate(parent,branch))]:[]),
    ...(lineage?.relation==="expanded_from"?[element("p","The archive attributes this change to expansion of the anchor.","decision-note"),
      button("Open anchor",()=>graphNodeJump(lineage.from))]:[]),decisionLinks(branch,id,round?.source)),
    compactMetrics(branch,parent,id,"Parent","Actual",before,after),scoreDetail(after,"Result score & weights",before)];
}

function submittedResourceEvidence(decision, branch) {
  const runs=D.branches[branch].runs;
  const entries=new Map();
  for(const attempt of decision?.requests||[]){
    if(!attempt.submitted_prompt_sha256||!attempt.reply)continue;
    for(const item of attempt.feedback?.measured_candidates||[]){
      const evidence=item.verified_resources;
      if(evidence)entries.set(evidence.run_id,evidence);
    }
  }
  if(!entries.size)return null;
  return pane("Diagnostics submitted to the Advisor",
    table(["Diagnostic run","GPU capture","CPU counters","Process memory"],[...entries.values()].map(e=>[
      runs[e.run_id]?button(short(e.run_id),()=>openRun(runs[e.run_id],branch,"Resources")):short(e.run_id),
      e.kernel_captures?.length?"Capture-local":"Unavailable",
      e.cpu?.some(block=>block.interval_summary?.ipc!=null||block.counters.some(counter=>counter.value!=null))?"Process scope":"Unavailable",
      e.memory?.some(row=>Object.keys(row.metrics).length)?"Post-request snapshot":"Unavailable"
    ])),
    ...[...entries.values()].flatMap(e=>(e.cpu||[]).filter(row=>row.interval_summary).map(({interval_summary:row})=>
      element("p",`Attached CPU · IPC ${display(row.ipc)} · delivered cores ${display(row.delivered_core_equivalents)} · ${row.matched_pmu_intervals} matched bins`,"decision-note"))),
    ...[...entries.values()].flatMap(e=>(e.kernel_captures||[]).filter(row=>row.duration_us).map(row=>
      element("p",`${row.device} · ${row.count} dispatches · p99 ${display(row.duration_us.p99)} µs · phase attribution unavailable`,"decision-note"))));
}

function roundDecision(node,branch) {
  const arm=D.branches[branch],row=arm.rounds[node.round];
  if(!row)return [element("p","Round decision unavailable.","decision-note")];
  const previous=Object.keys(arm.rounds).map(Number).filter(n=>n<node.round).sort((a,b)=>b-a)[0];
  const prior=arm.rounds[previous]?.incumbent,incumbent=row.incumbent;
  const before=decisionScore(branch,prior,"round",previous),after=decisionScore(branch,incumbent,"round",node.round);
  const decision=row.decision;
  const submittedSummary=decision?.requests?.find(request=>request.feedback?.decision_summary)?.feedback.decision_summary;
  const events=decision?.proposal_events||[];
  const origin=branch==="llm_guided_search"?"LLM feedback":branch==="heuristic_local_search"?"Basic feedback":"Archived feedback";
  return [pane(`${policy(branch)} · Round ${node.round}`,element("p",origin,"decision-origin"),
    element("p",`${row.anchors} ${originLabel.toLowerCase()} · ${row.valid} valid / ${row.attempted} attempted`,"decision-note"),
    ...(node.round===0?[element("p","Baseline measurements before policy proposals.","decision-note")]:[]),
    decisionLinks(branch,incumbent,row.source)),
    compactMetrics(branch,prior,incumbent,`R${previous} best`,`R${node.round} best`,before,after),
    scoreDetail(after,"Incumbent score & weights",before),
    ...(submittedSummary?[pane("Analyzer ranking",
      element("p",`${submittedSummary.feasible_count} feasible of ${submittedSummary.completed_count} completed · pre-decision history`,"decision-note"),
      table(["Rank","Measured candidate","Weighted score","Quality"],
        submittedSummary.ranking.map(item=>[item.rank,item.parent||short(item.candidate_id),display(item.weighted_score),
          item.eligible_count==null?"Unavailable":`${item.passed_count}/${item.eligible_count}`])))]:[]),
    ...(events.length?[pane("Proposal decisions",scroll(table(["Decision","State","Open"],events.map((event,index)=>[
      decisionOrigin(event),event.accepted?"Accepted":decisionReason(event)||"Rejected",
      button(short(event.candidate_id),()=>graphNodeJump(`proposal:${branch}:${node.round}:${index}`))
    ])),"Archived proposal decisions"))]:[]),
    ...(branch==="llm_guided_search"&&decision?[submittedResourceEvidence(decision,branch),advisorReply(decision)]:[]),
    ...(branch==="heuristic_local_search"&&events.length?[pane("How Basic selected",
      element("p","Recorded neighbor proposals vary a parameter of a ranked parent. Restart proposals are identified separately.","decision-note"))]:[])];
}

function edgeDecision(edge,branch) {
  const a=D.graph.nodes[edge.from],b=D.graph.nodes[edge.to];
  const from=a.kind==="round"?D.branches[branch].rounds[a.round]?.incumbent:
    a.kind==="proposal"?proposalFacts(a,branch).parent:a.candidate;
  const to=b.kind==="round"?D.branches[branch].rounds[b.round]?.incumbent:
    b.event?.accepted||b.event?.reason==="already_measured"?b.event.candidate_id:b.candidate;
  const [before,after]=a.kind==="round"&&b.kind==="round"?
    [decisionScore(branch,from,"round",a.round),decisionScore(branch,to,"round",b.round)]:
    scoresForPair(branch,from,to);
  const changes=edge.changes&&Object.fromEntries(Object.entries(edge.changes).map(([k,v])=>[k,v[1]]));
  const title=({
    expanded_from:"Anchor expansion",proposed_from:"Parent proposal",materialized_as:directMode?"Accepted proposal":"Accepted anchor",
    duplicate_of:"Previously measured candidate",round_next:"Round transition",feedback_input:"Recorded feedback",
    incumbent_reference:"Incumbent reference",stopped_after:"Search stop",confirmed_as:"Independent confirmation"
  })[edge.relation]||edge.relation.replaceAll("_"," ");
  return [pane(title,element("p",`${graphNodeName(a)} → ${graphNodeName(b)}`,"decision-note"),
    ...(changes?[parameterComparison(changes,candidate(from,branch))]:[]),
    decisionLinks(branch,to,edge.source)),
    compactMetrics(branch,from,to,a.kind==="round"&&b.kind==="round"?"Previous best":"Parent",
      a.kind==="round"&&b.kind==="round"?"Next best":"Actual",before,after),
    scoreDetail(after,"Result score & weights",before),
    ...([a,b].some(n=>n.kind==="proposal")?[toolbar(button("Open proposal",()=>graphNodeJump(
      (a.kind==="proposal"?a:b).id)))]:[])];
}

function scoreDecisionInspector(branch,node,edge) {
  if(edge)return edgeDecision(edge,branch);
  if(!node)return [element("p","Select a round, proposal, candidate or edge.","inspector-empty")];
  if(node.kind==="round"||node.kind==="decision")return roundDecision(node,branch);
  if(node.kind==="proposal")return proposalInspector(node,branch);
  if(node.kind==="candidate")return candidateDecision(node,branch);
  const arm=D.branches[branch];
  if(node.kind==="stop")return [pane("Search stop",element("p",arm.stop.stop_reason?.replaceAll("_"," "),"decision-origin"),
    link(node.source,"Archived stop record"))];
  return [pane("Independent confirmation",element("p",arm.final.status,"decision-origin"),
    link(node.source,"Archived recommendation")),scoreDetail(decisionScore(branch,arm.final.selected_candidate_id,"final",null))];
}
