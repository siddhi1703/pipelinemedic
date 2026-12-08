"""Build a black-and-white, evidence-backed course report from published results."""
from __future__ import annotations
import argparse,json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from statistics import median
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,Flowable

BLACK=colors.black;WHITE=colors.white
BODY=ParagraphStyle('body',fontName='Times-Roman',fontSize=10.5,leading=13.2,spaceAfter=6)
SMALL=ParagraphStyle('small',parent=BODY,fontSize=9,leading=11,spaceAfter=4)
H1=ParagraphStyle('h1',fontName='Times-Bold',fontSize=12,leading=14,spaceBefore=8,spaceAfter=5,keepWithNext=True)
H2=ParagraphStyle('h2',parent=H1,fontSize=10.8,leading=13,spaceBefore=6)
TITLE=ParagraphStyle('title',fontName='Times-Bold',fontSize=17,leading=21,alignment=TA_CENTER,spaceAfter=4)
CENTER=ParagraphStyle('center',parent=BODY,alignment=TA_CENTER)
CELL=ParagraphStyle('cell',fontName='Times-Roman',fontSize=9.3,leading=11)
CELLB=ParagraphStyle('cellb',parent=CELL,fontName='Times-Bold')
URL='https://github.com/siddhi1703/pipelinemedic'

def P(t,style=BODY):return Paragraph(str(t),style)
def H(t):return P(t,H1)
def table(rows,widths):
 t=Table([[P(c,CELLB if i==0 else CELL) for c in row] for i,row in enumerate(rows)],colWidths=widths,repeatRows=1,hAlign='LEFT')
 t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,BLACK),('BACKGROUND',(0,0),(-1,-1),WHITE),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
 return t

def frac(a,b):return f'{a}/{b}' if b else '0/0'
class Architecture(Flowable):
 def __init__(self,width):Flowable.__init__(self);self.width=width;self.height=145
 def draw(self):
  c=self.canv;w=self.width;bw=145;h=43;gap=(w-3*bw)/2;xs=[0,bw+gap,2*(bw+gap)]
  def box(x,y,title,sub):
   c.setStrokeColor(BLACK);c.setFillColor(WHITE);c.rect(x,y,bw,h,fill=1,stroke=1)
   c.setFillColor(BLACK);c.setFont('Helvetica-Bold',9);c.drawCentredString(x+bw/2,y+27,title)
   c.setFont('Helvetica',7.8);c.drawCentredString(x+bw/2,y+12,sub)
  def arrow(x1,y1,x2,y2):
   c.setLineWidth(.8);c.line(x1,y1,x2,y2)
   p=c.beginPath();p.moveTo(x2,y2)
   if x2>x1:p.lineTo(x2-5,y2+2.5);p.lineTo(x2-5,y2-2.5)
   elif x2<x1:p.lineTo(x2+5,y2+2.5);p.lineTo(x2+5,y2-2.5)
   else:p.lineTo(x2-2.5,y2+5);p.lineTo(x2+2.5,y2+5)
   p.close();c.drawPath(p,fill=1,stroke=0)
  box(xs[0],96,'Olist CSV + source contract','Orders, items, payments')
  box(xs[1],96,'Controller','Documented rules, inference, Claude')
  box(xs[2],96,'Sandbox','Copy; approved operations only')
  box(xs[2],31,'Independent verifier','Evidence, records, keys, reports')
  box(xs[1],31,'Accepted output or review','DuckDB, audit log, human review')
  box(xs[0],31,'Independent evaluation','Reference answers only here')
  arrow(xs[0]+bw,117,xs[1],117);arrow(xs[1]+bw,117,xs[2],117)
  arrow(xs[2]+bw/2,96,xs[2]+bw/2,76)
  arrow(xs[2],52,xs[1]+bw,52)
  c.setDash(3,2);arrow(xs[1],52,xs[0]+bw,52);c.setDash()
  c.setFont('Helvetica',8);c.drawString(0,10,'Saved reports, decisions and evaluation metrics feed the monitoring dashboard.')

