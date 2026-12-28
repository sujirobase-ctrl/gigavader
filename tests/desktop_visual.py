"""Visual and layout QA for the Dark Purple desktop interface.

Drives the real desktop_ui HTML/CSS/JS inside WebView2 against the local
synthetic QA server, captures real window screenshots with PrintWindow and
checks layout invariants for every scene. Pass an EXE path to load the
packaged modules and assets from the built executable.
"""
import argparse
import ctypes
import importlib.abc
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from ctypes import wintypes
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument('--exe', help='Built BUIDL EXE whose archive is validated')
parser.add_argument('--out', default=str(ROOT / 'dist' / 'QA-Desktop-Dark-Purple'))
args = parser.parse_args()
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)

archive = None
if args.exe:
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(args.exe)
    pyz = archive.open_embedded_archive('PYZ.pyz')

    class PackagedModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            if (fullname == 'src' or fullname.startswith('src.')) and fullname in pyz.toc:
                return importlib.util.spec_from_loader(fullname, self, is_package=pyz.toc[fullname][0] == 1)

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            module.__file__ = str(ROOT / (module.__name__.replace('.', '/') + '.py'))
            exec(pyz.extract(module.__name__), module.__dict__)

    sys.meta_path.insert(0, PackagedModules())

import webview
from PIL import Image
from android.qa_server import DATA, Handler
from src.desktop import DesktopAPI, DesktopController, VERSION
from src.downloaders import PreparedThread, ThreadOptions
from src.resolvers import ResolvedMedia

VERSION_LABEL = f'BUIDL {VERSION}'
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

