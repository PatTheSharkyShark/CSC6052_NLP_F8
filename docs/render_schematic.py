#!/usr/bin/env python3
"""Render the GitHub README's editable framework schematic (SVG).

Usage: python docs/render_schematic.py
Requires Python standard library only.
"""
from pathlib import Path
from html import escape

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'docs' / 'architecture.svg'
W, H = 1720, 1305

colors = {
    'ink': '#172B43', 'muted': '#536880', 'border': '#D5E0E9',
    'blue': '#286AB0', 'blueBg': '#F0F6FD', 'blueBox': '#DBEBFD',
    'teal': '#1E8369', 'tealBg': '#EEF9F4', 'tealBox': '#DBF3E9',
    'violet': '#7351A8', 'violetBg': '#F7F2FD', 'violetBox': '#EBE0FA',
    'gold': '#A56C1F', 'goldBg': '#FFF6E9', 'goldBox': '#FFEAD0',
    'gray': '#F7F9FC'
}
svg = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">',
    '<title id="title">On-device LLM benchmarking framework: Compare, Measure, Deliver, and feedback optimization</title>',
    '<desc id="desc">The original proposal requires comparing runtimes, quantization and decoding; measuring latency, accuracy, energy, memory and sustained performance; and delivering a measurement script, trade-off table and recommended configuration. A configuration explorer feeds a benchmark runner and external profilers. Evidence flows to analysis and a multi-objective archive, which informs local LLM guided search. Optional human kernel patches reenter the same benchmark pipeline.</desc>',
    '''<defs>
      <marker id="arrow" markerWidth="9" markerHeight="9" refX="7.3" refY="4.5" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L8 4.5 L0 9" fill="#7588A0"/></marker>
      <marker id="arrowBlue" markerWidth="9" markerHeight="9" refX="7.3" refY="4.5" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L8 4.5 L0 9" fill="#286AB0"/></marker>
      <marker id="arrowTeal" markerWidth="9" markerHeight="9" refX="7.3" refY="4.5" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L8 4.5 L0 9" fill="#1E8369"/></marker>
      <marker id="arrowViolet" markerWidth="9" markerHeight="9" refX="7.3" refY="4.5" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L8 4.5 L0 9" fill="#7351A8"/></marker>
      <style><![CDATA[
       text { font-family: Inter, 'DejaVu Sans', Arial, sans-serif; }
       .mainTitle { font-size: 29px; font-weight: 750; fill: #172B43; }
       .subtitle { font-size: 15px; fill: #536880; }
       .smallcaps { font-size: 13px; font-weight: 750; letter-spacing: 1.3px; }
       .contractTitle { font-size: 22px; font-weight: 790; }
       .contractLine { font-size: 16px; fill: #263B50; }
       .contractMinor { font-size: 14px; fill: #536880; }
       .sectionTitle { font-size: 18px; font-weight: 750; }
       .boxTitle { font-size: 17px; font-weight: 750; fill: #182D44; }
       .boxBody { font-size: 13.5px; fill: #435870; }
       .arrowLabel { font-size: 12px; font-weight: 650; }
       .footer { font-size: 13px; fill: #65788F; }
      ]]></style>
    </defs>''',
    f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>',
    '<rect width="1720" height="9" fill="#286AB0"/>'
]

def rect(x,y,w,h,fill,stroke=None,r=14,sw=1.5,dash=None):
    st = stroke or fill
    ds = f' stroke-dasharray="{dash}"' if dash else ''
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{st}" stroke-width="{sw}"{ds}/>')

def text(x,y,s,cls='boxBody',color=None,anchor='start'):
    c=f' fill="{color}"' if color else ''
    svg.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}"{c}>{escape(s)}</text>')

def path(d,color='#7588A0',width=2,dash=None,marker='arrow'):
    ds=f' stroke-dasharray="{dash}"' if dash else ''
    me=f' marker-end="url(#{marker})"' if marker else ''
    svg.append(f'<path d="{d}" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" fill="none"{ds}{me}/>')

def card(x,y,w,h,title,details,fill,border,body_gap=20):
    rect(x,y,w,h,fill,border,12,1.4)
    text(x+18,y+29,title,'boxTitle')
    for i,line in enumerate(details):
        text(x+18,y+53+i*body_gap,line,'boxBody')

