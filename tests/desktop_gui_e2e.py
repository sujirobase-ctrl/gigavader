"""Exercise actual WebView2 HTML, JS bridge and local HTTP downloads."""
import hashlib
import json
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

archive = None
if len(sys.argv) > 1:
    import importlib.abc
    import importlib.util
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(sys.argv[1])
    pyz = archive.open_embedded_archive('PYZ.pyz')
    class PackagedModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            if (fullname == 'src' or fullname.startswith('src.')) and fullname in pyz.toc:
                return importlib.util.spec_from_loader(fullname, self, is_package=pyz.toc[fullname][0] == 1)
        def create_module(self, spec): return None
        def exec_module(self, module):
            module.__file__ = str(ROOT / (module.__name__.replace('.', '/')+'.py'))
            exec(pyz.extract(module.__name__), module.__dict__)
    sys.meta_path.insert(0, PackagedModules())

import webview
from src.desktop import DesktopAPI, DesktopController
from android.qa_server import Handler, DATA
from http.server import ThreadingHTTPServer


def main():
    evidence = ROOT/'dist'/'QA-Desktop-Dark-Purple'
    workspace = Path(tempfile.mkdtemp(prefix='buidl-desktop-qa-'))
    controller = DesktopController(workspace/'state')
    server = ThreadingHTTPServer(('127.0.0.1', 8876), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    def asset(name):
        if archive:
            key = next(k for k in archive.toc if k.replace('\\', '/') == 'desktop_ui/'+name)
            return archive.extract(key).decode('utf-8')
        return (ROOT/'desktop_ui'/name).read_text(encoding='utf-8')
    html = asset('template.html')+'<script>'+asset('app.js')+'</script></body></html>'
    window = webview.create_window('BUIDL 1.4.0 — Teste GUI', html=html, js_api=DesktopAPI(controller), width=1180, height=820)
    controller.window = window
    checks, errors = [], []

    def test():
        def js(code): return window.evaluate_js(code)
        def wait(expression, timeout=25):
            deadline = time.monotonic()+timeout
            while time.monotonic()<deadline:
                if js(expression): return
                time.sleep(.15)
            raise AssertionError(expression + '\n' + str(list(controller.logs)))
        def check(label, condition):
            assert condition, label
            checks.append(label); print('PASS',label,flush=True)
        def capture(name):
            js("$('#toast').style.display='none'")
            # Capture the actual WebView2 rendering, without screen cropping.
            from System import Func, Object
            from System.IO import MemoryStream
            from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
            stream = MemoryStream()
            task = window.native.webview.Invoke(Func[Object](lambda:
                window.native.webview.CoreWebView2.CapturePreviewAsync(
                    CoreWebView2CapturePreviewImageFormat.Png, stream)))
            task.GetAwaiter().GetResult()
            evidence.mkdir(parents=True, exist_ok=True)
            (evidence/(name+'.png')).write_bytes(bytes(stream.ToArray()))
            stream.Dispose()
        try:
            wait("typeof api !== 'undefined' && !!api")
            check('WebView2 e ponte Python carregados',True)
            js("""showCookieStatus({captured:true, state:'valid', checked_at:new Date().toISOString(),
                expires:{login:new Date(Date.now()+3600000).toISOString(),protection:null}})""")
            check('Cookies mostram prazo e verificação separados', js(
                "$('#ckst').textContent.includes('Cookie de login expira em') && "
                "$('#ckst').textContent.includes('O site confirmou o login') && !!$('#ck-login')"))
            js('fill('+json.dumps(dict(url='http://127.0.0.1:8876/threads/qa',destination=str(workspace/'downloads'),delay=0,connections=1,retries=0))+')')
            js("$('#vz').click()")
            wait("S.state==='gallery' && S.items.length===6 && !$('#v-pick').hidden")
            check('Visualizar captura duas páginas pelo motor real',len(controller.prepared.plan)==6)
            check('Captura não baixa mídia',not list((workspace/'downloads').rglob('*.jpg')))
            wait("document.querySelectorAll('#gal img').length > 0")
            check('Miniaturas reais carregadas',True)
            wait("S.items.some(f=>f.name==='video.mp4' && S.thumbs.get(f.id)?.frames.length===1)")
            check('Vídeo sem poster recebe capa antes do clique',js('S.video===null'))
            js("document.querySelector('#gal [data-image]').click()")
            wait("!$('#full-image').hidden && $('#full-image').naturalWidth>0")
            check('Imagem ampliada dentro do aplicativo', js("!$('#image-modal').hidden && getComputedStyle($('#full-image')).objectFit==='contain'"))
            check('Galeria sem botão de navegador externo', js("document.querySelector('#gal [data-origin]')===null"))
            js("$('#image-close').click()")
            check('Fechar ampliação retorna à galeria',js("$('#image-modal').hidden && !$('#v-pick').hidden"))

            js("document.querySelector('#gal [data-video]').click()")
            wait("S.frames.length>1")
            check('Prévia real de vídeo decodificada',True)
            check('Vídeo ampliado com proporção preservada', js("getComputedStyle($('#video-frame')).objectFit==='contain' && $('#md .pl').getBoundingClientRect().height>300"))
            wait("S.frame>0")
            check('Ver prévia inicia reprodução automaticamente',js("$('#pr').textContent==='Pausar'"))
            js("$('#pr').click()")
            check('Reproduzir e pausar prévia',js("$('#pr').textContent==='Reproduzir'"))
            js("$('#mc').click(); $('#sq').value='photo'; $('#sq').dispatchEvent(new Event('input'))")
            check('Fechar vídeo libera os quadros da interface',js('S.frames.length===0'))
            check('Busca filtra a galeria',js("document.querySelectorAll('#gal [data-id]').length===3"))
            js("S.sel.clear(); $('#sv').click(); $('#enq').click()")
            wait("S.state==='done'")
            check('Baixar selecionados grava três imagens',len(list((workspace/'downloads').rglob('*.jpg')))==3)
            check('Fila esvazia após concluir a seleção',js("!$('#qb [data-row]')"))
            for name in ('photo1.jpg','photo2.jpg','photo3.jpg'):
                check('Hash '+name,hashlib.sha256(next((workspace/'downloads').rglob(name)).read_bytes()).digest()==hashlib.sha256(DATA['/'+name][0]).digest())
            js("S.pick=false;tab('novo');$('#an').click()")
            wait("S.state==='scanning'")
            check('Nova análise limpa imediatamente o 100% da tarefa anterior',js("$('#active-pct').textContent!=='100%'"))
            wait("S.state==='partial'")
            check('Baixar tudo inicia automaticamente e apresenta falha real',any(r['status']=='fail' for r in controller.rows.values()))
            js("$('#bf').click()")
            check('Janela de falhas contém diagnóstico real',js("!$('#fm').hidden && $('#fl').textContent.includes('unavailable')"))
            check('Falhas permitem conferir a origem no navegador',js("!!$('#fl button[data-check]')"))
            js("$('#fa').click()")
            wait("S.state==='downloading'")
            wait("S.state==='partial'")
            check('Repetição de falhas pelo botão',len(controller.history)>=3)
            js("$('#fx').click();tab('hist')")
            check('Histórico real exibido',js("$('#hb').textContent.includes('Parcial')"))
            js("tab('diag');$('#timing-refresh').click()")
            wait("!!$('#timing-list tbody tr')")
            check('Diagnóstico mostra conclusão, duração e vazão',js(
                "$('#timing-list').textContent.includes('photo1.jpg') && $('#timing-list').textContent.includes('Vazão')"))
            js("tab('home');$('#adv').click()")
            check('Opções avançadas expandem com estado acessível',js("!$('#pa').hidden && $('#adv').getAttribute('aria-expanded')==='true'"))
            js("$('#adv').click();$('#settings-nav').click()")
            check('Menu de configurações abre acesso, destino e aparência',js("!$('#t-settings').hidden && !!$('#ck-login') && !!$('#dst')"))
            js("$('#th').click()")
            wait("document.documentElement.dataset.theme==='light'")
            deadline = time.monotonic()+5
            while DesktopController(workspace/'state').settings.get('theme')!='light' and time.monotonic()<deadline: time.sleep(.05)
            check('Tema claro persiste sem iniciar análise',DesktopController(workspace/'state').settings.get('theme')=='light')
            capture('configuracoes-claro')
            js("$('#th').click();tab('gallery');$('#sq').value='';$('#sq').dispatchEvent(new Event('input'));$('#view-list').click()")
            check('Lista revela nomes e servidores',js("$('#gal').classList.contains('list') && getComputedStyle($('#gal .tile-meta')).display!=='none'"))
            capture('galeria-lista')
            js("$('#view-grid').click();$('#filter-toggle').click()")
            check('Filtros revelam servidor e tipos adicionais',js("!$('#filter-panel').hidden && $('#filter-toggle').getAttribute('aria-expanded')==='true'"))
            js("$('#extra-type').value='vid';$('#extra-type').dispatchEvent(new Event('change'))")
            check('Filtro adicional de vídeo funciona',js("filtered().length===2 && filtered().every(f=>f.type==='vid')"))
            js("$('#extra-type').value='*';$('#extra-type').dispatchEvent(new Event('change'));$('#filter-toggle').click()")
            # Visual fixture: real locally served media, repeated to exercise pagination.
            from src.downloaders import PreparedThread
            from src.resolvers import ResolvedMedia
            visual_root=workspace/'visual'
            controller._prepared(PreparedThread('Galeria de teste visual',visual_root,
                [(ResolvedMedia(f'http://127.0.0.1:8876/photo{i%3+1}.jpg',f'foto-{i+1}.jpg'),visual_root) for i in range(31)],3))
            wait('S.items.length===31')
            js("tab('gallery');S.sel=new Set([0,1]);renderGallery()")
            wait("document.querySelectorAll('#gal img').length===15")
            check('Galeria pagina quinze arquivos sem perder seleção',js("document.querySelectorAll('#gal [data-id]').length===15 && $('#pgi').textContent==='1 de 3' && S.sel.size===2"))
            js("$('#pv2').click();$('#gal .ck').click();$('#pv1').click()")
            check('Seleção preservada ao trocar páginas',js("S.sel.size===3 && S.sel.has(0) && S.sel.has(15) && document.querySelectorAll('#gal .th.s').length===2"))
            js("$('#sq').value='foto-31';$('#sq').dispatchEvent(new Event('input'));$('#dv').click()")
            check('Limpar seleção remove também arquivos fora do filtro',js('S.sel.size===0'))
            js("$('#sq').value='';$('#sq').dispatchEvent(new Event('input'));S.sel=new Set([0,1]);renderGallery()")
            def layout(label):
                check(label,js("""(()=>{const footer=$('#selection-footer').getBoundingClientRect(),button=$('#enq').getBoundingClientRect(),pane=$('.gallery-scroll').getBoundingClientRect();return document.documentElement.scrollWidth<=innerWidth+1 && footer.bottom<=innerHeight+1 && button.right<=innerWidth+1 && button.top>=0 && pane.height>50})()"""))
            window.resize(1440,900);time.sleep(.5)
            layout('Galeria 1440×900 mantém ações visíveis e sem rolagem horizontal')
            capture('galeria-1440')
            js("tab('home')");time.sleep(.2);capture('inicio-1440')
            js("tab('gallery')");window.resize(850,620);time.sleep(.5)
            layout('Galeria 850×620 mantém rodapé e área de mídia acessíveis')
            capture('galeria-850')
            for zoom in (1.25,2):
                from System import Action
                window.native.webview.Invoke(Action(lambda: setattr(window.native.webview,'ZoomFactor',zoom)))
                time.sleep(.4)
                layout(f'Galeria com zoom {zoom*100:.0f}% mantém ações e conteúdo acessíveis')
                check(f'Marca lateral cabe no menu com zoom {zoom*100:.0f}%',js("$('.brand-mark').getBoundingClientRect().right<=$('.sb').getBoundingClientRect().right"))
                capture('galeria-zoom-'+str(int(zoom*100)))
            window.native.webview.Invoke(Action(lambda: setattr(window.native.webview,'ZoomFactor',1.0)))
            window.resize(1180,820)
            # A large prepared queue uses the same controller and real DOM, with synthetic metadata only.
            from src.downloaders import PreparedThread
            from src.resolvers import ResolvedMedia
            root = workspace/'large'
            controller._prepared(PreparedThread('Fila de 12800 arquivos',root,[(ResolvedMedia(f'https://example.invalid/{i}.zip',f'{i}.zip'),root) for i in range(12800)],20))
            with controller.lock:
                controller.requested_ids = set(controller.rows)
                controller.rows[100]['status'] = 'down'
            wait('S.items.length===12800')
            js("tab('down')")
            wait("$('#qb [data-row]')?.dataset.row==='100'")
            check('Fila grande mostra até 50 itens e prioriza os ativos',js("document.querySelectorAll('#qb .it').length===50 && !$('#qa-next')"))
            with controller.lock:
                controller.rows[100]['status'] = 'ok'
                controller.rows[0]['status'] = 'skip'
                controller.rows[1]['status'] = 'fail'
                controller.dirty.update([100, 0, 1])
            wait("$('#qb [data-row]')?.dataset.row==='2'")
            check('Arquivos finalizados saem e dão lugar aos próximos',js("document.querySelectorAll('#qb .it').length===50 && !!$('#qb [data-row=\"51\"]')"))
            check('Histórico persiste após reiniciar controlador',len(DesktopController(workspace/'state').history)>=3)
            saved_media={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (workspace/'downloads').rglob('*') if p.is_file()}
            pending_files={str(p):p.read_bytes() for p in controller.recovery.directory.glob('*.json')}
            js("tab('hist');$('#clear-history').click()")
            check('Limpeza do histórico exige confirmação',js("!$('#clear-history-modal').hidden && S.history.length>=3"))
            js("$('#clear-history-cancel').click()")
            check('Cancelar limpeza preserva os registros',js("$('#clear-history-modal').hidden && S.history.length>=3"))
            js("$('#clear-history').click();$('#clear-history-confirm').click()")
            wait("$('#clear-history-modal').hidden && S.history.length===0")
            check('Limpeza persiste após reiniciar e atualiza Recentes',DesktopController(workspace/'state').history==[] and js("$('#recent-grid').textContent.includes('aparecerão aqui') && $('#clear-history').disabled"))
            check('Limpeza mantém downloads e retomadas intactos',all(Path(p).is_file() and hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in saved_media.items()) and all(Path(p).read_bytes()==data for p,data in pending_files.items()))
        except Exception:
            errors.append(traceback.format_exc());print(errors[-1],flush=True)
        finally:
            evidence.mkdir(parents=True,exist_ok=True)
            (evidence/('Teste-GUI-Empacotado.json' if archive else 'Teste-GUI.json')).write_text(json.dumps({'checks':checks,'errors':errors,'workspace':str(workspace)},ensure_ascii=False,indent=2),encoding='utf-8')
            controller.cancel_download()
            window.destroy()
    webview.start(test,gui='edgechromium',private_mode=True)
    server.shutdown()
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
