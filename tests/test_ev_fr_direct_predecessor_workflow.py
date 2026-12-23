import hashlib,json,os,pathlib,subprocess,tempfile,textwrap,zipfile
y=pathlib.Path('.github/workflows/ev-fr-native-auto.yml').read_text()
body=y.split('      - name: Recover prior same-workflow native checkpoint, safely replay if absent\n',1)[1].split('      - name: Replay genuine saved source',1)[0].split('        run: |\n',1)[1]
shell=textwrap.dedent(body)
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d); archive=p/'fixture.zip'
 with zipfile.ZipFile(archive,'w') as z:
  z.writestr('state/national-fr-live-national-20261222-01.json','{"checkpoint":"exact"}')
  z.writestr('admission.json','{"publication":false}')
 gh=p/'gh'
 gh.write_text("""#!/bin/bash
case "$*" in
  *actions/artifacts/123/zip) cat "$FIXTURE";;
  *actions/runs/99/artifacts*) echo '0';;
  *) echo unexpected-fallback >&2; exit 1;;
esac
""")
 gh.chmod(0o755)
 e=os.environ|{'PATH':str(p)+':'+os.environ['PATH'],'RUNNER_TEMP':str(p),'GITHUB_REF':'refs/heads/main','GITHUB_REPOSITORY':'fixture/repository','GITHUB_OUTPUT':str(p/'out'),'VERIFIED_PREDECESSOR':json.dumps({'run':99,'artifact':123,'digest':hashlib.sha256(archive.read_bytes()).hexdigest()}),'FIXTURE':str(archive)}
 subprocess.run(['bash','-n'],input=shell,text=True,check=True)
 result=subprocess.run(['bash','-c',shell],env=e,text=True,capture_output=True,check=True)
 assert 'Recovered exact authenticated predecessor checkpoint: run=99 artifact=123' in result.stdout
 assert (p/'auto/state/national-fr-live-national-20261222-01.json').read_text()=='{"checkpoint":"exact"}'
 assert not (p/'auto/admission.json').exists()
 assert 'probe_needed=true' in (p/'out').read_text()
 print('Exact digest-bound direct restoration, no completed-list fallback or admission imported')