# Header
text(68,60,'ON-DEVICE LLM  |  MEASURE, COMPARE & OPTIMIZE','mainTitle')
text(68,88,'Experiment-driven benchmark with a local-LLM feedback loop and optional manual kernel improvement','subtitle')
text(1652,62,'ARCHITECTURE  •  PROPOSED','smallcaps', '#6B7C92','end')

# Proposal contract: exact 3 pillars from the assignment
text(68,125,'ORIGINAL PROPOSAL  /  RESEARCH CONTRACT','smallcaps',colors['muted'])
contract_y = 142
contract_specs = [
    (68,'COMPARE',colors['blue'],colors['blueBg'],[
        'Runtimes: llama.cpp, MLC-LLM,',
        'ExecuTorch, MNN, MLX, AICore',
        'Quantization: Q8 / Q4 / 2-bit',
        'Decoding: standard / speculative / n-gram',
        'Controlled model, prompts & context'
    ]),
    (628,'MEASURE',colors['teal'],colors['tealBg'],[
        'TTFT + decode tokens/s',
        'Peak memory + energy per 100 tokens',
        'NLP task accuracy',
        '10-minute thermal throttling',
        'Optional CPU / GPU / I/O deep traces'
    ]),
    (1188,'DELIVER',colors['violet'],colors['violetBg'],[
        'Reproducible measurement script',
        '(phone execution is the target)',
        'Cross-configuration trade-off table',
        'Recommended config per latency target',
        'Evidence-backed optimization guide'
    ]),
]
for x,title,color,bg,items in contract_specs:
    rect(x,contract_y,464,208,bg,color,15,1.7)
    rect(x+17,contract_y+14,130,34,color,color,9,0)
    text(x+82,contract_y+39,title,'smallcaps','#FFFFFF','middle')
    for i,item in enumerate(items):
        text(x+20,contract_y+75+i*26,item,'contractLine' if i < 4 else 'contractMinor')
# arrows across contract cards (tiny at interspace)
path('M535 247 H621',color='#B5C2D2',width=1.9)
path('M1095 247 H1181',color='#B5C2D2',width=1.9)

# Translate original contract to execution architecture
text(68,389,'IMPLEMENTATION  /  CLOSED-LOOP ARCHITECTURE','smallcaps',colors['muted'])

# Three modular panes
panel_y,panel_h = 410,413
panels = [
    (68,'01  CONFIGURATION EXPLORER',colors['blueBg'],colors['blue']),
    (628,'02  BENCHMARK & PROFILER',colors['tealBg'],colors['teal']),
    (1188,'03  ANALYZER & ADVISOR',colors['violetBg'],colors['violet'])
]
for x,title,bg,col in panels:
    rect(x,panel_y,464,panel_h,bg,col,18,1.6)
    text(x+20,panel_y+36,title,'sectionTitle',col)

# Pillar arrows
path('M300 350 V409',color=colors['blue'],width=1.7,dash='5 5',marker='arrowBlue')
path('M860 350 V409',color=colors['teal'],width=1.7,dash='5 5',marker='arrowTeal')
path('M1420 350 V409',color=colors['violet'],width=1.7,dash='5 5',marker='arrowViolet')

# explorer
card(86,468,428,72,'Capability / comparison map',[
    'Runtime × quantization × context × decoding'
],colors['blueBox'],'#A9CBEE')
card(86,552,428,96,'Candidate generator',[
    'Local LLM suggests promising regions',
    'Optuna / lightweight search selects trials'
],colors['blueBox'],'#A9CBEE')
card(86,663,428,131,'Versioned candidate configurations',[
    'Model + dataset + runtime + parameters',
    'Valid combinations only; fixed prompts',
    'Saved as ExperimentSpec / Candidate ID'
], '#C6E0FA','#8BB5E6')
path('M300 540 V551',colors['blue'],2,marker='arrowBlue')
path('M300 648 V662',colors['blue'],2,marker='arrowBlue')

