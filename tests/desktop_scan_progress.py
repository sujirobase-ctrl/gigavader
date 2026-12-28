"""Packaged WebView2 + real local 12-page HTTP scans + controlled ETA states."""
import hashlib
import io
import json
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

# Reuse the archive module loader, so the test executes the delivered EXE code.
from desktop_completeness import ROOT,DesktopAPI,DesktopController,asset,webview
from PIL import Image

OUT=Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/'dist/Final/Validacao/PrevisaoEXE'
image=io.BytesIO();Image.new('RGB',(48,32),'#6342d6').save(image,'JPEG');PHOTO=image.getvalue()
VISITS=[]

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_GET(self):
        path=urlsplit(self.path).path
        if path.startswith('/threads/'):
            parts=path.strip('/').split('/');case=parts[1]
            page=int(parts[2][5:]) if len(parts)>2 else 1
            VISITS.append((case,page));time.sleep(.45)
            window=''.join(f'<li class="pageNav-page"><a href="/threads/{case}/page-{n}">{n}</a></li>' for n in range(page,min(12,page+6)+1))
            end=7 if case=='growing' and page<4 else 12
            last=f'<a class="pageNav-jump--last" href="/threads/{case}/page-{end}">{end}</a>' if case=='growing' or page>=4 else ''
            more=f'<a class="pageNav-jump--next" href="/threads/{case}/page-{page+1}">Próxima</a>' if page<12 else ''
            base=f'http://127.0.0.1:{self.server.server_port}'
            body=(f'<h1 class="p-title-value">Teste local de 12 páginas — {case}</h1><ul>{window}</ul>{last}{more}'
                  f'<article class="message" id="post-{page}"><div class="message-body"><a href="{base}/media/{page}.jpg">Arquivo {page}</a></div></article>').encode()
            mime='text/html; charset=utf-8'
        elif path.startswith('/media/'):
            body,mime=PHOTO,'image/jpeg'
        else:
            self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='buidl-exe-eta-'))
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    controller=DesktopController(work/'state',default_destination=work/'downloads')
    window=webview.create_window('BUIDL — Testes de previsão',html=asset('template.html')+'<script>'+asset('app.js')+'</script></body></html>',js_api=DesktopAPI(controller),width=1440,height=900)
    controller.window=window
    checks=[];errors=[];traces={}
    def js(code):return window.evaluate_js(code)
    def wait(expression,timeout=20):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if js(expression):return
            time.sleep(.1)
        raise AssertionError(expression+' '+str(controller.error))
    def check(label,value):
        assert value,label
        checks.append(label);print('PASS',label,flush=True)
    def capture(name):
        from System import Func,Object
        from System.IO import MemoryStream
        from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
        js("$('#toast').style.display='none'")
        stream=MemoryStream()
        task=window.native.webview.Invoke(Func[Object](lambda:window.native.webview.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream)))
        task.GetAwaiter().GetResult();(OUT/(name+'.png')).write_bytes(bytes(stream.ToArray()));stream.Dispose()
    def sample():
        return js("({state:S.state,page:S.scan?.page||0,last:S.scan?.page_last||0,total:S.scan?.pages_total||0,subtitle:$('#active-subtitle').textContent,detail:$('#active-estimate').textContent,percent:$('#active-pct').textContent,indeterminate:$('#active-bar').parentElement.classList.contains('indet')})")
    def test():
        try:
            wait("typeof api!=='undefined' && !!api")
            for case in ['window','growing']:
                config=dict(url=f'http://127.0.0.1:{server.server_port}/threads/{case}',destination=str(work/'downloads'),all_pages=True,delay=0,connections=1,retries=0,workers=4)
                js('fill('+json.dumps(config)+");tab('home');$('#vz').click()")
                wait("S.state==='scanning'")
                trace=[];captured=False;end=time.monotonic()+35
                while time.monotonic()<end:
                    item=sample()
                    if item['state']!='scanning':break
                    trace.append(item)
                    if case=='window' and 'Restante: ~' in item['detail'] and not captured:
                        captured=True;capture('previsao-1440')
                        window.resize(850,620);time.sleep(.15)
                        check('Estimativa cabe na janela mínima sem rolagem horizontal',js("document.documentElement.scrollWidth<=innerWidth+1 && $('#active-estimate').scrollWidth<=$('#active-estimate').clientWidth+1"))
                        capture('previsao-850');window.resize(1440,900)
                    time.sleep(.1)
                traces[case]=trace
                wait("S.state==='gallery' && S.items.length===12")
                check(case+': busca realmente percorreu as 12 páginas', [p for c,p in VISITS if c==case]==list(range(1,13)))
                check(case+': catálogo contém os 12 arquivos',len(controller.prepared.plan)==12)
                check(case+': barra não informa 100% durante análise',all(t['percent']!='100%' for t in trace))
                if case=='window':
                    check('Janela inicial até 7 não vira total confirmado',any(t['page'] in (1,2,3) and t['total']==0 and 'total ainda não confirmado' in t['subtitle'] for t in trace))
                    check('Previsão e horário aparecem quando há dados suficientes',captured)
                else:
                    check('Total anunciado muda de 7 para 12 na interface',any(t['total']==7 for t in trace) and any(t['total']==12 for t in trace))
                check(case+': sem previsão obsoleta após concluir',js("$('#active-estimate').hidden && $('#scan-estimate').hidden"))
            js("tab('gallery');$('#enqa').click()")
            wait("S.state==='done'")
            files=list(controller.prepared.root.rglob('*.jpg'))
            check('Download dos 12 arquivos preserva conteúdo e quantidade',len(files)==12 and all(hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256(PHOTO).digest() for p in files))
            from types import SimpleNamespace
            now=time.monotonic()
            stats=dict(started_at=now-35,activity_at=now,pages=7,pages_done=6,pages_total=12,page=7,page_last=12,page_links_done=50,page_links_total=100,links_done=350,links_total=400,files=12)
            with controller.lock:
                controller.state='scanning';controller._scan_update(__import__('dataclasses').replace(controller.prepared,title='Teste local da previsão'),False,stats)
            js("tab('home')");wait("$('#active-estimate').textContent.includes('Restante: ~')")
            before=js("$('#active-estimate').textContent");time.sleep(1.1)
            check('Tempo decorrido continua atualizando sem novos resultados',js("$('#active-estimate').textContent")!=before)
            js("tab('down')")
            check('Fila também apresenta página e estimativa',js("!$('#scan-estimate').hidden && $('#scan-estimate').textContent.includes('Restante: ~') && $('#d2').textContent.includes('Página 7 de 12')"))
            capture('previsao-fila')
            with controller.lock:controller.scan_stats.update(activity_at=time.monotonic()-20)
            wait("$('#scan-estimate').textContent.includes('Aguardando resposta')")
            check('Espera pelo servidor suspende a previsão e anima a barra',js("!$('#scan-estimate').textContent.includes('Restante: ~') && $('#bp').parentElement.classList.contains('indet')"))
            js("tab('home')");capture('espera-servidor')
            with controller.lock:controller.scan_stats.update(pages_total=0,page_last=0,activity_at=time.monotonic())
            wait("$('#active-subtitle').textContent.includes('total ainda não confirmado')")
            check('Total desconhecido não mostra previsão de término',js("!$('#active-estimate').textContent.includes('Restante: ~') && $('#active-bar').parentElement.classList.contains('indet')"))
            capture('total-desconhecido')
            with controller.lock:controller.scan_stats.update(pages_total=12,page_last=12,pages=12,pages_done=12,complete=True)
            wait("$('#active-estimate').textContent.includes('organizando')")
            check('Finalização permanece abaixo de 100% até o estado concluído',js("$('#active-pct').textContent==='98%' && !$('#active-estimate').textContent.includes('Restante: ~')"))
            with controller.lock:
                controller._prepared(controller.prepared,progressive=True)
                controller.state='done'
            wait("$('#active-estimate').hidden && $('#scan-estimate').hidden")
        except Exception:
            errors.append(traceback.format_exc());print(errors[-1],flush=True)
        finally:
            (OUT/'resultado.json').write_text(json.dumps(dict(checks=checks,errors=errors,traces=traces,workspace=str(work)),ensure_ascii=False,indent=2),encoding='utf-8')
            window.destroy()
    webview.start(test,gui='edgechromium',private_mode=True);server.shutdown()
    return bool(errors)

if __name__=='__main__':raise SystemExit(main())
