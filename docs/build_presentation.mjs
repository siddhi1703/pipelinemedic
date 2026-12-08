// Rebuild slides 2–10 in the connected Artifact Session, preserving the cover.
// Input is the published results snapshot, supplied by the authoring client.
export default async function build({ presentation, input }) {
  if (input.start === 2) presentation.slides.keep([0]);
  const BLACK = '#000000', WHITE = '#FFFFFF';
  function text(s, value, x, y, w, h, size = 25, bold = false) {
    const q = s.shapes.add({ geometry: 'textbox', position: { left: x, top: y, width: w, height: h }, fill: 'none', line: { fill: 'none', width: 0 } });
    q.text = value;
    q.text.style = { fontFamily: 'Arial', fontSize: `${size}pt`, bold, color: BLACK };
    return q;
  }
  function slide(title, n, note) {
    const s = presentation.slides.add({ width: 1280, height: 720 });
    s.background.fill = WHITE;
    text(s, title, 64, 42, 1140, 80, 36, true);
    text(s, 'PipelineMedic', 64, 680, 250, 25, 14);
    text(s, `${n} / 10`, 1120, 680, 100, 25, 14);
    s.speakerNotes.text = note;
    return s;
  }
  function table(s, values, widths, top = 175, height = 310, size = 22) {
    const t = s.tables.add({ rows: values.length, columns: values[0].length, left: 64, top, width: widths.reduce((a,b) => a+b,0), height, columnWidths: widths, values });
    t.borders.assign({ style: 'solid', fill: BLACK, width: 1 });
    for (let r = 0; r < values.length; r++) for (let c = 0; c < values[0].length; c++) {
      const cell = t.cells.get(r,c);
      cell.fill = WHITE;
      cell.text.style = { fontFamily: 'Arial', fontSize: `${size}pt`, color: BLACK, bold: r === 0 };
    }
    return t;
  }
  if (input.start <= 2 && input.end >= 2) {
    const s = slide('Duplicate files can double payment totals', 2,
      'Example from results/baseline.json. The sample contains R$ 804,051.47 in recorded payments. Injecting an exact second copy of the complete payment batch doubles an unchecked total. Explain that the program may finish normally, so execution success is insufficient. A repair must remove only the repeated batch. Multiple legitimate payments for the same order must remain. We test on public CSV files, so an ecommerce website is unnecessary.');
    text(s, 'Same payment file imported twice', 64, 150, 1120, 55, 29, true);
    text(s, 'Correct recorded payments', 64, 255, 520, 48, 25);
    text(s, 'R$ 804,051.47', 64, 315, 540, 70, 42, true);
    text(s, 'Unchecked total after replay', 660, 255, 540, 48, 25);
    text(s, 'R$ 1,608,102.94', 660, 315, 550, 70, 42, true);
    text(s, 'Goal: restore accurate reports while preserving valid records.', 64, 470, 1120, 90, 29, true);
    text(s, 'Public CSV data is enough to build and test the pipeline.', 64, 590, 1120, 48, 23);
  }
  if (input.start <= 3 && input.end >= 3) {
    const s = slide('Real records with controlled faults', 3,
      'Dataset: Olist Brazilian ecommerce public dataset, https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce. Sample provenance is data/olist_5000/provenance.json. The 5,000 order sample has 5,681 item and 5,210 payment rows. Related records stay together when order IDs split into 3,516 development and 1,484 test orders. The 78 scenarios contain deliberately injected faults, not naturally observed failures. Test orders were revisited during development, so call this exploratory evaluation. Late delivery uses delivered orders with valid actual and estimated dates.');
    text(s, 'Olist sample', 64, 155, 540, 50, 29, true);
    text(s, '5,000 orders\n5,681 item rows\n5,210 payment rows', 64, 220, 540, 165, 28);
    text(s, 'Bounded repair scope', 660, 155, 550, 50, 29, true);
    text(s, 'Renamed columns\nChanged date formats\nRepeated batches', 660, 220, 550, 165, 28);
    text(s, '78 injected scenarios', 64, 435, 1120, 50, 30, true);
    text(s, '3,516 development orders and 1,484 test orders\nThe test partition has been revisited during development.', 64, 500, 1120, 100, 24);
  }
  if (input.start <= 4 && input.end >= 4) {
    const s = slide('Repairs pass through an independent checker', 4,
      'Follow the arrows. CSV files and documented source formats enter the controller. It can use documented rules, inference proposals, or the Claude CLI adapter. Only approved JSON operations execute on a temporary copy. The independent Python verifier checks source contracts, schema, natural keys, foreign keys, valid records, exact replay exclusion and report invariants. Accept saves the checked output to DuckDB. Insufficient evidence requests human review. Audit records and evaluation feed the dashboard. The evaluator alone uses the clean reference; neither controller nor verifier sees gold. Source: pipelinemedic/core.py, controller.py, agent.py, evaluate.py.');
    function box(x,y,title,sub) {
      const q=s.shapes.add({geometry:'rect',position:{left:x,top:y,width:330,height:135},fill:WHITE,line:{fill:BLACK,width:1.5}});
      text(s,title,x+18,y+17,294,44,24,true);
      text(s,sub,x+18,y+67,294,56,19);
      return q;
    }
    const a=box(64,170,'Source files','CSV and source contract');
    const b=box(470,170,'Repair controller','Rules or Claude plan');
    const c=box(876,170,'Temporary copy','Approved operations only');
    const d=box(876,390,'Verifier','Evidence and valid records');
    const e=box(470,390,'Output or review','DuckDB and audit log');
    const f=box(64,390,'Evaluation','Reference score, dashboard');
    function conn(a,b,fromSide,toSide) {s.shapes.connect(a,b,{kind:'straight',fromSide,toSide,line:{fill:BLACK,width:2},tail:{type:'triangle',width:'med',length:'med'}});}
    conn(a,b,'right','left');conn(b,c,'right','left');conn(c,d,'bottom','top');conn(d,e,'left','right');conn(e,f,'left','right');
    text(s,'The evaluator uses reference answers only after the runtime decision.',64,590,1140,55,23,true);
  }
  if (input.start <= 5 && input.end >= 5) {
    const s = slide('Parsing a value does not establish its meaning', 5,
      'First example: 03/04 can mean March 4 or April 3. The source contract or genuinely unambiguous evidence must support the choice. Second example: a numeric replacement column might be unrelated to payment_value. In a small regression fixture, a bad mapping changed a correct total of 50.00 to 299.97. The previous type-based policy accepted it. The revised verifier sends every undocumented rename to human review, even if a guess is technically valid or happens to match gold. A documented alias still supports automatic repair. Source: tests/test_completion.py and core.amend_contracts.');
    text(s,'03/04: March 4 or April 3?',64,165,1120,65,34,true);
    text(s,'Use the documented source format. Ask for review if meaning is unresolved.',64,250,1120,100,27);
    text(s,'A numeric column may contain the wrong quantity.',64,395,1120,65,29,true);
    text(s,'A small test exposed a payment total of 299.97 instead of 50.00.',64,475,1120,65,26);
    text(s,'Current policy: undocumented column mappings require human review.',64,565,1120,75,26,true);
  }
  if (input.start <= 6 && input.end >= 6) {
    const live=input['live_eval_results.json'];
    if (live) {
      const rows=[['Method','Recovery','Review','Unsafe accept']];
      for (const [key,label] of [['fixed_rules_with_verifier','Documented rules + checker'],['inferring_rules_with_verifier','Inference rules + checker'],['agent_alone','Claude plan alone'],['agent_with_verifier','Claude plan + checker'],['controller','Retry and checked fallback']]) {
        const x=live.summary.all[key];
        rows.push([label,`${x.correct_recoveries}/${x.repairable_cases}`,`${x.appropriate_reviews}/${x.review_cases}`,String(x.incorrect_acceptances)]);
      }
      const s=slide('Compare rules, Claude and independent checks',6,
        'Fresh exploratory evaluation from results/live_eval_results.json: 34 scenarios attempted, 33 completed and one initial call timed out without a retry. The table compares methods only on the 33 cases with a returned first plan; the failed case remains separate. Agent alone executes the first plan without the full verifier; agent plus checker checks the same plan. The controller can retry rejected plans, then use checked fallbacks. Recovery, review and unsafe acceptance are separate. Gold is used only afterward. The separate 78-case offline suite produced 48 recoveries and 30 appropriate reviews for selected checked controllers. Test orders were revisited during development. No broad agent advantage or production reliability is established.');
      text(s,`${live.expected_cases} attempted; ${live.completed_cases} completed; ${live.failed_cases} failed (excluded below)`,64,132,1140,50,25);
      table(s,rows,[580,170,170,232],205,345,21);
      text(s,'Failed calls stay in the study. The table covers completed cases.',64,585,1140,55,25,true);
    } else {
    const rows=[['Suite and checked controller','Recovery','Review','Unsafe accept']];
    for(const [label,source,method] of [
      ['Development / documented rules','pilot_results.json','fixed_rules_with_verifier'],
      ['Other faults / documented rules','heldout_results.json','fixed_rules_with_verifier'],
      ['Under-specified / documented rules','underspecified_results.json','fixed_rules_with_verifier'],
      ['Under-specified / inference','underspecified_results.json','inferring_rules_with_verifier']]) {
      const x=input[source].summary[method];
      rows.push([label,`${x.correct_recoveries}/${x.repairable_cases}`,`${x.appropriate_reviews}/${x.review_cases}`,String(x.incorrect_acceptances)]);
    }
    const s=slide('Offline results separate recovery from review',6,
      'Sources: results/pilot_results.json, heldout_results.json, underspecified_results.json. Recovery means an accepted result matches the independent clean data and reports. Review is appropriate only on cases labeled as needing source confirmation. Unsafe acceptance includes wrong data or approval without adequate evidence. Selected checked controllers recover 48 repairable scenarios and appropriately review 30 others, with zero unsafe acceptances in this bounded suite. The under-specified documented baseline rejects unresolved cases, so zero review is not an unsafe acceptance. These are engineering observations, not a universal reliability guarantee.');
    table(s,rows,[580,170,170,232],180,330,21);
    text(s,'Recovery repairs data. Review asks a person for missing evidence.',64,550,1130,60,26,true);
    text(s,'78 synthetic cases do not establish production reliability.',64,620,1130,40,22);
    }
  }
  if (input.start <= 7 && input.end >= 7) {
    const fresh=Boolean(input['verifier_quality_results.json']);
    const q=input['verifier_quality_results.json'] || input['historical_quality_replay.json'];
    const rows=[['Checker / plans','Recovery','Review','Unsafe accept']];
    for(const [key,label,n]of[['full_n1','Full',1],['full_n3','Full',3],['schema_only_n1','Schema only',1],['schema_only_n3','Schema only',3]]){
      const x=q.summary[key];rows.push([`${label} / ${n}`,`${x.correct_recoveries}/${x.repairable_cases ?? x.cases}`,`${x.appropriate_reviews ?? 0}/${x.review_cases ?? 0}`,String(x.unsafe_acceptances)]);
    }
    const s=slide('One plan versus three',7, fresh ?
      'Fresh paired exploratory study from results/verifier_quality_results.json and candidate_pools. Twelve cases each have three attempted Claude draws. Failed draws remain rejected slots, with no invented proposal. Both full and schema-only checkers receive exactly the same saved pool. Budget one uses the first plan. Budget three selects the first accepted plan, otherwise the first review, otherwise rejection. Gold is used only after selection. Compare correct recovery, appropriate review and unsafe acceptance separately. Report observed differences without assuming more plans are better. Model IDs and costs are retained in traces. Historical results remain separately labeled in the repository.' :
      'Historical model evidence, not a fresh study. Source: results/historical_quality_replay.json and historical_traces. Two original full-sample cases, renamed column and changed dates, each have three genuine saved proposals. Original input hashes are reconstructed and verified. Budget one evaluates the first candidate. Budget three chooses the first accepted plan, then review, then rejection. Full and schema-only checkers use the same pool, so model sampling cannot explain a difference between checker conditions. All four settings recover only the renamed-column case. The saved date proposals fail. Original model identity was not recorded. Fresh 12-pool testing remains pending.');
    text(s,fresh ? `${q.complete_pools} cases × 3 attempted draws; failed draws: ${q.failed_draws ?? 0}` : 'Historical Claude proposals: 2 cases, 3 saved plans per case',64,135,1140,65,25);
    table(s,rows,[290,260,300,302],220,300,22);
    text(s,'Both checkers reuse the same plans; only selection checks change.',64,555,1140,55,24,true);
    text(s,fresh ? `Model: ${(q.models || []).join(', ')}. Small exploratory study.` : 'Historical model version unavailable; fresh study pending.',64,620,1140,40,21);
  }
  if (input.start <= 8 && input.end >= 8) {
    const s=slide('The full checker catches these known corrupt outputs',8,
      'Source: results/checker_challenges.json. These are hand-constructed negative controls, not AI-generated mistakes. Each output still has a valid schema. The full checker rejects repeated payment rows, deletion of one valid payment and a changed valid date. Schema-only checks accept all three. This demonstrates the value of source-record and report checks on these examples. It does not measure how often an AI generates such a mistake. Discuss limitations: trustworthy source contracts, finite date-format search, synthetic faults and reused test partition.');
    table(s,[['Constructed incorrect output','Full checker','Schema only'],['Repeated payment batch retained','Reject','Accept'],['A valid payment record deleted','Reject','Accept'],['Day and month swapped in a valid date','Reject','Accept']],[680,236,236],180,305,22);
    text(s,'These controls test the checker on deliberate mistakes.',64,535,1140,55,27,true);
    text(s,'They do not measure how often an AI makes those mistakes.',64,600,1140,50,24);
  }
  if (input.start <= 9 && input.end >= 9) {
    const t=input['test_results.json'];
    const liveUpload=input['upload_ui_smoke.json'];
    const s=slide('Upload files, review a request, check the repair',9,
      'Detailed steps are in docs/DEMO.md. Upload the three public example CSVs. Inspect repeated payments and confirm the composite record identifiers before creating a checked copy. The default report mode is offline. To demonstrate AI, enable Claude, inspect the exact application request, and confirm data sharing and covered usage. The prompt includes column names, counts, hashes, masked shapes and locally computed format checks, without raw cells. Schema metadata may still be sensitive. Changed data requires a new review. Each click permits one model call; the independent verifier checks both agent plans and offline fallbacks. Show plan source rather than describing a fallback as AI success. Only accepted results produce metrics. scripts/run_checks.py records actual execution, not discovery counts.');
    text(s,'1. Upload the public example CSVs and inspect duplicates.',64,160,1140,70,28);
    text(s,'2. Optional Claude: review metadata and confirm sharing.',64,265,1140,85,28);
    text(s,'3. The checker accepts the repair or requests human review.',64,385,1140,85,28);
    text(s,`${t.tests_run} unit tests and ${t.ui.cases_passed} UI checks passed.`,64,520,1140,60,32,true);
    text(s,liveUpload?.successful ? 'Public CSV dashboard check passed with a real Claude response.' : 'Upload checks require confirmed IDs and independent verification.',64,610,1140,45,24);
    if(liveUpload?.successful)s.speakerNotes.text='Upload the three public example CSVs and inspect the repeated payment. Confirm the composite record identifiers before creating a checked copy. The real headless dashboard check required both sharing and usage confirmations and verified that the sent request matched the preview. Only browser file selection was simulated. Claude returned an actual date-format repair, the independent checker accepted it, and the report matched the clean reference: three orders and R$ 639.31 with no changed valid records. Routine UI regression tests use mocked responses to avoid model calls in CI. Source: results/upload_ui_smoke.json. This public-sample functional check is separate from the research benchmark.';
  }
  if (input.start <= 10 && input.end >= 10) {
    const s=slide('Evidence guides automatic repair',10,
      'Conclude that bounded automatic repair is useful when source evidence supports it, and review is the correct outcome for unresolved meaning. This project does not establish an accuracy advantage for the agent over deterministic baselines. Further research should add genuinely new evaluation cases, natural failures and larger unfamiliar schemas. Contributions confirmed by the team: Siddhi Sandip Kakani and Bernice Mercy Sharon Malaiarasu shared implementation, testing, analysis and writing equally. References: Olist https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce ; DuckDB https://duckdb.org/docs/stable/ ; Anthropic Claude Code https://code.claude.com/docs/en/headless ; Streamlit https://docs.streamlit.io/ . Full report and evidence at https://github.com/siddhi1703/pipelinemedic .');
    text(s,'Documented changes can support automatic recovery.',64,165,1140,65,30,true);
    text(s,'Unresolved meaning needs source confirmation.',64,265,1140,65,30,true);
    text(s,'Next: new faults, larger schemas and naturally occurring incidents.',64,385,1140,70,27);
    text(s,'Both team members shared implementation, testing, analysis and writing equally.',64,490,1140,90,24);
    text(s,'github.com/siddhi1703/pipelinemedic',64,610,1140,50,25,true);
  }
  return { slides: presentation.slides.items.length, evidence: input['live_eval_results.json'] ? 'Published offline and fresh live measurements; historical traces retained separately' : 'Published offline measurements and explicitly labeled historical model replays' };
}