AUDIT_JS = r"""() => {
 const root=document.documentElement,vw=innerWidth,vh=innerHeight,issues=[];
 if(root.scrollWidth>vw+1)issues.push('página com rolagem horizontal '+root.scrollWidth+'>'+vw);
 const box=el=>{if(!el||el.hidden||!el.getClientRects().length)return null;const r=el.getBoundingClientRect();return {x:Math.round(r.left),y:Math.round(r.top),w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom)}};
 for(const sel of ['#t-novo','#v-home','#v-pick','.gallery-scroll','#gal','.mn']){
  const el=$(sel);if(!el||el.hidden||!el.getClientRects().length)continue;
  const style=getComputedStyle(el);
  if(el.scrollWidth>el.clientWidth+1&&['auto','scroll','hidden'].includes(style.overflowX))issues.push(sel+' estoura na horizontal '+el.scrollWidth+'>'+el.clientWidth);
 }
 for(const el of document.querySelectorAll('.nv, #enq, .seg button, #filter-toggle, .view-controls button, .home-actions button, .advanced-toggle, .recent-empty, .settings-grid button, #t-novo h1, .gallery-top h1, .transfer-info h3, .selection-summary strong')){
  if(!el.getClientRects().length)continue;const cs=getComputedStyle(el);
  if(el.scrollWidth>el.clientWidth+2&&cs.overflowX==='visible'&&cs.textOverflow!=='ellipsis')issues.push('texto cortado em '+(el.id||el.className)+': '+el.textContent.trim().slice(0,40)+' ('+el.scrollWidth+'>'+el.clientWidth+')');
  if(el.scrollHeight>el.clientHeight+2&&cs.overflowY==='hidden')issues.push('texto cortado na vertical em '+(el.id||el.className)+': '+el.textContent.trim().slice(0,40));
 }
 const off=[];
 for(const el of document.querySelectorAll('body *')){
  if(!el.getClientRects().length)continue;const cs=getComputedStyle(el);if(cs.position==='fixed')continue;
  const r=el.getBoundingClientRect();if(!r.width||!r.height)continue;
  if(r.right>vw+1||r.left<-1){let hidden=false;for(let p=el.parentElement;p;p=p.parentElement){const s=getComputedStyle(p);if(s.overflowX==='auto'||s.overflowX==='hidden'||s.overflowX==='scroll'){const pr=p.getBoundingClientRect();if(pr.right<=vw+1&&pr.left>=-1){hidden=true;break}}}if(!hidden)off.push((el.id||el.className||el.tagName)+' '+Math.round(r.left)+'..'+Math.round(r.right))}
 }
 if(off.length)issues.push('fora da janela: '+off.slice(0,4).join(' | '));
 const gal=$('#gal'),tiles=[...document.querySelectorAll('#gal .media-card')],foot=$('#selection-footer');
 const rows=tiles.length?new Set(tiles.map(t=>Math.round(t.getBoundingClientRect().top))).size:0;
 const active=document.querySelector('main section:not([hidden])');
 const metrics={
  title:document.title,theme:root.dataset.theme,tab:S.tab,pick:S.pick,state:S.state,
  heading:[...document.querySelectorAll('.mn h1')].filter(e=>e.getClientRects().length).map(e=>e.textContent)[0]||'',
  items:S.items.length,selected:S.sel.size,
  columns:gal&&tiles.length&&getComputedStyle(gal).display==='grid'?getComputedStyle(gal).gridTemplateColumns.split(' ').length:0,
  tiles:tiles.length,rows,
  tileWidth:tiles.length?Math.round(Math.min(...tiles.map(t=>t.getBoundingClientRect().width))):0,
  tileHeight:tiles.length?Math.round(Math.min(...tiles.map(t=>t.getBoundingClientRect().height))):0,
  gallery:box($('.gallery-scroll')),footer:foot&&!foot.hidden?box(foot):null,
  footerText:$('#cnt').textContent,cta:$('#enq').textContent.trim(),
  pager:$('#pgi').textContent,
  activeHeading:$('#active-heading').textContent,
  activeVisible:!$('#home-active').hidden,
  activeText:$('#active-name').textContent+' | '+$('#active-subtitle').textContent,
  activePct:$('#active-pct').textContent,activeSpeed:$('#active-speed').textContent,
  activeBar:$('#active-bar').style.width,
  recents:$('#recent-grid').children.length,recentCovers:document.querySelectorAll('#recent-grid .recent-cover').length,
  sidebar:box($('.sb')),sidebarWidth:Math.round($('.sb').getBoundingClientRect().width),
  navLabels:[...document.querySelectorAll('#nav .nv span')].filter(e=>e.getClientRects().length).map(e=>e.textContent),
  navActive:[...document.querySelectorAll('.nv.on')].map(e=>e.textContent.trim()),
  queueBadge:$('#queue-count').textContent,
  homeScroll:$('#v-home').scrollHeight+'/'+$('#v-home').clientHeight,
  thumbs:document.querySelectorAll('#gal img').length,
  placeholders:[...document.querySelectorAll('#gal .placeholder')].map(e=>e.textContent.trim()),
  focused:document.activeElement?.id||document.activeElement?.tagName||'',
  viewport:[vw,vh],
 };
 return {issues,metrics};
}"""


