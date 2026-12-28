from src.scan_progress import estimate_scan

def test_eta_uses_completed_pages_and_current_link_fraction():
    value=estimate_scan(dict(started_at=100,activity_at=119,pages_total=12,pages_done=6,pages=7,
                             page_links_done=4,page_links_total=8,links_done=52,links_total=56),120)
    assert value['eta_seconds']==17 and value['percent']==54
    assert value['elapsed_seconds']==20 and value['quiet_seconds']==1

def test_eta_unknown_total_or_stalled_server_is_not_a_promise():
    stats=dict(started_at=100,activity_at=110,pages_done=2,pages=3,page_links_done=1,page_links_total=2)
    assert estimate_scan(stats,120)['eta_seconds'] is None
    value=estimate_scan(dict(stats,pages_total=12),130)
    assert value['eta_seconds'] is None and value['quiet_seconds']==20

def test_finished_page_is_not_counted_twice_and_busy_never_displays_100():
    stats=dict(started_at=100,activity_at=119,pages_total=12,pages_done=6,pages=6,page_links_done=8,page_links_total=8)
    assert estimate_scan(stats,120)['percent']==50
    assert estimate_scan(dict(stats,pages_total=6),120)['percent']==98
