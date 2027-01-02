"""Offline original-attempt proof fixtures; no network or publication."""
# cspell:words importlib urllib unstarted
import copy
import hashlib
import importlib.util
import io
import json
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace
import urllib.parse
import zipfile

spec=importlib.util.spec_from_file_location('unit_shadow',Path(__file__).with_name('ci-e2e-shadow-inputs.py'))
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


def fixture(observed=None):
    identity={'headSHA':'a'*40,'baseSHA':'b'*40,'testedSHA':'c'*40,'testedTree':'d'*40,'runId':'41449476925','repository':'farm-fe/farm','policy':module.impact.POLICY}
    if observed:
        identity.update(testedSHA=observed['testedSHA'],runId=str(observed['runId']))
    run={'id':int(identity['runId']),'run_attempt':2,'path':'.github/workflows/ci.yaml','event':'pull_request','head_sha':identity['headSHA'],'repository':{'id':1,'full_name':'farm-fe/farm'},'head_repository':{'id':1}}
    plan={**identity,'runAttempt':'1','mode':'shadow','skipAuthorized':False,'reuseAuthorized':False,'executionCells':module.impact.execution_cells('e2e')}
    plan['planHash']=module.impact.digest(plan)
    jobs={1:[],2:[]};items={};bodies={};calls=[]
    def add(number,name,attempt,value,member,step,job_name):
        body=io.BytesIO()
        with zipfile.ZipFile(body,'w') as archive:archive.writestr(member,json.dumps(value))
        raw=body.getvalue();bodies[number]=raw
        items[name]={'id':number,'name':name,'expired':False,'workflow_run':{'id':run['id']},'size_in_bytes':len(raw),'digest':'sha256:'+hashlib.sha256(raw).hexdigest(),'created_at':f'2026-11-02T0{attempt}:02:00Z'}
        job={'id':number+100,'run_id':run['id'],'name':job_name,'status':'completed','conclusion':'success','started_at':f'2026-11-02T0{attempt}:00:00Z','completed_at':f'2026-11-02T0{attempt}:04:00Z','steps':[{'name':step,'status':'completed','conclusion':'success','started_at':f'2026-11-02T0{attempt}:01:00Z','completed_at':f'2026-11-02T0{attempt}:03:00Z'}]}
        jobs[attempt].append(job)
        if attempt==1:jobs[2].append(copy.deepcopy(job))
    add(1,'impact-plan-'+identity['testedSHA']+'-1',1,plan,'plan.json','Upload fixed source impact plan','Incremental CI plan (shadow only)')
    for i,(cell,name,key,suffix) in enumerate(module.CELLS):
        attempt=2 if i % 2 else 1
        if observed:
            expected='impact-cell-'+identity['testedSHA']+'-'+key+'-'+suffix+'-2'
            attempt=2 if expected in {row['name'] for row in observed['observedReceipts']} else 1
        value={**identity,'runAttempt':str(attempt),'cell':cell,'jobKey':key,'workflowRef':'farm-fe/farm/.github/workflows/ci.yaml@refs/pull/2330/merge','schemaVersion':2,'planBound':False,'status':'executed-success','acceptanceInherited':False,'authoritativeJobIdentityVerified':False}
        value['observationHash']=module.impact.digest(value)
        add(i+2,'impact-cell-'+identity['testedSHA']+'-'+key+'-'+suffix+'-'+str(attempt),attempt,value,'receipt.json','Preserve actual cell receipt (shadow only)',name)
    class API:
        def get(self,route):
            calls.append(route)
            if '/attempts/' in route:
                attempt=int(route.split('/attempts/')[1].split('/')[0])
                return {'jobs':jobs[attempt]} if '/jobs?' in route else {**run,'run_attempt':attempt}
            if '/artifacts?' in route:
                name=urllib.parse.parse_qs(urllib.parse.urlsplit(route).query)['name'][0]
                return {'total_count':int(name in items),'artifacts':[items[name]] if name in items else []}
            return next(row for row in items.values() if row['id']==int(route.rsplit('/',1)[1]))
        def archive(self,number):return bodies[number]
    return API(),run,identity,jobs,items,bodies,calls


