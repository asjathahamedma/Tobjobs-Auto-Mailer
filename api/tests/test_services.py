from app.services import classify_apply_type,dedupe_hash,platform_from_url,enforce_daily_cap

def test_apply_type():
    assert classify_apply_type('mailto:jobs@example.com')=='email'
    assert classify_apply_type('https://boards.greenhouse.io/acme/jobs/1')=='ats_auto'
    assert classify_apply_type('https://example.com/jobs/1')=='board_assisted'

def test_dedupe_hash_stable():
    a=dedupe_hash('Greenhouse','1','Engineer','Acme','https://example.com')
    b=dedupe_hash('Greenhouse','1','Engineer','Acme','https://example.com')
    assert a==b and len(a)==64

def test_platform_detection():
    assert platform_from_url('https://lever.co/acme/jobs/1')=='lever'

def test_daily_cap():
    assert enforce_daily_cap({'platform_caps':{'linkedin':2}},'linkedin',1)
    assert not enforce_daily_cap({'platform_caps':{'linkedin':2}},'linkedin',2)