def load(root,name,required=True):
 p=root/name
 if p.exists():return json.loads(p.read_text())
 if required:raise SystemExit(f'Missing measured evidence: {p}')
 return None

def build(results='results',output='docs/PipelineMedic_Final_Report.pdf',allow_historical=False):
 root=Path(results);out=Path(output);out.parent.mkdir(parents=True,exist_ok=True)
 baseline=load(root,'baseline.json');pilot=load(root,'pilot_results.json');held=load(root,'heldout_results.json');under=load(root,'underspecified_results.json')
 checks=load(root,'checker_challenges.json');tests=load(root,'test_results.json');manifest=load(root,'manifest.json')
 freshq=load(root,'verifier_quality_results.json',False);freshlive=load(root,'live_eval_results.json',False)
 fresh=bool(freshq and not freshq.get('stopped') and freshq.get('expected_pools',0)>0
  and freshq.get('complete_pools')==freshq.get('expected_pools')
  and freshlive and not freshlive.get('stopped') and freshlive.get('expected_cases',0)>0
  and freshlive.get('completed_cases',0)+freshlive.get('failed_cases',0)==freshlive.get('expected_cases'))
 if not fresh and not allow_historical:raise SystemExit('Fresh research is incomplete. Renew authentication and rerun, or explicitly use --allow-historical for a labeled archive replay.')
 q=freshq if fresh else load(root,'historical_quality_replay.json')
 live=freshlive if fresh else load(root,'historical_live_replay.json')
 date=datetime.now(ZoneInfo('America/New_York')).strftime('%B %d, %Y')
 e=[P('PipelineMedic Final Report',TITLE),P('Verified recovery of ecommerce data pipelines',CENTER),P('Siddhi Sandip Kakani and Bernice Mercy Sharon Malaiarasu',CENTER),P(f'CS 5130, Fall 2026. {date}',CENTER),P(f'Repository: <link href="{URL}" color="black">{URL}</link>',SMALL)]
 e += [H('1 Summary'),P('PipelineMedic repairs a bounded set of ecommerce pipeline faults: renamed columns, changed date formats, and repeated batches. A pipeline can run without errors while reporting the wrong total. Our controller proposes a limited repair, Python executes it on a copy, and a separate verifier decides whether the evidence supports accepting it. The goal is to reduce troubleshooting without treating a plausible repair as proof of correctness.')]
 checked=[pilot['summary']['fixed_rules_with_verifier'],held['summary']['fixed_rules_with_verifier'],under['summary']['inferring_rules_with_verifier']]
 repairs=sum(x['correct_recoveries'] for x in checked);reviews=sum(x['appropriate_reviews'] for x in checked)
 e += [P(f'The completed offline evaluation covers 78 synthetic fault scenarios on real Olist records: {repairs} correct recoveries and {reviews} appropriate reviews for the selected checked controllers, with no unsafe acceptances in these cases. These are observed results, not a universal safety guarantee. The live-model evidence is '+('a fresh paired study and multi-family evaluation described on page 3.' if fresh else 'a verified replay of genuine archived model outputs. Fresh model evaluation remains pending; archived and current results are kept separate.'))]
 e += [H('2 Architecture and implemented method'),Architecture(511)]
 e += [P('The package uses Python and DuckDB [2]. A strict JSON plan allows only column renaming, explicit date parsing, or exclusion of an exact replay. Replays require the same table, batch ID, and payload hash. Copies preserve original records. A verifier checks contracts, keys, foreign keys, record multisets, replay exclusion, and report invariants before database promotion. The controller retries rejected proposals with feedback, then tries deterministic fallbacks or records a human-review request. Streamlit [4] provides the demo; a static or local monitoring dashboard displays saved outcomes.')]
 e += [P('Verification is the project\'s main difficulty. Two dates may parse but mean different things. Likewise, one type-compatible replacement column does not establish its meaning. The revised policy requires documented source evidence or review for every undocumented rename. A stale date format can be amended only when the documented format fails and every value has one interpretation within the declared format search. Ambiguity is escalated.')]
 e += [PageBreak(),H('3 Dataset and evaluation design')]
 e += [P('The public Olist dataset [1] supplies 5,000 orders, 5,681 order-item rows and 5,210 payment rows. A fixed sample seed and source hashes are recorded. Salted order-ID hashing separates 3,516 development orders from 1,484 test orders; related items and payments stay with their order. Items and payments are aggregated separately before joining, preventing multiplication of payment totals. Late-delivery rate uses delivered orders with valid actual and estimated dates.')]
 e += [P('The development suite has 30 scenarios; the additional fault suite has 24; the under-specified suite has 24. Faults are injected into copies. Gold is computed from clean data and used only by the scorer, after runtime decisions. Test orders are disjoint from development orders, but the test partition has been revisited during development; these are exploratory engineering results rather than an untouched external benchmark.')]
 e += [P('The live comparison and paired candidate study reuse records and fault families from these suites. Their scenario counts are separate experimental views, not independent datasets.',SMALL)]
 e += [P('<b>Metric definitions.</b> Correct recovery requires an accepted output with matching records and reports. Appropriate review requires escalation on an evidence-insufficient case. A wrong-data acceptance differs from the clean reference. An unsupported acceptance approves an unconfirmed interpretation even when its guess happens to match gold. Their union is reported as unsafe acceptance. Record changes use a symmetric multiset difference; replacing one record counts a removal and an addition.')]
 m=baseline['metrics']
 e += [P('Clean full-sample reports',H2),table([['Metric','Measured value'],['Orders',str(m['order_count'])],['Recorded payment total',f"R$ {float(m['payment_total']):,.2f}"],['Late / eligible delivered orders',f"{m['late_delivered_orders']} / {m['eligible_delivered_orders']}"],['Late-delivery rate',f"{m['late_delivery_rate']:.2%}"]],[330,181]),Spacer(1,6)]
 rows=[['Suite / controller','Recovery','Review','Unsafe accept']]
 for title,data,methods in [('Pilot / dev',pilot,['fixed_rules_with_verifier']),('Other faults / test',held,['fixed_rules_with_verifier']),('Under-specified / test',under,['fixed_rules_with_verifier','inferring_rules_with_verifier'])]:
  for method in methods:
   s=data['summary'][method];label='documented' if method=='fixed_rules_with_verifier' else 'inference'
   rows.append([f'{title}: {label}',frac(s['correct_recoveries'],s['repairable_cases']),frac(s['appropriate_reviews'],s['review_cases']),s['incorrect_acceptances']])
 e += [P('Offline controller results',H2),table(rows,[265,82,82,82]),Spacer(1,6)]
 e += [P('The under-specified policy now contains four repairable date cases and 20 review-required cases. Undocumented renames, including unique type matches, are intentionally labeled for review. This corrects the earlier assumption that types could prove a column\'s meaning; it is not a claim that review itself repairs data. Documented rules remain a strong baseline when the contract fully describes the change.')]
 e += [PageBreak(),H('4 Agent experiments and checker quality')]
 if fresh:
  rows=[['Method','Correct recovery','Appropriate review','Unsafe accept']]
  for name,title in [('fixed_rules_with_verifier','Documented + checker'),('inferring_rules_with_verifier','Inference + checker'),('agent_alone','Agent alone'),('agent_with_verifier','Agent + checker'),('controller','Retry / fallback')]:
   s=live['summary']['all'][name];rows.append([title,frac(s['correct_recoveries'],s['repairable_cases']),frac(s['appropriate_reviews'],s['review_cases']),s['incorrect_acceptances']])
  e += [P(f"Fresh evaluation attempted {live['expected_cases']} scenarios: {live['completed_cases']} completed and {live['failed_cases']} failed. The table compares methods on completed cases only. Claude CLI [3] receives metadata, masked shapes and local format checks, without raw cells. Costs, model IDs, versions and failures are saved."),table(rows,[210,100,110,91])]
 else:
  rows=[['Archived fault','Agent alone','Current full checker']]
  for c in live['cases']:rows.append([c['family'],c['runs']['agent_alone']['decision'],c['runs']['agent_with_verifier']['decision']])
  e += [P('The four historical traces were generated before the current prompt and data split. We reconstructed their original input observations and checked each SHA-256 evidence hash. Replaying a saved plan makes no new model call. The archived date proposal fails, and the current prompt still needs fresh live validation.'),table(rows,[170,170,171])]
 e += [Spacer(1,7),P('One versus three candidates on identical pools',H2)]
 rows=[['Checker / budget','Cases','Correct recovery','Appropriate review','Unsafe accept']]
 for key,label in [('full_n1','Full / 1'),('full_n3','Full / 3'),('schema_only_n1','Schema only / 1'),('schema_only_n3','Schema only / 3')]:
  s=q['summary'][key];rows.append([label,s['cases'],s['correct_recoveries'],s.get('appropriate_reviews','n/a'),s.get('unsafe_acceptances',0)])
 e += [table(rows,[155,55,100,110,91]),Spacer(1,5)]
 e += [P((f"Each of {q['complete_pools']} cases has three attempted draws; failed requests: {q.get('failed_draws',0)}. Failed requests occupy rejected slots. " if fresh else 'The historical study has two full-sample pools of three saved proposals; the original model version was not recorded. ')+ 'Both checkers reuse identical pools. N=1 uses the first slot; N=3 selects the first accepted plan, otherwise review, otherwise rejection. Gold scores decisions afterward. More candidates may not improve results.')]
 rows=[['Constructed incorrect candidate','Full checker','Schema only']]
 for c in checks['cases']:rows.append([c['challenge'],c['full']['decision'],c['schema_only']['decision']])
 e += [P('Separate negative controls',H2),table(rows,[331,90,90]),Spacer(1,5),P('Constructed controls test retained replays, deleted payments and swapped dates. They do not measure how often a model makes these mistakes.')]
 if fresh:
  ledger=load(root,'requests_budget.json')
  e += [P(f"Usage accounting: ${float(ledger['accounted_usd']):.3f} conservatively accounted against a ${float(ledger['maximum_usd']):.2f} estimated-usage budget across both studies and public-data smoke checks. Unknown-cost failures retain their reservation; reported overruns stop further calls. These estimates are not a billing guarantee.",SMALL)]
  calls=[c['claude_seconds'] for c in live['cases'] if c.get('claude_seconds') is not None]
  local=[c['runs']['agent_with_verifier']['seconds'] for c in live['cases'] if 'runs' in c]
  controller=[c['runs']['controller']['seconds'] for c in live['cases'] if 'runs' in c]
  if calls:e += [P(f"Median times: initial model request {median(calls):.2f}s; local checked execution {median(local):.2f}s; controller after the first proposal {median(controller):.2f}s. Controller time includes retries if any, but excludes the initial model request. Model: {', '.join(q.get('models',[]))}.",SMALL)]
 else:e += [P('Replay made no model calls. Original trace costs are retained as historical metadata, not charged again. Fresh authentication failures are recorded separately and excluded from model-performance claims.',SMALL)]
 e += [PageBreak(),H('5 Findings, limitations and engineering checks')]
 e += [P('The main result is that parsing and type consistency do not establish meaning. The numeric-column regression originally accepted a payment total of 299.97 instead of 50.00 in a small fixture. The corrected verifier routes that unproven mapping to review and prevents promotion. Complete contracts allow deterministic rules to solve the selected faults; the experiments do not establish an accuracy advantage for the agent over the relevant deterministic baseline.')]
 e += [P('Limitations include synthetic fault injection, repeated use of the test partition during development, a finite date-format search, dependence on trustworthy contracts, and small model candidate pools. Exhaustive column permutations can also become expensive with large schemas. The runtime bounds operations, not every possible dataset size. The system is a course prototype, not a production or universal self-healing guarantee.')]
 e += [P(f"Actual execution recorded {tests['tests_run']} unit tests with {tests['failures']} failures and {tests['errors']} errors. UI checks executed: {tests.get('ui',{}).get('cases_passed',0)} passing cases. The published test record identifies its source commit and timestamp; the generator does not infer passing tests from discovery alone. Evidence integrity is checked by SHA-256 hashes in results/manifest.json.")]
 ui_upload=load(root,'upload_ui_smoke.json',False)
 ui_verified=bool(ui_upload and ui_upload.get('successful'))
 e += [P('The upload dashboard inspects CSV duplicates and verifies copies against confirmed record IDs. Full reporting requires three documented Olist tables. Optional Claude use requires review and confirmation of sharing and usage coverage. Changed inputs invalidate the preview; one reviewed request is allowed per click. A checked fallback is labeled separately. '+('A headless dashboard check used real Claude responses; only file selection was simulated.' if ui_verified else 'Routine UI tests use mocked responses; no successful live dashboard check is recorded.'))]
 upload=load(root,'upload_smoke.json',False)
 if upload:e += [P(f"Public CSV integration check: {upload['duplicate_rows_detected']} repeated row(s) detected; duplicate-copy check {upload['duplicate_copy_verdict']['decision']}; final source {upload['plan_source']}; independent clean-reference match {upload['score']['correct_recovery']}. This is a functional smoke test, not a separate benchmark.",SMALL)]
 if ui_verified:e += [P(f"Live dashboard check: duplicate detection, verified copy, request preview, both confirmations and one real model request passed. The accepted report contained {ui_upload['metrics']['order_count']} orders and R$ {ui_upload['metrics']['payment_total']}, with zero changed valid records. Public example records overlap the sample; this is functional evidence, not a separate benchmark.",SMALL)]
 e += [H('6 Ethical consideration'),P('A silent repair could change valid payments or dates and produce misleading financial reports. We reduce that risk with bounded operations, copies, independent source checks, audit logs, and human review when meaning is unresolved. Model requests omit customer rows and identifiers. Published traces contain plans, usage and evidence hashes, not credentials or raw customer records. These safeguards reduce risk; they do not guarantee detection of every defect.')]
 e += [H('7 Contributions'),P('Siddhi Sandip Kakani and Bernice Mercy Sharon Malaiarasu shared implementation, testing, analysis, and writing equally.')]
 e += [H('8 References')]
 refs=[('[1] Olist. Brazilian E-Commerce Public Dataset.','https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce'),('[2] DuckDB. Official documentation.','https://duckdb.org/docs/stable/'),('[3] Anthropic. Run Claude Code programmatically.','https://code.claude.com/docs/en/headless'),('[4] Streamlit. Official documentation.','https://docs.streamlit.io/')]
 for title,url in refs:e.append(P(f'{title} <link href="{url}" color="black">{url}</link>',SMALL))
 e += [P(f"Evidence source commit: {manifest['source_commit'][:12]}. Model and runtime details, where originally recorded, are preserved in the published trace metadata.",SMALL)]
 def footer(c,d):
  c.setFillColor(BLACK);c.setFont('Times-Roman',9);c.drawCentredString(306,24,f'PipelineMedic Final Report   {d.page}')
 doc=SimpleDocTemplate(str(out),pagesize=letter,leftMargin=50,rightMargin=50,topMargin=38,bottomMargin=38,
  title='PipelineMedic Final Report',author='Siddhi Sandip Kakani and Bernice Mercy Sharon Malaiarasu')
 doc.build(e,onFirstPage=footer,onLaterPages=footer)
 print(out)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--results',default='results');p.add_argument('--output',default='docs/PipelineMedic_Final_Report.pdf');p.add_argument('--allow-historical',action='store_true');a=p.parse_args();build(a.results,a.output,a.allow_historical)
