"""Exercise selection and the Windows clipboard using the packaged EXE assets."""
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from desktop_completeness import DesktopAPI,DesktopController,asset,webview

out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
controller=DesktopController(Path(tempfile.mkdtemp(prefix='buidl-copy-')))
coverage=controller.coverage
coverage.reset('https://example.invalid/threads/copy','Página sintética')
post=SimpleNamespace(page_number=1,post_id='1',label='post-1')
coverage.post(post,[],[f'https://example.invalid/referência/{i}' for i in range(500)])
coverage.finish_scan('complete')
window=webview.create_window('BUIDL — Teste de cópia',html=asset('template.html')+'<script>'+asset('app.js')+'</script></body></html>',js_api=DesktopAPI(controller),width=1180,height=820)
controller.window=window
report=dict(passed=False)

def run():
    from System import Action,Func,Object
    from System.Windows.Forms import Clipboard
    end=time.monotonic()+15
    while window.native is None and time.monotonic()<end:time.sleep(.1)
    previous=window.native.Invoke(Func[Object](lambda:Clipboard.GetDataObject()))
    def js(code):return window.evaluate_js(code)
    def wait(code):
        end=time.monotonic()+15
        while time.monotonic()<end:
            if js(code):return
            time.sleep(.1)
        raise AssertionError(code)
    try:
        wait("typeof api!=='undefined' && !!api")
        js("tab('down');$('#coverage-open').click()")
        wait("$('#coverage-text').textContent.includes('post-1')")
        assert js("getComputedStyle($('#coverage-summary')).userSelect==='text' && getComputedStyle($('#coverage-text')).userSelect==='text'")
        assert js("!$('#coverage-text').textContent.includes('/499')")
        js("var range=document.createRange();range.selectNodeContents($('#coverage-summary'));getSelection().removeAllRanges();getSelection().addRange(range)")
        assert js("getSelection().toString().includes('Thread:')")
        for paginated in (False,True):
            if paginated:
                js("$('#coverage-next').click()")
                wait("$('#coverage-text').textContent.includes('/200')")
            js("$('#coverage-copy').click()")
            wait("!$('#coverage-copy').disabled && $('#toast').textContent.includes('Página copiada.')")
            copied=window.native.Invoke(Func[Object](lambda:Clipboard.GetText()))
            assert str(copied)==coverage.copy_text(1)
            assert '/499' in str(copied)
        from System.IO import MemoryStream
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        stream=MemoryStream()
        task=window.native.webview.Invoke(Func[Object](lambda:window.native.webview.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream)))
        task.GetAwaiter().GetResult();(out/'desktop-copy.png').write_bytes(bytes(stream.ToArray()));stream.Dispose()
        report.update(passed=True,selectable=True,clipboard_exact=True,complete_page_500_references=True,works_after_pagination=True)
    except Exception:report['error']=traceback.format_exc();print(report['error'],flush=True)
    finally:
        window.native.Invoke(Action(lambda:Clipboard.SetDataObject(previous,True) if previous is not None else Clipboard.Clear()))
        (out/'desktop-copy.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window.destroy()

webview.start(run,gui='edgechromium',private_mode=True)
raise SystemExit(0 if report['passed'] else 1)
