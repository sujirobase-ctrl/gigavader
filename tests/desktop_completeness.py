"""Drive the packaged desktop UI against the local completeness corpus."""
import importlib.abc
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from PyInstaller.archive.readers import CArchiveReader
archive=CArchiveReader(sys.argv[1]);pyz=archive.open_embedded_archive('PYZ.pyz')
class PackagedModules(importlib.abc.MetaPathFinder,importlib.abc.Loader):
    def find_spec(self,fullname,path=None,target=None):
        if (fullname=='src' or fullname.startswith('src.')) and fullname in pyz.toc:
            return importlib.util.spec_from_loader(fullname,self,is_package=pyz.toc[fullname][0]==1)
    def create_module(self,spec): return None
    def exec_module(self,module):
        module.__file__=str(ROOT/(module.__name__.replace('.','/')+'.py'))
        exec(pyz.extract(module.__name__),module.__dict__)
sys.meta_path.insert(0,PackagedModules())
import webview
from src.desktop import DesktopAPI,DesktopController
from completeness_probe import run,wait_for

def asset(name):
    key=next(k for k in archive.toc if k.replace('\\','/')=='desktop_ui/'+name)
    return archive.extract(key).decode('utf-8')

def main():
    workspace=Path(tempfile.mkdtemp(prefix='buidl-completeness-desktop-'))
    controller=DesktopController(workspace/'state',default_destination=workspace/'downloads')
    window=webview.create_window('BUIDL — Completude de arquivos não explícitos',
        html=asset('template.html')+'<script>'+asset('app.js')+'</script></body></html>',
        js_api=DesktopAPI(controller),width=1180,height=820)
    controller.window=window
    result={}
    class Adapter:
        def invoke(self,expression):
            previous=controller.started
            window.evaluate_js(expression)
            wait_for(lambda:controller.started!=previous)
            wait_for(lambda:not controller._busy())
            wait_for(lambda:window.evaluate_js('S.state')==controller.state)
            assert controller.state!='error',(controller.error,list(controller.logs))
        def scan(self,url):
            config=dict(url=url,destination=str(workspace/'downloads'),workers=4,connections=2,retries=0,delay=0,flat=True,all_pages=True)
            self.invoke('fill('+json.dumps(config)+");tab('home');$('#vz').click()")
            assert controller.state=='gallery'
            wait_for(lambda:window.evaluate_js('S.items.length')==len(controller.rows))
        def catalog(self):
            return [dict(origin=m.origin_url or m.state_key,name=m.filename) for m,_ in controller.prepared.plan]
        def pages(self): return controller.scan_stats.get('pages')
        def download(self,ids,allow_failure=False):
            expression="tab('gallery');$('#enqa').click()" if ids is None else 'start('+json.dumps(ids)+')'
            self.invoke(expression)
            if not allow_failure: assert controller.state=='done',list(controller.logs)
        def retry(self):
            self.invoke("$('#b5').click()")
            assert controller.state=='done',list(controller.logs)
        def output(self): return controller.prepared.root
        def media_files(self): return [p for p in (workspace/'downloads').rglob('*') if p.is_file()]
        def skipped(self): return sum(r['status']=='skip' for r in controller.rows.values())
        def failed(self): return sum(r['status']=='fail' for r in controller.rows.values())
    def test():
        try:
            wait_for(lambda:window.evaluate_js("typeof api!=='undefined' && !!api"))
            result.update(run(Adapter(),'http://127.0.0.1:8877'))
        except Exception:
            import traceback
            result.update(passed=False,error=traceback.format_exc())
        finally:
            result['workspace']=str(workspace)
            out=Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/'dist/QA-Completude'
            out.mkdir(parents=True,exist_ok=True)
            (out/'desktop.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:v for k,v in result.items() if k!='phases'},ensure_ascii=False),flush=True)
            window.destroy()
    webview.start(test,gui='edgechromium',private_mode=True)
    return not result.get('passed')
if __name__=='__main__': raise SystemExit(main())
