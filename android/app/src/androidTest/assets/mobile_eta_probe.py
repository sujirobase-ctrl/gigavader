"""Run HTTP scans in the exact Android runtime and retain time-series evidence."""
import hashlib
import json
import time
import traceback
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import requests

def run(engine,base):
    report=dict(cases=[],passed=False)
    try:
        expected=requests.get(base+'/manifest.json',timeout=10).json()['items']
        paths={x['path'] for x in expected}
        for case in ['android-window','android-growing','android-small','android-large']:
            pages=2 if case.endswith('small') else 22 if case.endswith('large') else 12
            trace=[];start=time.monotonic()
            engine.scan(json.dumps(dict(url=base+'/threads/'+case,all_pages=True,workers=4,connections=2,retries=0,delay=0,flat=True)),True)
            while engine.busy and time.monotonic()-start<90:
                snap=json.loads(engine.snapshot());trace.append(dict(t=round(time.monotonic()-start,2),state=snap['state'],message=snap['message'],scan=snap['scan_stats'],estimate=snap['scan_progress']))
                time.sleep(.1)
            snap=json.loads(engine.snapshot());assert not snap['busy'] and snap['state']=='ready',snap
            found=json.loads(engine.items());assert len(found)==64 and {urlsplit(x['origin']).path for x in found}==paths
            assert snap['scan_stats']['pages']==snap['scan_stats']['page_last']==pages
            visited=[x['page'] for x in requests.get(base+'/stats.json',timeout=10).json() if x['case']==case]
            assert visited==list(range(1,pages+1)),visited
            if pages>2:assert any(x['estimate'].get('eta_seconds') is not None for x in trace),trace
            assert all(x['estimate'].get('percent')!=100 for x in trace)
            if case.endswith('window'):
                assert any(x['scan'].get('page') in (1,2,3) and x['scan'].get('pages_total')==0 and 'total ainda não confirmado' in x['message'] for x in trace)
            elif case.endswith('growing'):
                assert any(x['scan'].get('pages_total')==7 for x in trace) and any(x['scan'].get('pages_total')==12 for x in trace)
            before=json.loads(engine.coverage_report(pages))
            assert before['attempted']==0 and before['total_files']==64
            assert [p['number'] for p in before['pages']]==list(range(1,pages+1))
            assert all(p['status']=='read' for p in before['pages'])
            observed_duration=time.monotonic()-start
            estimates=[dict(at=x['t'],remaining=x['estimate']['eta_seconds'],predicted_finish=round(x['t']+x['estimate']['eta_seconds'],2)) for x in trace if x['estimate'].get('eta_seconds') is not None]
            engine.download(engine.queue_id,'null')
            end=time.monotonic()+90
            while engine.busy and time.monotonic()<end:time.sleep(.1)
            final=json.loads(engine.snapshot());assert not final['busy'] and final['state']=='done' and final['failed']==0,final
            files=[p for p in engine.prepared.root.rglob('*') if p.is_file() and not p.name.startswith('.') and not p.name.endswith(('.json','.part','.tmp'))]
            actual=[dict(name=p.name,size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files]
            assert Counter(x['sha256'] for x in actual)==Counter(x['sha256'] for x in expected)
            assert not list(engine.prepared.root.rglob('*.part'))
            coverage=json.loads(engine.coverage_report(pages))
            assert coverage['attempted']==64 and coverage['counts']=={'completed':64},coverage
            assert 'Solicita' in coverage['text'] and 'GET' in coverage['text']
            report['cases'].append(dict(coverage=coverage,case=case,pages=pages,found=64,downloaded=len(files),hashes_match=True,missing=0,scan_seconds=round(observed_duration,2),estimates=estimates,trace=trace,files=actual))
        report['passed']=True
    except Exception:report['error']=traceback.format_exc()
    return json.dumps(report,ensure_ascii=False)
