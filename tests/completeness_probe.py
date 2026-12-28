"""Shared assertions for packaged desktop and actual Android runtime."""
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import requests

def wait_for(condition, timeout=120):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if condition(): return
        time.sleep(.05)
    raise AssertionError('Timed out waiting for test operation')

def inspect_files(directory, expected):
    files=[p for p in Path(directory).rglob('*') if p.is_file() and not p.name.startswith('.') and not p.name.endswith(('.part','.tmp','.json','.chunk'))]
    actual=[dict(name=p.name,size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files]
    assert Counter(x['sha256'] for x in actual)==Counter(x['sha256'] for x in expected),dict(expected=len(expected),actual=len(actual),files=actual)
    assert sum(x['size'] for x in actual)==sum(x['size'] for x in expected)
    assert not list(Path(directory).rglob('*.part'))
    return dict(count=len(actual),bytes=sum(x['size'] for x in actual),hashes_match=True,files=actual)

def run(adapter,base):
    manifest=requests.get(base+'/manifest.json',timeout=10).json()
    expected=manifest['items'];expected_paths={x['path'] for x in expected}
    report=dict(expected=len(expected),pages=manifest['pages'],links=manifest['links'],phases=[])
    def phase(name,**data):
        report['phases'].append(dict(name=name,**data));print('PASS '+name,flush=True)
    try:
        adapter.scan(base+'/threads/completeness/normal')
        found=adapter.catalog()
        actual={urlsplit(x['origin']).path for x in found}
        assert actual==expected_paths and len(found)==64,dict(found=len(found),missing=sorted(expected_paths-actual),extra=sorted(actual-expected_paths))
        assert adapter.pages()==8,adapter.pages()
        phase('analysis',found=len(found),missing=0,extra=0,duplicates=0,pages=adapter.pages())
        assert not adapter.media_files()
        selected=[0,1,15,31,62,63]
        selected_paths={urlsplit(found[i]['origin']).path for i in selected}
        adapter.download(selected)
        phase('selected_download',**inspect_files(adapter.output(),[x for x in expected if x['path'] in selected_paths]))
        adapter.download(None)
        phase('download_all',**inspect_files(adapter.output(),expected))
        def transfers():
            return Counter(x['path'] for x in requests.get(base+'/stats.json',timeout=10).json() if x['path'].startswith('/media/'))
        before=transfers()
        adapter.download(None)
        assert before==transfers(),'Completed media was requested again'
        phase('repeat_without_duplicates',additional_media_requests=0,**inspect_files(adapter.output(),expected))
        requests.get(base+'/control/fail-on',timeout=10).raise_for_status()
        adapter.scan(base+'/threads/completeness/failure')
        adapter.download(None,allow_failure=True)
        assert adapter.failed()==1,adapter.failed()
        phase('failure_is_reported',failed=1,**inspect_files(adapter.output(),[x for x in expected if x['path']!=manifest['fail_path']]))
        requests.get(base+'/control/fail-off',timeout=10).raise_for_status()
        adapter.retry()
        phase('retry_recovers_missing_file',**inspect_files(adapter.output(),expected))
        report['passed']=True
    except Exception:
        import traceback
        report['passed']=False;report['error']=traceback.format_exc()
    finally: requests.get(base+'/control/fail-off',timeout=10)
    return report

class MobileAdapter:
    def __init__(self,engine): self.engine=engine
    def snapshot(self): return json.loads(self.engine.snapshot())
    def finish(self):
        wait_for(lambda:not self.snapshot()['busy'])
        assert self.snapshot()['state']!='error',self.snapshot()
    def scan(self,url):
        self.engine.scan(json.dumps(dict(url=url,workers=4,connections=2,max_retries=0,delay=0,flat=True,all_pages=True)),True)
        self.finish();assert self.snapshot()['state']=='ready',self.snapshot()
    def catalog(self): return json.loads(self.engine.items())
    def pages(self): return self.snapshot()['scan_stats'].get('pages')
    def download(self,ids,allow_failure=False):
        self.engine.download(self.engine.queue_id,json.dumps(ids));self.finish()
        if not allow_failure: assert self.snapshot()['state']=='done',self.snapshot()
    def retry(self):
        ids=[i for i,r in enumerate(self.engine.rows) if r['status']=='failed']
        self.engine.download(self.engine.queue_id,json.dumps(ids),True);self.finish()
        assert self.snapshot()['state']=='done',self.snapshot()
    def output(self): return self.engine.prepared.root
    def media_files(self): return [p for p in Path(self.engine.download_dir).rglob('*') if p.is_file()]
    def skipped(self): return self.snapshot()['skipped']
    def failed(self): return self.snapshot()['failed']

def run_mobile(engine,base): return json.dumps(run(MobileAdapter(engine),base),ensure_ascii=False)
