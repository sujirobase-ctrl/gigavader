"""Conservative scan estimates from observed progress, never a promised finish."""
import math

def estimate_scan(stats, now):
    elapsed=max(0,now-stats.get('started_at',now))
    quiet=max(0,now-stats.get('activity_at',now))
    total=max(0,int(stats.get('pages_total',0)))
    done=max(0,int(stats.get('pages_done',0)))
    page_total=max(0,int(stats.get('page_links_total',0)))
    page_done=max(0,int(stats.get('page_links_done',0)))
    # After a page finishes, its links must not be counted a second time.
    fraction=min(1,page_done/page_total) if page_total and stats.get('pages',0)>done else 0
    work=done+fraction
    eta=None
    if total and elapsed>=3 and work>=.25 and quiet<15 and work<total:
        eta=max(1,math.ceil(elapsed/max(work,.01)*(total-work)))
    percent=min(98,int(work/total*100)) if total else None
    return dict(elapsed_seconds=int(elapsed),quiet_seconds=int(quiet),eta_seconds=eta,
                percent=percent,total_confirmed=bool(total),
                active_queries=int(stats.get('active_queries',0)),
                queries_done=int(stats.get('queries_done',0)),
                links_done=int(stats.get('links_done',0)),links_total=int(stats.get('links_total',0)))
