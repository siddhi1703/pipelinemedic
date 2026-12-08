"""Record actual test execution instead of counting discovered tests as passes."""
import argparse,contextlib,io,json,subprocess,sys,time,unittest
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
p=argparse.ArgumentParser();p.add_argument('--ui',action='store_true');p.add_argument('--output',default='artifacts/test_results.json');a=p.parse_args()
start=time.perf_counter();log=io.StringIO()
with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
 suite=unittest.TestLoader().discover(str(ROOT/'tests'))
 result=unittest.TextTestRunner(stream=log,verbosity=1).run(suite)
ui={'executed':False,'successful':None,'cases_passed':0}
if a.ui:
 suites=[]
 for name in ['ui_smoke.py','upload_ui_smoke.py']:
  r=subprocess.run([sys.executable,str(ROOT/'tests'/name)],cwd=ROOT,capture_output=True,text=True)
  suites.append({'name':name,'successful':r.returncode==0,'cases_passed':sum(line.startswith('ok  ') for line in r.stdout.splitlines())})
  log.write(r.stdout);log.write(r.stderr)
 ui={'executed':True,'successful':all(s['successful'] for s in suites),'cases_passed':sum(s['cases_passed'] for s in suites),'suites':suites}
sha=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip()
out={'created_at_utc':datetime.now(timezone.utc).isoformat(),'source_commit':sha,'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),
 'successful':result.wasSuccessful() and (not a.ui or ui['successful']),'seconds':time.perf_counter()-start,'ui':ui}
path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(out,indent=2))
path.with_suffix('.log').write_text(log.getvalue().replace(str(ROOT),'<repository>'))
print(json.dumps(out,indent=2))
raise SystemExit(0 if out['successful'] else 1)