class VisualHandler(Handler):
    """QA server plus throttled synthetic files for in-progress screenshots."""

    def do_GET(self):
        if self.path.startswith('/slow/'):
            name = self.path.rsplit('/', 1)[-1]
            size = 2_200_000
            seed = sum(map(ord, name)) % 251
            self.send_response(200)
            self.send_header('Content-Type', 'application/zip')
            self.send_header('Content-Length', str(size))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('ETag', '"slow-v1"')
            self.end_headers()
            chunk = bytes([seed]) * 32768
            try:
                sent = 0
                while sent < size:
                    part = chunk[:min(len(chunk), size - sent)]
                    self.wfile.write(part)
                    self.wfile.flush()
                    sent += len(part)
                    time.sleep(0.045)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        if self.path.split('?')[0] in ('/threads/qa-open', '/threads/qa-open/page-2'):
            second = self.path.endswith('/page-2')
            if second:
                time.sleep(3.0)
            base = f'http://127.0.0.1:{self.server.server_port}'
            more = '' if second else '<a class="pageNav-jump--next" href="/threads/qa-open/page-2">Próxima</a>'
            links = (f'<a href="{base}/photo3.jpg">foto</a><a href="{base}/pack.zip">pacote</a>' if second
                     else f'<a href="{base}/photo1.jpg">foto</a><a href="{base}/photo2.jpg">foto</a>')
            body = (f'<h1 class="p-title-value">Análise sem fim declarado — QA</h1>{more}'
                    f'<article class="message message--post" id="post-{2 if second else 1}">'
                    f'<div class="message-body">{links}</div></article>').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        if self.path.split('?')[0] in ('/threads/qa-scan', '/threads/qa-scan/page-2'):
            second = self.path.endswith('/page-2')
            if second:
                time.sleep(3.0)
            base = f'http://127.0.0.1:{self.server.server_port}'
            nav = ('<ul class="pageNav-main"><li class="page-nav-page"><a class="pageNav-page" href="/threads/qa-scan">1</a></li>'
                   '<li class="page-nav-page"><a class="pageNav-page" href="/threads/qa-scan/page-2">2</a></li></ul>')
            last = '' if second else '<a class="pageNav-jump pageNav-jump--last" href="/threads/qa-scan/page-2">2</a>'
            more = '' if second else '<a class="pageNav-jump pageNav-jump--next" href="/threads/qa-scan/page-2">Próxima</a>'
            links = (f'<a href="{base}/photo3.jpg">foto</a><a href="{base}/pack.zip">pacote</a>' if second
                     else f'<a href="{base}/photo1.jpg">foto</a><a href="{base}/photo2.jpg">foto</a>')
            body = (f'<h1 class="p-title-value">Análise em andamento — QA</h1>{nav}{last}{more}'
                    f'<article class="message message--post" id="post-{2 if second else 1}">'
                    f'<div class="message-body">{links}</div></article>').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        super().do_GET()


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG),
                ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD)]


def capture_window(hwnd, path):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER); bi.biWidth = w; bi.biHeight = -h
    bi.biPlanes = 1; bi.biBitCount = 32; bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(hwnd, hdc)
    image = Image.frombuffer('RGB', (w, h), buf, 'raw', 'BGRX', 0, 1)
    image.save(path, 'PNG')
    return image


def asset(name):
    if archive:
        key = next(k for k in archive.toc if k.replace('\\', '/') == 'desktop_ui/' + name)
        return archive.extract(key).decode('utf-8')
    return (ROOT / 'desktop_ui' / name).read_text(encoding='utf-8')


def seed_history(workspace):
    history = []
    covers = sorted(p for p in DATA if p.startswith('/photo'))
    for index in range(4):
        folder = workspace / 'anteriores' / f'album-{index + 1}'
        folder.mkdir(parents=True)
        photo = covers[index % len(covers)]
        (folder / f'capa-{index + 1}.jpg').write_bytes(DATA[photo][0])
        history.append({'title': f'Álbum QA {index + 1}', 'date': f'2{2 - index}/12/2026 1{8 - index}:40',
                        'status': 'done', 'completed': 12 + index, 'total': 12 + index,
                        'path': str(folder), 'simulation': False})
    return history


def window_title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def launcher_style_titlebar(window, theme='dark'):
    """Same DWM call as desktop.py so captures show the shipped title bar."""
    try:
        enabled = ctypes.c_int(0 if theme == 'light' else 1)
        handle = int(window.native.Handle.ToInt64())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
    except (AttributeError, OSError):
        pass


def check_real_exe(exe_path):
    """Launch the built EXE itself, capture its initial window and close it."""
    report = {'exe': str(exe_path), 'ok': False}
    process = subprocess.Popen([str(exe_path)])
    try:
        hwnd = 0
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            time.sleep(0.5)
            for name in ('BUIDL-2.0.0-Dark-Purple',):
                out = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {name}.exe', '/FO', 'CSV', '/NH'],
                                     capture_output=True, text=True).stdout
                if name not in out:
                    continue
            found = []
            enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

            def callback(h, _):
                if user32.IsWindowVisible(h):
                    title = window_title(h)
                    if title.startswith('BUIDL'):
                        found.append(h)
                return True
            user32.EnumWindows(enum_proc(callback), 0)
            if found:
                hwnd = found[0]
                break
        if not hwnd:
            report['error'] = 'janela do EXE não apareceu'
            return report
        time.sleep(3.5)
        report['windowTitle'] = window_title(hwnd)
        capture_window(hwnd, OUT / 'exe_real_inicio.png')
        report['screenshot'] = 'exe_real_inicio.png'
        report['ok'] = report['windowTitle'].startswith(VERSION_LABEL)
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], capture_output=True)
        report['closed'] = process.poll() is not None
        return report
    finally:
        if process.poll() is None:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], capture_output=True)


