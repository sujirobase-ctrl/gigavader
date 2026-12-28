"""Exact EXE UI bridge against shared 12-page / 64-file manifest corpus."""
import hashlib
import json
import sys
import tempfile
import time
import traceback
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import requests
from desktop_completeness import ROOT,DesktopAPI,DesktopController,asset,webview

BASE='http://127.0.0.1:8878'
OUT=Path(sys.argv[2]);OUT.mkdir(parents=True,exist_ok=True)

def main():
    work=Path(tempfile.mkdtemp(prefix='desktop-eta-64-'))
    controller=DesktopController(work/'state',default_destination=work/'downloads')
    window=webview.create_window('BUIDL — Conferência de 12 páginas e 64 arquivos',html=asset('template.html')+'<script>'+asset('app.js')+'</script></body></html>',js_api=DesktopAPI(controller),width=1180,height=820)
    controller.window=window;report=dict(cases=[],passed=False)
    def js(code):return window.evaluate_js(code)
    def wait(condition,timeout=60):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if js(condition):return
            time.sleep(.1)
        raise AssertionError(condition+' '+controller.error)
    def capture(name):
        from System import Func,Object
        from System.IO import MemoryStream
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        js("$('#toast').style.display='none'");stream=MemoryStream()
        task=window.native.webview.Invoke(Func[Object](lambda:window.native.webview.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream)))
        task.GetAwaiter().GetResult();(OUT/(name+'.png')).write_bytes(bytes(stream.ToArray()));stream.Dispose()
    def run():
        try:
            manifest=requests.get(BASE+'/manifest.json',timeout=10).json()['items']
            paths={x['path'] for x in manifest}
            wait("typeof api!=='undefined' && !!api")
            for case in ['desktop-window','desktop-growing','desktop-small','desktop-large']:
                pages=2 if case.endswith('small') else 22 if case.endswith('large') else 12
                earlier=len([v for v in requests.get(BASE+'/stats.json',timeout=10).json() if v['case']==case])
                settings=dict(url=BASE+'/threads/'+case,destination=str(work/'downloads'),all_pages=True,workers=4,connections=2,retries=0,delay=0,flat=True)
                start=time.monotonic();trace=[];first_partial=None;selected=False;saw_thumbnail=False;gallery_visible=False;blocked=False;generation=None
                js('fill('+json.dumps(settings)+");tab('home');$('#vz').click()")
                wait("S.state==='scanning'")
                end=time.monotonic()+90
                while time.monotonic()<end:
                    item=js("({state:S.state,scan:S.scan||{},estimate:$('#active-estimate').textContent,subtitle:$('#active-subtitle').textContent,percent:$('#active-pct').textContent,count:S.items.length,generation:S.generation,visible:!$('#v-pick').hidden && !$('#t-novo').hidden,complete:S.catalogComplete,downloadsDisabled:$('#enq').disabled && $('#enqa').disabled,thumbnails:document.querySelectorAll('#gal img').length})")
                    if item['state']!='scanning':break
                    item['t']=round(time.monotonic()-start,2);trace.append(item);time.sleep(.1)
                    if 0<item['count']<64:
                        if first_partial is None:
                            first_partial=item['t'];generation=item['generation']
                            try:controller.download()
                            except ValueError as error:blocked='parcial' in str(error)
                        assert item['generation']==generation
                        assert item['downloadsDisabled'] and not item['complete']
                        gallery_visible=gallery_visible or item['visible']
                        saw_thumbnail=saw_thumbnail or item['thumbnails']>0
                    if item['count']>=18 and item['count']<50 and item['visible'] and not selected:
                        js("$('#dv').click();document.querySelectorAll('#gal .ck')[0].click();document.querySelectorAll('#gal .ck')[1].click();$('#pv2').click();$('#sq').value='arquivo-';$('#sq').dispatchEvent(new Event('input'));$('#pv2').click()")
                        selected=True;capture(case+'-galeria-parcial')
                duration=time.monotonic()-start
                wait("S.state==='gallery' && S.items.length===64")
                found={urlsplit(m.origin_url or m.state_key).path for m,_ in controller.prepared.plan}
                assert found==paths and len(controller.prepared.plan)==64
                assert first_partial is not None and first_partial<duration and gallery_visible and saw_thumbnail and blocked
                assert selected and js("S.sel.size===2 && S.sel.has(0) && S.sel.has(1) && $('#sq').value==='arquivo-' && S.pg===1")
                assert js("$('#fh').options.length===3 && !$('#catalog-progress').getClientRects().length && S.catalogComplete")
                visited=[v['page'] for v in requests.get(BASE+'/stats.json',timeout=10).json() if v['case']==case][earlier:]
                assert visited==list(range(1,pages+1)),visited
                if pages>2:assert any('Restante: ~' in v['estimate'] for v in trace)
                assert all(v['percent']!='100%' for v in trace)
                if case.endswith('window'):
                    assert any(v['scan'].get('pages_total')==0 and 'total ainda não confirmado' in v['subtitle'] for v in trace)
                elif case.endswith('growing'):assert any(v['scan'].get('pages_total')==7 for v in trace) and any(v['scan'].get('pages_total')==12 for v in trace)
                js("tab('gallery');$('#enqa').click()")
                wait("S.state==='done'")
                files=[p for p in controller.prepared.root.rglob('*') if p.is_file() and not p.name.startswith('.') and not p.name.endswith(('.json','.part','.tmp'))]
                actual=[dict(name=p.name,size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files]
                assert Counter(v['sha256'] for v in actual)==Counter(v['sha256'] for v in manifest)
                assert not list(controller.prepared.root.rglob('*.part'))
                coverage=controller.coverage_report(pages)
                assert coverage['attempted']==64 and coverage['counts']=={'completed':64},coverage
                assert [p['number'] for p in coverage['pages']]==list(range(1,pages+1))
                assert all(p['status']=='read' for p in coverage['pages'])
                js("tab('down');$('#coverage-open').click()")
                wait("!$('#coverage-modal').hidden && $('#coverage-page').options.length==="+str(pages))
                js("$('#coverage-page').value='"+str(pages)+"';$('#coverage-page').dispatchEvent(new Event('change'))")
                wait("$('#coverage-text').textContent.startsWith('Página "+str(pages)+":')")
                assert js("$('#coverage-text').textContent.includes('GET')")
                assert js("$('#coverage-text').getBoundingClientRect().bottom < innerHeight && $('#coverage-text').getBoundingClientRect().height>100")
                capture(case+'-conferencia')
                js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
                assert js("$('#coverage-modal').hidden")
                report['cases'].append(dict(coverage=coverage,coverage_ui=True,case=case,pages=pages,found=64,downloaded=len(files),missing=0,hashes_match=True,scan_seconds=round(duration,2),first_partial_seconds=first_partial,progressive_gallery_visible=True,thumbnails_during_scan=True,selection_filter_and_page_preserved=True,late_host_filter_updated=True,partial_download_blocked=blocked,trace=trace,files=actual))
                print(f'PASS {case}: {pages}/{pages} páginas, 64/64 arquivos, SHA-256 correto',flush=True)
            report['passed']=True
        except Exception:report['error']=traceback.format_exc();print(report['error'],flush=True)
        finally:
            (OUT/'desktop-64.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            window.destroy()
    webview.start(run,gui='edgechromium',private_mode=True)
    return not report['passed']
if __name__=='__main__':raise SystemExit(main())
