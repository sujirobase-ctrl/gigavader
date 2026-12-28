"""Thread coverage evidence, independent of gallery and progress counters."""
from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def display_url(value):
    parts = urlsplit(value)
    return urlunsplit((parts.scheme, parts.hostname or '', parts.path, '', ''))


class Coverage:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.RLock()
        self.data = dict(version=1, url='', scan='none', scope='', next_url='', pages={}, files={})
        self.save_error = ''
        if self.path:
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('version') == 1:
                    self.data = saved
                    if saved['scan'] == 'scanning':
                        saved['scan'] = 'interrupted'
                    for row in saved['files'].values():
                        if row['status'] in ('queued', 'requesting'):
                            row['status'] = 'interrupted'
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def reset(self, url, scope):
        with self.lock:
            self.data = dict(version=1, url=url, scan='scanning', scope=scope,
                             next_url=url, pages={}, files={})
        self.save()

    def page(self, number, url, status, posts=None, next_url=''):
        with self.lock:
            row = self.data['pages'].setdefault(str(number), dict(number=number, url=url, posts={}))
            row.update(status=status)
            self.data['next_url'] = next_url
            for post in posts or []:
                row['posts'].setdefault(post.post_id or post.label,
                    dict(label=post.label, status='pending', links=[], other=[]))

    def post(self, post, matches, other, excluded=False, pending=False):
        with self.lock:
            page = self.data['pages'].setdefault(str(post.page_number),
                dict(number=post.page_number, url='', status='read', posts={}))
            page['posts'][post.post_id or post.label] = dict(label=post.label,
                status='excluded' if excluded else 'pending' if pending else 'examined', other=other,
                links=[dict(url=m.url, status='pending', keys=[]) for m in matches])

    def resolved(self, post, url, media):
        with self.lock:
            row = self.data['pages'][str(post.page_number)]['posts'][post.post_id or post.label]
            for link in row['links']:
                if link['url'] == url:
                    link.update(status='resolved' if media else 'unresolved',
                                keys=list(dict.fromkeys(m.state_key for m in media)))
            for m in media:
                self.data['files'].setdefault(m.state_key,
                    dict(name=m.filename or display_url(m.url), status='not_selected', gets=0,
                         first='', last='', message=''))

    def status(self, key, status, message=''):
        with self.lock:
            if key in self.data['files']:
                self.data['files'][key].update(status=status, message=message)

    def select(self, keys):
        with self.lock:
            for key in keys:
                if key in self.data['files']:
                    self.data['files'][key].update(status='queued', message='')

    def attach_catalog(self, prepared, url=None):
        """A restored queue must never inherit evidence from another scan."""
        with self.lock:
            if (url is None or url == self.data['url']) and all(m.state_key in self.data['files'] for m, _ in prepared.plan):
                return
            self.data = dict(version=1, url=url or '', scan='incomplete', next_url='',
                scope='Catálogo recuperado; sem registro das páginas da análise original', pages={}, files={})
            posts = {}
            self.data['pages']['0'] = dict(number=0, url='', status='unverified', posts=posts)
            for media, _ in prepared.plan:
                posts.setdefault(media.post_label, dict(label=media.post_label or 'Publicação não identificada',
                    status='pending', links=[], other=[]))['links'].append(
                        dict(url=media.origin_url or media.state_key, status='resolved', keys=[media.state_key]))
                self.data['files'][media.state_key] = dict(name=media.filename or display_url(media.url),
                    status='not_selected', gets=0, first='', last='', message='')

    def request(self, key):
        with self.lock:
            row = self.data['files'].get(key)
            if row is not None:
                now = datetime.now().astimezone().isoformat(timespec='seconds')
                row.update(gets=row['gets'] + 1, status='requesting', last=now)
                if not row['first']:
                    row['first'] = now

    def finish_download(self, cancelled):
        with self.lock:
            for row in self.data['files'].values():
                if row['status'] in ('queued', 'requesting'):
                    row['status'] = 'interrupted' if cancelled else 'not_started'
        self.save()

    def finish_scan(self, status):
        with self.lock:
            self.data['scan'] = status
        self.save()

    def save(self):
        if not self.path:
            return
        with self.lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = self.path.with_suffix('.tmp')
                temp.write_text(json.dumps(self.data, ensure_ascii=False), encoding='utf-8')
                temp.replace(self.path)
                self.save_error = ''
            except OSError:
                self.save_error = 'Não foi possível salvar a conferência em disco.'

    def copy_text(self, page=0):
        report = self.report(page, full=True)
        return report['summary'] + '\n\n' + report['text']

    def report(self, page=0, offset=0, *, full=False):
        labels = dict(none='Sem análise registrada', scanning='Análise em andamento',
            complete='Análise do escopo concluída', interrupted='Interrompido', incomplete='Análise incompleta',
            requesting='Tentativa de download iniciada', queued='Na fila, sem nova tentativa',
            not_selected='Não selecionado para baixar', not_started='Não iniciado',
            completed='Baixado / entregue', existing='Já existente e verificado', failed='Falha',
            filtered='Excluído por filtro', skipped='Ignorado / simulação',
            pending='Ainda não examinado', excluded='Publicação excluída da seleção',
            examined='Publicação examinada', read='Página lida', failed_page='Falha ao ler página',
            unverified='Página original não registrada')
        with self.lock:
            d = self.data
            files = d['files']
            counts = Counter(row['status'] for row in files.values())
            pages = sorted(d['pages'].values(), key=lambda row: row['number'])
            links = [link for p in pages for post in p['posts'].values() for link in post['links']]
            unresolved = sum(link['status'] == 'unresolved' for link in links)
            pending = sum(link['status'] == 'pending' for link in links)
            other = sum(len(post['other']) for p in pages for post in p['posts'].values())
            attempted = sum(row['gets'] > 0 for row in files.values())
            summary = (f"{labels.get(d['scan'], d['scan'])} · {d['scope']}\n"
                + (f"Thread: {display_url(d['url'])}\n" if d['url'] else '') +
                f"{sum(p['status'] == 'read' for p in pages)} páginas lidas · "
                f"{sum(len(p['posts']) for p in pages)} publicações · {len(files)} arquivos únicos resolvidos\n"
                f"Arquivos com tentativa de download iniciada: {attempted} · {counts['existing']} já existentes verificados\n"
                f"{counts['completed']} concluídos · {counts['failed']} falhas · "
                f"{sum(not row['gets'] and row['status'] != 'existing' for row in files.values())} sem tentativa de download\n"
                f"{unresolved} links sem resolução · {pending} links ainda não resolvidos · "
                f"{other} outras referências HTTP não classificadas\n"
                "Tentativa iniciada não significa download concluído. Referências não classificadas podem ser páginas ou miniaturas. "
                "Conteúdo oculto, removido ou não reconhecido exige conferência no site.")
            if d['next_url']:
                summary += '\nPróxima página pendente: ' + display_url(d['next_url'])
            if self.save_error:
                summary += '\n' + self.save_error
            entries = []
            chosen = next((p for p in pages if p['number'] == int(page)), None)
            if chosen:
                entries.append(f"Página {page}: {labels.get(chosen['status'], chosen['status'])}")
                for post in chosen['posts'].values():
                    entries.append(f"\n{post['label']} — {labels.get(post['status'], post['status'])}")
                    if not post['links'] and post['status'] == 'examined':
                        entries.append('Nenhum link de mídia compatível identificado nesta publicação.')
                    for link in post['links']:
                        state = {'pending':'Resolução pendente', 'unresolved':'Tentativa de resolução sem arquivo',
                                 'resolved':'Resolvido'}.get(link['status'], link['status'])
                        entries.append(state + ': ' + display_url(link['url']))
                        for key in link['keys']:
                            row = files[key]
                            entries.append(f"  {row['name']} — {labels.get(row['status'], row['status'])} · "
                                           f"Solicitações GET: {row['gets']}" +
                                           (f" · última: {row['last']}" if row['last'] else '') +
                                           (f" · {row['message']}" if row['message'] else ''))
                    for url in post['other']:
                        entries.append('Não classificado como mídia: ' + display_url(url))
            offset = max(0, int(offset))
            return dict(summary=summary, scan=d['scan'], counts=dict(counts), attempted=attempted,
                unresolved=unresolved, pending=pending, other=other, total_files=len(files),
                pages=[dict(number=p['number'], status=p['status'], posts=len(p['posts'])) for p in pages],
                text='\n'.join(entries[offset:] if full else entries[offset:offset + 200]), offset=offset,
                more=False if full else offset + 200 < len(entries))