def main():
    checks, errors, scenes = [], [], []
    workspace = Path(tempfile.mkdtemp(prefix='buidl-desktop-visual-'))
    history = seed_history(workspace)
    state = workspace / 'state'
    state.mkdir(parents=True)
    (state / 'history.json').write_text(json.dumps(history, ensure_ascii=False), encoding='utf-8')
    controller = DesktopController(state, default_destination=workspace / 'downloads')
    server = ThreadingHTTPServer(('127.0.0.1', 8876), VisualHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    html = asset('template.html') + '<script>' + asset('app.js') + '</script></body></html>'
    window = webview.create_window(VERSION_LABEL, html=html, js_api=DesktopAPI(controller),
                                   width=1440, height=900, min_size=(850, 620), background_color='#16151f')
    window.events.shown += lambda win=window: launcher_style_titlebar(win)
    controller.window = window

    def test():
        hwnd_box = {}

        def js(code):
            return window.evaluate_js(code)

        def wait(expression, timeout=40):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    if js(expression):
                        return
                except Exception:
                    pass
                time.sleep(0.12)
            raise AssertionError('timeout: ' + expression + '\n' + '\n'.join(list(controller.logs)[-6:]))

        def check(label, condition):
            checks.append({'label': label, 'ok': bool(condition)})
            print('PASS' if condition else 'FAIL', label, flush=True)
            if not condition:
                errors.append('verificação falhou: ' + label)

        def hwnd():
            if 'h' not in hwnd_box:
                hwnd_box['h'] = int(window.native.Handle.ToInt64())
            return hwnd_box['h']

        def shot(name, settle=0.55):
            js("$('#toast').style.display='none'")
            time.sleep(settle)
            js("$('#toast').style.display='none'")
            audit = js('(' + AUDIT_JS + ')()')
            if not isinstance(audit, dict):
                raise AssertionError('auditoria de layout não retornou dados: ' + repr(audit))
            image_path = OUT / (name + '.png')
            image = capture_window(hwnd(), image_path)
            scene = {'name': name, 'file': image_path.name, 'image': [image.width, image.height],
                     'issues': audit['issues'], **audit['metrics']}
            scenes.append(scene)
            for issue in audit['issues']:
                errors.append(f'{name}: {issue}')
                print('  ISSUE', issue, flush=True)
            return scene

        def theme(light):
            js(f"$('#th').checked={'true' if light else 'false'};$('#th').dispatchEvent(new Event('change'))")
            wait("document.documentElement.dataset.theme==='" + ('light' if light else 'dark') + "'")
            launcher_style_titlebar(window, 'light' if light else 'dark')
            time.sleep(0.3)

        def resize(width, height):
            window.resize(width, height)
            wait(f"Math.abs(innerWidth-{width - 16})<=3 && Math.abs(innerHeight-{height - 39})<=6", 10)
            time.sleep(0.5)

        try:
            wait("typeof api !== 'undefined' && !!api")
            wait("S.history.length===4 && !!$('#v-home') && !$('#v-home').hidden")
            check('Título da janela', window_title(hwnd()) == VERSION_LABEL)
            window.move(40, 20)
            wait("document.querySelectorAll('#recent-grid .recent-cover').length===4")
            scene = shot('01-home-dark-1440')
            check('Início lista 4 recentes com capas', scene['recents'] == 4 and scene['recentCovers'] == 4)
            check('Início ocioso mostra a última atividade do histórico', scene['activeText'].startswith('Álbum QA 1 | 12 de 12 arquivos')
                  and scene['activePct'] == '100%' and scene['activeSpeed'] == 'Concluído'
                  and js("!$('#home-active').hidden && !$('#active-cover').hidden && $('#active-cover').naturalWidth>0"))
            check('Tema escuro padrão', scene['theme'] == 'dark')
            check('Sidebar com 4 abas e Configurações', scene['navLabels'][:4] == ['Início', 'Galeria', 'Fila', 'Histórico'])

            js("tab('gallery')")
            wait("S.pick && !$('#v-pick').hidden")
            scene = shot('02-gallery-empty-dark-1440')
            check('Estado vazio da galeria visível', js("!$('#gallery-empty').hidden && $('#selection-footer').hidden"))

            js("fill(" + json.dumps(dict(url='http://127.0.0.1:8876/threads/qa', destination=str(workspace / 'downloads'),
                                         delay=0, connections=1, retries=0, workers=2)) + ");$('#vz').click()")
            wait("S.state==='gallery' && S.items.length===6 && !$('#v-pick').hidden")
            wait("document.querySelectorAll('#gal img').length>=4 && ![...document.querySelectorAll('#gal .placeholder')].some(e=>e.textContent.includes('Carregando'))", 30)
            scene = shot('03-gallery-real-dark-1440')
            check('Galeria real: 6 arquivos em 5 colunas', scene['items'] == 6 and scene['columns'] == 5 and scene['tiles'] == 6)
            check('Rodapé mostra seleção e ação', scene['footerText'] == '6 selecionados' and scene['cta'] == 'Baixar 6 arquivos')
            check('Rodapé dentro da janela', scene['footer'] and scene['footer']['bottom'] <= scene['viewport'][1] + 1)
            check('Prévia do vídeo indisponível sinalizada', any('Capa indisponível' in p or 'Prévia indisponível' in p for p in scene['placeholders']))

            js("document.querySelector('#gal [data-image]').click()")
            wait("!$('#image-modal').hidden && $('#full-image').naturalWidth>0")
            shot('04-image-modal-dark-1440')
            js("$('#image-close').click()")
            wait("$('#image-modal').hidden")

            js("document.querySelector('#gal [data-video]').click()")
            wait("!$('#md').hidden && S.frames.length>1")
            window.evaluate_js("$('#pr').textContent='Pausar'")
            shot('05-video-modal-dark-1440')
            js("$('#mc').click()")
            wait("$('#md').hidden && S.frames.length===0")

            # Synthetic 24-file catalog over the real local QA media for the 5-column gallery.
            sources = ['/photo1.jpg', '/photo2.jpg', '/photo3.jpg', '/photo1.jpg', '/photo2.jpg']
            media = []
            root = workspace / 'galeria24'
            base = 'http://127.0.0.1:8876'
            for index in range(24):
                if index in (4, 9, 16, 21):
                    media.append((ResolvedMedia(base + '/video.mp4', f'clipe-{index + 1:02d}.mp4', post_label=f'Post {index // 4 + 1}'), root))
                elif index == 23:
                    media.append((ResolvedMedia(base + '/pack.zip', 'pacote-24.zip', post_label='Post 6', origin_url=base + '/pack.zip'), root))
                else:
                    name = f'foto-{index + 1:02d}.jpg'
                    media.append((ResolvedMedia(base + sources[index % len(sources)], name, post_label=f'Post {index // 4 + 1}', origin_url=base + sources[index % len(sources)]), root))
            controller._prepared(PreparedThread('Costa Amalfitana — QA', root, media, 6))
            wait("S.items.length===24 && S.title==='Costa Amalfitana — QA'", 20)
            wait("document.querySelectorAll('#gal img').length>=15 && ![...document.querySelectorAll('#gal .placeholder')].some(e=>e.textContent.includes('Carregando'))", 40)
            scene = shot('06-gallery-dark-1440')
            check('Galeria: 24 arquivos, 3 linhas de 5 colunas', scene['tiles'] == 15 and scene['columns'] == 5 and scene['rows'] == 3 and scene['items'] == 24)
            check('Galeria: 15 miniaturas reais na página e paginação 1 de 2', scene['thumbs'] == 15 and scene['placeholders'] == [] and scene['pager'].startswith('1 de 2'))
            check('Galeria: todos os 24 selecionados por padrão', scene['footerText'] == '24 selecionados' and scene['cta'] == 'Baixar 24 arquivos')
            check('Galeria: rodapé fixo abaixo das miniaturas', scene['footer'] and scene['gallery'] and scene['footer']['y'] >= scene['gallery']['bottom'] - 1)
            check('Galeria: título e contagem', scene['heading'] == 'Costa Amalfitana — QA' and js("$('#pt2').textContent").startswith('24 arquivos'))

            js("$('#dv').click()")
            wait("S.sel.size===0")
            js("document.querySelectorAll('#gal .th .ck')[1].click();document.querySelectorAll('#gal .th .ck')[6].click()")
            wait("S.sel.size===2")
            scene = shot('07-gallery-selected-dark-1440')
            check('Seleção: rodapé e botão refletem 2 arquivos', scene['footerText'] == '2 selecionados' and scene['cta'] == 'Baixar 2 arquivos')
            check('Seleção: 2 tiles marcados', js("document.querySelectorAll('#gal .th.s').length===2 && document.querySelectorAll('#gal .th.s .ck svg').length===2"))

            js("$('#filter-toggle').click()")
            shot('08-gallery-filters-dark-1440')
            js("$('#filter-toggle').click()")

            js("$('#view-list').click()")
            scene = shot('09-gallery-list-dark-1440')
            check('Visualização em lista mostra metadados', js("$('#gal').classList.contains('list') && getComputedStyle(document.querySelector('#gal .tile-meta')).display!=='none'"))
            js("$('#view-grid').click()")

            theme(True)
            check('Tema claro persistido no controlador', controller.settings.get('theme') == 'light'
                  and json.loads((state / 'settings.json').read_text(encoding='utf-8')).get('theme') == 'light')
            scene = shot('10-gallery-light-1440')
            check('Tema claro aplicado na galeria', scene['theme'] == 'light' and scene['cta'] == 'Baixar 2 arquivos')
            js("tab('home')")
            scene = shot('11-home-light-1440')
            check('Início no tema claro mantém recentes', scene['recentCovers'] == 4)
            js("tab('settings')")
            scene = shot('12-settings-light-1440')
            check('Configurações: tema claro e cartões visíveis', scene['heading'] == 'Configurações' and js("$('#th').checked"))
            theme(False)

            resize(1600, 920)
            js("tab('home')")
            scene = shot('13-home-dark-1600')
            check('Janela larga: início mantém 4 recentes', scene['recentCovers'] == 4 and scene['viewport'][0] > 1500)
            js("tab('gallery')")
            scene = shot('14-gallery-dark-1600')
            check('Janela larga: galeria continua com 5 colunas', scene['columns'] == 5 and scene['tiles'] == 15)

            resize(980, 720)
            js("tab('home')")
            scene = shot('15-home-narrow-980')
            check('Janela estreita: sidebar compacta', scene['sidebarWidth'] <= 95 and scene['navLabels'] == [])
            js("tab('gallery')")
            wait("document.querySelectorAll('#gal img').length===15 && ![...document.querySelectorAll('#gal .placeholder')].some(e=>e.textContent.includes('Carregando'))", 20)
            scene = shot('16-gallery-narrow-980')
            check('Janela estreita: galeria em 3 colunas sem corte', scene['columns'] == 3 and scene['thumbs'] == 15
                  and scene['placeholders'] == [] and scene['footer'] and scene['footer']['bottom'] <= scene['viewport'][1] + 1)
            check('Galeria pela navegação carrega miniaturas do cache', scene['heading'] == 'Costa Amalfitana — QA' and scene['navActive'] == ['Galeria'])

            resize(1440, 900)
            if js("innerWidth") < 1200:
                window.resize(1440, 900)
                time.sleep(1.0)
            js("tab('home')")

            # Throttled synthetic download for the in-progress home panel and queue.
            slow_root = workspace / 'em-andamento'
            slow_plan = [(ResolvedMedia(f'http://127.0.0.1:8876/slow/album-{index + 1:02d}.zip', f'album-{index + 1:02d}.zip',
                                        post_label=f'Post {index // 3 + 1}', origin_url='http://127.0.0.1:8876/slow'), slow_root)
                         for index in range(9)]
            controller.options = ThreadOptions(download_path=str(slow_root), all_pages=True, max_pages=1, workers=3,
                                               max_retries=0, delay=0, connections=1, dry_run=False, separate_posts=False,
                                               flat=False, cancel_event=controller.cancel, pause_event=controller.pause)
            controller.settings['recovery'] = False
            controller._prepared(PreparedThread('Costa Amalfitana — QA', slow_root, slow_plan, 3))
            controller.state = 'gallery'
            wait("S.items.length===9", 15)
            js("S.sel=new Set(S.items.map(f=>f.id));start([...S.sel])")
            wait("S.state==='downloading'", 10)
            wait("S.items.filter(f=>['ok','skip','fail'].includes(f.status)).length>=6", 40)
            wait("S.tab==='novo' || true")
            js("tab('home')")
            wait("$('#active-pct').textContent!=='0%' && $('#active-bar').style.width!=='0%'", 8)
            scene = shot('17-home-active-dark-1440', settle=0.35)
            check('Início: painel em andamento com progresso e velocidade', scene['activePct'] not in ('', '0%') and scene['activeSpeed'] not in ('', 'Calculando…')
                  and 'de 9 arquivos' in scene['activeText'])
            js("tab('down')")
            scene = shot('18-queue-dark-1440', settle=0.35)
            check('Fila em andamento: só ativos e pendentes, concluídos saem', js("document.querySelectorAll('#qb .it').length===S.remaining && S.remaining>0 && S.remaining<=3 && [...document.querySelectorAll('#qb .it .state')].every(e=>e.textContent==='Baixando') && $('#d2').textContent.includes('concluídos')"))
            check('Fila: selo de contagem na navegação', scene['queueBadge'] not in ('', '0') and scene['heading'] == 'Baixando')
            wait("S.state==='done'", 60)
            time.sleep(0.3)
            scene = shot('19-queue-done-dark-1440')
            check('Fila concluída: 9 de 9 baixados e selo oculto', len(list(slow_root.rglob('*.zip'))) == 9 and js("$('#queue-count').hidden && $('#qb').textContent.includes('Nenhum arquivo na fila')"))
            check('Fila concluída: título e resumo', scene['heading'] == 'Concluído' or js("$('#d1').textContent==='Concluído'"))
            check('Histórico ganhou a tarefa concluída', controller.history[0]['status'] == 'done' and controller.history[0]['total'] == 9)

            # Real local thread with a failing host: partial state, failures modal, diagnostics and history.
            js("tab('home')")
            js("fill(" + json.dumps(dict(url='http://127.0.0.1:8876/threads/qa', destination=str(workspace / 'downloads'),
                                         delay=0, connections=1, retries=0, workers=2)) + ");$('#an').click()")
            wait("S.state==='partial'", 40)
            js("tab('down')")
            scene = shot('20-queue-partial-dark-1440')
            check('Fila com falha real e botão de repetir', js("!$('#bf').hidden && $('#bf').textContent==='Ver falhas (1)' && $('#b5').textContent==='Tentar falhas de novo' && $('#d2').textContent.includes('1 falhas')"))
            js("$('#bf').click()")
            wait("!$('#fm').hidden")
            scene = shot('21-failures-modal-dark-1440')
            check('Janela de falhas lista o arquivo e o motivo', js("$('#fl').textContent.includes('unavailable') && $('#ft2').textContent==='Falhas (1)' && document.querySelectorAll('#fl button').length===2"))
            js("$('#fx').click()")
            js("tab('diag');$('#timing-refresh').click()")
            wait("!!$('#timing-list tbody tr')", 15)
            shot('22-diagnostics-dark-1440')
            js("tab('hist')")
            scene = shot('23-history-dark-1440')
            check('Histórico lista concluído e parcial com capa e pasta', scene['heading'] == 'Histórico'
                  and js("document.querySelectorAll('#hb button').length>=6 && $('#hb').textContent.includes('Parcial') && $('#hb').textContent.includes('Concluído') && $('#hb').textContent.includes('Costa Amalfitana — QA')"))
            check('Diagnóstico mostra tabela de tempos por arquivo', js("document.querySelectorAll('#timing-list tbody tr').length===6 && $('#timing-summary').textContent.includes('6 de 6')"))

            js("tab('down')")
            wait("S.state==='partial'")
            js("tab('home')")
            scene = shot('24-home-after-dark-1440')
            check('Início após tarefa: última atividade e recentes atualizados', scene['activeHeading'] == 'Última atividade'
                  and '6 de 6 arquivos' in scene['activeText'] and scene['activeSpeed'] == 'Com pendências'
                  and scene['activePct'] == '100%' and scene['heading'] == 'Novo download')
            check('Recentes preservam capas após novas tarefas', scene['recentCovers'] >= 4)

            # Real multi-page analysis held between pages to audit the scanning progress end.
            js("tab('home')")
            js("fill(" + json.dumps(dict(url='http://127.0.0.1:8876/threads/qa-scan', destination=str(workspace / 'downloads'),
                                         delay=0, connections=1, retries=0, workers=2)) + ");$('#vz').click()")
            wait("S.state==='scanning' && S.scan && S.scan.pages_total===2 && S.scan.page_last===2 && S.scan.pages===1 && S.scan.files===2", 10)
            scene = shot('25-home-scanning-dark-1440', settle=0.15)
            check('Início: análise mostra página atual e fim do tópico', scene['activeHeading'] == 'Em andamento'
                  and scene['activeText'] == 'Análise em andamento — QA | Página 1 de 2 · 2 arquivos encontrados'
                  and scene['activePct'] == '50%' and scene['activeBar'] == '50%' and scene['activeSpeed'] == 'Analisando…'
                  and js("!$('#active-bar').parentElement.classList.contains('indet')"))
            wait("S.state==='gallery' && S.items.length===4", 20)
            check('Análise termina na última página e abre a galeria', controller.state == 'gallery' and js("S.scan && Object.keys(S.scan).length===0"))

            # A thread whose pagination has no last-page marker still shows the
            # current page and file count, with an animated (open-ended) bar.
            js("tab('home')")
            js("fill(" + json.dumps(dict(url='http://127.0.0.1:8876/threads/qa-open', destination=str(workspace / 'downloads'),
                                         delay=0, connections=1, retries=0, workers=2)) + ");$('#vz').click()")
            wait("S.state==='scanning' && S.scan && S.scan.pages===1 && S.scan.files===2", 10)
            scene = shot('26-home-scanning-open-dark-1440', settle=0.15)
            check('Início: análise sem última página mostra página e contagem', scene['activeHeading'] == 'Em andamento'
                  and scene['activeText'] == 'Análise sem fim declarado — QA | Página 1 · 2 arquivos encontrados'
                  and scene['activePct'] == '…' and scene['activeSpeed'] == 'Analisando…'
                  and js("$('#active-bar').parentElement.classList.contains('indet') && $('#active-bar').getBoundingClientRect().width > 10"))
            wait("S.state==='gallery' && S.items.length===4 && Object.keys(S.scan).length===0", 20)
            check('Análise sem última página fecha na página final', controller.state == 'gallery' and js("S.items.length===4"))

            controller.cancel_download()
        except Exception:
            errors.append(traceback.format_exc())
            print(traceback.format_exc(), flush=True)
        finally:
            server.shutdown()
            window.destroy()

    webview.start(test, gui='edgechromium', private_mode=True)
    report = {'executable': args.exe, 'error': '', 'checks': checks, 'scenes': scenes}
    exe_report = check_real_exe(Path(args.exe)) if args.exe else None
    if exe_report is not None:
        report['exeLaunch'] = exe_report
        checks.append({'label': 'EXE real abre com a janela BUIDL 2.0.0', 'ok': exe_report['ok']})
        if not exe_report['ok']:
            errors.append('EXE real: ' + json.dumps(exe_report, ensure_ascii=False))
    report['errors'] = errors
    (OUT / 'resultado.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"{len([c for c in checks if c['ok']])}/{len(checks)} verificações; {len(scenes)} capturas; {len(errors)} erros")
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