class Contracts(unittest.TestCase):
    def test_observed_attempt_two_names_and_inventory_replay(self):
        data=json.loads(Path(__file__).with_name('fixtures').joinpath('e2e-shadow-mixed-attempt-observation.json').read_text())
        self.assertEqual(len(data['observedReceipts']),23)
        self.assertEqual(data['requestedPlan'],'impact-plan-'+data['testedSHA']+'-2')
        data=copy.deepcopy(data)
        data['observedReceipts']=[{**row,'name':row['name'].replace('performance-contract-tests','platform-contract-tests').replace('performance-summary','execution-baseline')} for row in data['observedReceipts'] if '-performance-report-' not in row['name']]
        api,run,identity,jobs,items,bodies,calls=fixture(data)
        plan,rows,bindings=module.resolve(api,run,identity)
        actual={name for name in items if name.startswith('impact-cell-') and name.endswith('-2')}
        self.assertEqual(actual,{row['name'] for row in data['observedReceipts']})
        for _,producer,_,_ in module.CELLS:
            matches=[job for job in data['jobs'] if job['name']==producer or job['name'].endswith(' / '+producer)]
            # First page omits later aggregate/performance jobs; no invented evidence.
            if matches:self.assertEqual(len(matches),1)
        self.assertEqual(bindings['plannerAttempt'],1)
        self.assertTrue(data['limitations'])

    def test_summary_real_resolver_preserves_original_attempts(self):
        spec=importlib.util.spec_from_file_location('e2e_summary_test',Path(__file__).with_name('ci-impact-summary.py'))
        summary=importlib.util.module_from_spec(spec);spec.loader.exec_module(summary)
        api,run,identity,*_=fixture();resolved=module.resolve(api,run,identity)
        for fails in [False,True]:
            error=ValueError('receipt unavailable');error.shadow_plan=resolved[0]
            resolver=SimpleNamespace(current=mock.Mock(side_effect=error) if fails else mock.Mock(return_value=resolved))
            loader=SimpleNamespace(exec_module=lambda _:None)
            with tempfile.TemporaryDirectory() as tmp:
                target=Path(tmp)/'report.json'
                keys=['impact-plan','release-contract-tests','platform-contract-tests','call-rust-build-user','call-rust-build-release','check-native-candidate-assembly','examples-test','docs-acceptance','type-check','ts-test','execution-baseline']
                env={'CI_E2E_RESOLVE_ORIGINAL_ATTEMPTS':'true','CI_IMPACT_SCOPE':'e2e','CI_IMPACT_NEEDS':json.dumps({key:{'result':'success'} for key in keys})}
                with mock.patch.dict(os.environ,env),mock.patch.object(sys,'argv',['summary','--plan','unused','--output',str(target)]),mock.patch.object(summary.importlib.util,'spec_from_file_location',return_value=SimpleNamespace(loader=loader)),mock.patch.object(summary.importlib.util,'module_from_spec',return_value=resolver):
                    if fails:
                        with self.assertRaises(SystemExit):summary.main()
                    else:summary.main()
                report=json.loads(target.read_text())
                self.assertFalse(report['publicationAuthorized'])
                self.assertEqual(report['cellBindingsVerified'],not fails)
                if not fails:
                    self.assertEqual(report['originalProducerBindings']['plannerAttempt'],1)
                    self.assertEqual(report['originalProducerBindings']['consumerAttempt'],2)

    def test_observed_upload_timestamp_rejects_without_fixed_outputs(self):
        data=json.loads(Path(__file__).with_name('fixtures').joinpath('shadow-upload-timestamp-observation.json').read_text())
        bind=module.shared.execution.upload_binding
        with self.assertRaisesRegex(ValueError,'outside its fixed upload'):
            bind(data['job'],'Preserve actual cell receipt (shadow only)',data['artifact'])
        bind(data['job'],'Preserve actual cell receipt (shadow only)',data['artifact'],data['uploadLog'])
        for field in ['artifact_id','artifact_digest']:
            wrong=dict(data['uploadLog']);wrong[field]='wrong'
            with self.assertRaises(ValueError):bind(data['job'],'Preserve actual cell receipt (shadow only)',data['artifact'],wrong)

    def test_fixed_primary_upload_outputs_bind_delayed_artifact(self):
        api,run,identity,jobs,items,*_=fixture()
        outputs={}
        for abi,platform in [('linux-x64-gnu','LINUX'),('darwin-arm64','MACOS'),('win32-x64-msvc','WINDOWS')]:
            row={}
            for label,key in [('ts','ts-test'),('browser','examples-test')]:
                artifact=next(a for a in items.values() if ('-'+key+'-'+abi+'-') in a['name'])
                row.update({label+'_shadow_artifact_id':str(artifact['id']),label+'_shadow_artifact_digest':artifact['digest'][7:],label+'_shadow_run_attempt':artifact['name'].rsplit('-',1)[1]})
                row.update({label+'_artifact_id':str(artifact['id']+1000),label+'_artifact_digest':'a'*64,label+'_run_attempt':artifact['name'].rsplit('-',1)[1]})
            outputs['CI_SHADOW_UPLOADS_'+platform]=json.dumps(row)
        bindings=module.primary_upload_outputs(outputs)
        target=next(a for a in items.values() if '-ts-test-darwin-arm64-' in a['name'])
        target['created_at']='2026-11-05T05:06:04Z'
        for attempt in jobs.values():
            for job in attempt:
                if job['name']=='Primary macOS / Typescript Test (macos-latest)':
                    job['steps'][0].update(started_at='2026-11-05T05:06:02Z',completed_at='2026-11-05T05:06:03Z')
        with self.assertRaisesRegex(ValueError,'outside its fixed upload'):module.resolve(api,run,identity)
        _,_,proof=module.resolve(api,run,identity,upload_outputs=bindings)
        self.assertEqual(proof['cells']['ts-tests:darwin-arm64']['artifactId'],target['id'])
        for field,value in [('artifact_id','999999'),('artifact_digest','0'*64),('run_attempt','99')]:
            invalid=copy.deepcopy(bindings);invalid['ts-tests:darwin-arm64'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):module.resolve(api,run,identity,upload_outputs=invalid)
        for invalid in [{}, {'CI_SHADOW_UPLOADS_MACOS':'not-json'}, {**outputs,'CI_SHADOW_UPLOADS_MACOS':'{}'}]:
            with self.assertRaises((ValueError,KeyError)):module.primary_upload_outputs(invalid)
        invalid=copy.deepcopy(bindings);del invalid['ts-tests:darwin-arm64']
        with self.assertRaises(ValueError):module.resolve(api,run,identity,upload_outputs=invalid)
        for field in ['artifact_id','artifact_digest','run_attempt']:
            invalid=copy.deepcopy(outputs);row=json.loads(invalid['CI_SHADOW_UPLOADS_MACOS']);row['ts_shadow_'+field]='forged';invalid['CI_SHADOW_UPLOADS_MACOS']=json.dumps(row)
            with self.subTest(malformed=field),self.assertRaises(ValueError):module.primary_upload_outputs(invalid)
        saved=copy.deepcopy(jobs)
        for attempt in jobs.values():
            for job in attempt:
                if job['name']=='Primary macOS / Typescript Test (macos-latest)':job['name']='Untrusted job'
        with self.assertRaises(ValueError):module.resolve(api,run,identity,upload_outputs=bindings)
        jobs.clear();jobs.update(saved)
        for attempt in jobs.values():
            for job in attempt:
                if job['name']=='Primary macOS / Typescript Test (macos-latest)':job['steps'][0]['conclusion']='failure'
        with self.assertRaisesRegex(ValueError,'upload did not succeed'):module.resolve(api,run,identity,upload_outputs=bindings)

    def test_primary_upload_wiring_uses_fixed_action_outputs(self):
        # Planner runs these Python contracts before installing JS dependencies.
        root=Path(__file__).resolve().parents[1]
        action=(root/'.github/actions/ci-impact-cell/action.yml').read_text()
        self.assertIn('id: receipt-upload\n      uses: actions/upload-artifact@v4',action)
        for field in ['artifact-id','artifact-digest']:
            self.assertIn('value: ${{ steps.receipt-upload.outputs.'+field+' }}',action)
        primary=(root/'.github/workflows/ci-primary-platform.yaml').read_text()
        caller=(root/'.github/workflows/ci.yaml').read_text().split('  impact-summary:',1)[1].split('  release-contract-tests:',1)[0]
        for label,job in [('ts','ts-test'),('browser','examples-test')]:
            for field in ['artifact_id','artifact_digest','run_attempt']:
                self.assertIn(label+'_shadow_'+field+':\n        value: ${{ jobs.'+job+'.outputs.shadow_'+field+' }}',primary)
        self.assertEqual(primary.count('id: shadow-upload\n'),2)
        for platform in ['linux','macos','windows']:
            self.assertIn('primary-'+platform,caller.split('needs: [',1)[1].split(']',1)[0])
            marker='CI_SHADOW_UPLOADS_'+platform.upper()+': >-\n'
            self.assertEqual(caller.count(marker),1)
            block=caller.split(marker,1)[1].split('\n          CI_',1)[0]
            pattern=r'"([a-z_]+)":\$\{\{ toJSON\(needs\.primary-'+platform+r"\.outputs\.([a-z_]+) \|\| ''\) \}\}"
            pairs=re.findall(pattern,block)
            expected={label+'_'+prefix+field for label in ('ts','browser')
                      for prefix in ('','shadow_') for field in ('artifact_id','artifact_digest','run_attempt')}
            self.assertEqual(len(pairs),12)
            self.assertEqual(dict(pairs),{field:field for field in expected})
            self.assertNotIn('toJSON(needs.primary-'+platform+'.outputs)',caller)

    def test_complete_mixed_attempt_inventory(self):
        api,run,identity,jobs,items,bodies,calls=fixture()
        plan,rows,bindings=module.resolve(api,run,identity)
        self.assertEqual(len(rows),24)
        self.assertEqual(plan['runAttempt'],'1')
        self.assertEqual(bindings['plannerAttempt'],1)
        self.assertEqual({row['runAttempt'] for row in rows},{'1','2'})
        self.assertEqual(sorted(row['cell'] for row in rows),sorted(module.impact.execution_cells('e2e')))
        self.assertFalse(any('impact-plan-' in call and call.endswith('-2') for call in calls))

    def test_latest_failure_cancel_skip_unstarted_and_carried_id_reject(self):
        for defect in ['failure','cancelled','skipped','unstarted','carried-id']:
            api,run,identity,jobs,*_=fixture()
            if defect=='carried-id':jobs[2][0]['id']+=1000
            elif defect=='unstarted':jobs[2][1]['started_at']=None
            else:jobs[2][1]['conclusion']=defect
            with self.assertRaises(ValueError):module.resolve(api,run,identity)

    def test_fork_pull_request_reads_its_own_run(self):
        api,run,identity,*_=fixture()
        run['head_repository']={'id':2}
        plan,rows,_=module.resolve(api,run,identity)
        self.assertEqual(len(rows),len(module.CELLS))

    def test_missing_each_artifact_rejects(self):
        for index in range(len(module.CELLS) + 1):
            api,run,identity,jobs,items,*_=fixture()
            del items[list(items)[index]]
            with self.assertRaises(ValueError) as error:module.resolve(api,run,identity)
            self.assertEqual(hasattr(error.exception,'shadow_plan'),index!=0)

    def test_identity_digest_upload_and_source_reject(self):
        for defect in ['source','tree','attempt','workflow','digest','upload','run']:
            api,run,identity,jobs,items,bodies,_=fixture()
            if defect=='upload':
                jobs[1][1]['steps'][0]['conclusion']='failure'
                jobs[2][1]['steps'][0]['conclusion']='failure'
            elif defect=='run':run.update(event='push',head_repository={'id':2})
            else:
                artifact=list(items.values())[1];number=artifact['id']
                with zipfile.ZipFile(io.BytesIO(bodies[number])) as archive:row=json.loads(archive.read('receipt.json'))
                field={'source':'headSHA','tree':'testedTree','attempt':'runAttempt','workflow':'workflowRef','digest':'observationHash'}[defect]
                row[field]='wrong'
                if defect!='digest':row['observationHash']=module.impact.digest({k:v for k,v in row.items() if k!='observationHash'})
                out=io.BytesIO()
                with zipfile.ZipFile(out,'w') as archive:archive.writestr('receipt.json',json.dumps(row))
                bodies[number]=out.getvalue();artifact['size_in_bytes']=len(bodies[number]);artifact['digest']='sha256:'+hashlib.sha256(bodies[number]).hexdigest()
            with self.assertRaises(ValueError):module.resolve(api,run,identity)

    def test_production_current_authenticates_plan_before_observation_shapes(self):
        for defect in [None, 'empty-cell', 'null-cell', 'missing-cell', 'extra-cell', 'wrong-digest', 'future-attempt', 'failed-producer', 'bad-planner', 'missing-planner']:
            with self.subTest(defect=defect):
                api,run,identity,jobs,items,bodies,calls=fixture()
                for attempt, rows in jobs.items():
                    for job in rows: job.update(run_attempt=attempt, head_sha=run['head_sha'])
                values={}
                for cell,producer,key,suffix in [('planner','Incremental CI plan (shadow only)','', ''), *module.CELLS]:
                    artifact=next(a for a in items.values() if a['name'].startswith('impact-plan-') if cell=='planner') if cell=='planner' else next(a for a in items.values() if '-'+key+'-'+suffix+'-' in a['name'])
                    values[cell]={'artifact_id':str(artifact['id']),'artifact_digest':artifact['digest'][7:],'run_attempt':artifact['name'].rsplit('-',1)[1]}
                cell='native-assembly'
                if defect=='empty-cell': values[cell]={key:'' for key in values[cell]}
                elif defect=='null-cell': values[cell]=None
                elif defect=='missing-cell': del values[cell]
                elif defect=='extra-cell': values['unreviewed']=values[cell]
                elif defect=='wrong-digest': values[cell]['artifact_digest']='0'*64
                elif defect=='future-attempt': values[cell]['run_attempt']='3'
                elif defect=='failed-producer':
                    for job in jobs[2]:
                        if job['name']=='Check declared native inputs (not ABI execution)': job['conclusion']='failure'
                elif defect=='bad-planner': values['planner']['artifact_digest']='0'*64
                elif defect=='missing-planner': del values['planner']
                with tempfile.TemporaryDirectory() as tmp:
                    event=Path(tmp)/'event.json'; event.write_text(json.dumps({'pull_request':{'head':{'sha':identity['headSHA']},'base':{'sha':identity['baseSHA']}}}))
                    env={'GITHUB_ACTIONS':'true','GITHUB_JOB':'impact-summary','CI_IMPACT_SCOPE':'e2e','GITHUB_EVENT_PATH':str(event),'GITHUB_SHA':identity['testedSHA'],'GITHUB_RUN_ID':identity['runId'],'GITHUB_RUN_ATTEMPT':'2','GITHUB_REPOSITORY':identity['repository'],'GITHUB_REPOSITORY_ID':'1','GH_TOKEN':'fixture','CI_E2E_UPLOADS':json.dumps(values)}
                    def git(*args): return (identity['testedTree'] if args[-1]=='HEAD^{tree}' else identity['testedSHA']).encode()
                    with mock.patch.object(module.impact,'git',side_effect=git),mock.patch.object(module.shared.execution.evidence.transport_module,'GitHubReadOnly',return_value=api):
                        if defect is None:
                            plan,rows,binding=module.current(env)
                            self.assertEqual(len(rows),24);self.assertEqual(binding['plannerAttempt'],1);self.assertEqual(binding['consumerAttempt'],2)
                        else:
                            with self.assertRaises(ValueError) as caught:module.current(env)
                            authenticated=hasattr(caught.exception,'shadow_plan')
                            self.assertEqual(authenticated,defect not in ['bad-planner','missing-planner'])
                            if authenticated:
                                self.assertEqual(caught.exception.shadow_plan['testedSHA'],identity['testedSHA'])
                                self.assertEqual(caught.exception.shadow_plan['runAttempt'],'1')
                                spec=importlib.util.spec_from_file_location('diagnostic',Path(__file__).with_name('ci-impact-receipt.py'))
                                diagnostic=importlib.util.module_from_spec(spec);spec.loader.exec_module(diagnostic)
                                report=diagnostic.report_error('read-observations',caught.exception)
                                if defect in ['missing-cell','extra-cell']:
                                    self.assertEqual(report['resolutionStep'],'validate-observation-inventory')

if __name__=='__main__':unittest.main()