# runner
card(646,468,428,72,'Benchmark runner',[
    'Same tasks • warmups • repetitions • checks'
],colors['tealBox'],'#A6D7C5')
card(646,552,202,96,'Runtime adapters',[
    'llama.cpp • MNN',
    'MLX • MLC • ExecuTorch'
],colors['tealBox'],'#A6D7C5',19)
card(872,552,202,96,'External tools',[
    'rocprofv3 • SMI • perf',
    'VTune • Instruments'
],colors['tealBox'],'#A6D7C5',19)
card(646,663,428,131,'Evidence store',[
    'Outputs + runtime timing + quality evidence',
    'Native traces • telemetry • provenance',
    'Profiling runs separate from TPS ranking'
], '#C3E9D7','#8AC6AD')
path('M860 540 V546 H747 V551',colors['teal'],2,marker='arrowTeal')
path('M860 546 H973 V551',colors['teal'],2,marker='arrowTeal')
path('M747 648 V662',colors['teal'],2,marker='arrowTeal')
path('M973 648 V662',colors['teal'],2,marker='arrowTeal')

# analysis
card(1206,468,428,72,'Metric + task-quality analyzers',[
    'TTFT • TPS • accuracy • memory • energy'
],colors['violetBox'],'#CFB8E9')
card(1206,552,428,96,'Multi-objective configuration archive',[
    'Pareto frontier; fast / efficient / balanced',
    'Verified candidates only, per device'
],colors['violetBox'],'#CFB8E9')
card(1206,663,202,131,'Trade-offs + delivery',[
    'Comparison table',
    'Latency-target configs',
    'Measurement script'
], '#E6D4FA','#B89BDC',19)
card(1432,663,202,131,'Local LLM advisor',[
    'Explain trace evidence',
    'Recommend next trials',
    'Optimization guide'
], '#E6D4FA','#B89BDC',19)
path('M1420 540 V551',colors['violet'],2,marker='arrowViolet')
path('M1307 648 V662',colors['violet'],2,marker='arrowViolet')
path('M1533 648 V662',colors['violet'],2,marker='arrowViolet')

# L->M->R with routes in gaps
path('M514 721 H569 V502 H645',colors['blue'],2.5,marker='arrowBlue')
text(565,706,'Candidate', 'arrowLabel',colors['blue'])
text(565,721,'RunSpec', 'arrowLabel',colors['blue'])
path('M1074 721 H1129 V502 H1205',colors['teal'],2.5,marker='arrowTeal')
text(1126,706,'Measured', 'arrowLabel',colors['teal'])
text(1126,721,'evidence', 'arrowLabel',colors['teal'])

# Feedback band + bottom wrap
rect(68,862,1584,94,'#F6F1FD','#C6B0E6',15,1.5)
text(92,894,'AUTOMATED FEEDBACK LOOP','smallcaps',colors['violet'])
text(92,921,'Archive → LLM reads measured results → refine candidates → rerun → update Pareto archive','contractLine')
path('M1533 794 V848 H1614 V932',colors['violet'],2.7,marker='arrowViolet')
path('M1595 934 H43 V602 H85',colors['violet'],2.7,marker='arrowViolet')

# optional human optimization
rect(68,989,1584,148,'#FCFBFE','#D2C1DE',16,1.5,'8 6')
text(90,1020,'OPTIONAL  /  HUMAN-IN-THE-LOOP KERNEL PATCH','smallcaps','#7B618F')
card(86,1034,448,83,'Local LLM suggests a source change',[
    'Advice only; no automatic kernel rewriting'
], '#F7F0FC','#D9C3E5')
card(636,1034,448,83,'Developer applies a manual patch',[
    'Record the source variant and Git commit'
], '#F7F0FC','#D9C3E5')
card(1186,1034,448,83,'Re-benchmark the patched variant',[
    'Same protocol → verified A to B tokens/s'
], '#F7F0FC','#D9C3E5')
path('M534 1075 H635','#9B82AC',2,marker='arrowViolet')
path('M1084 1075 H1185','#9B82AC',2,marker='arrowViolet')

rect(68,1156,1584,76,'#EEF9F4','#A6D7C5',15,1.5)
text(92,1187,'READ-ONLY EXPERIMENT OBSERVATORY','smallcaps',colors['teal'])
text(92,1212,'Saved configuration archive and traces → offline dashboard with matrix, rounds and evidence','contractLine')
text(68,1265,'Reuse existing inference engines and profilers. The framework owns experiments, evidence, comparisons, feedback, and recommendations.','footer')
text(1652,1265,'Planned design, not an implementation claim','footer',anchor='end')

svg.append('</svg>')
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text('\n'.join(svg),encoding='utf-8')
print(f'Wrote {OUTPUT}')
