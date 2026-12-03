import hashlib, re

PLATFORM_PATTERNS = (
    ('linkedin','linkedin.com'),('indeed','indeed.com'),('greenhouse','greenhouse.io'),
    ('lever','lever.co'),('ashby','ashbyhq.com'),('workable','workable.com'))

def classify_apply_type(url:str|None)->str:
    if not url: return 'manual'
    u=url.lower()
    if 'mailto:' in u: return 'email'
    if any(host in u for host in ('greenhouse.io','lever.co','ashbyhq.com','workable.com','linkedin.com/jobs','indeed.com')):
        return 'ats_auto'
    return 'board_assisted'

def dedupe_hash(source:str, external_id:str|None, title:str, company:str, apply_url:str|None)->str:
    seed='|'.join((source,external_id or '',re.sub(r'[^a-z0-9]+',' ',title.lower()).strip(),re.sub(r'[^a-z0-9]+',' ',company.lower()).strip(),apply_url or ''))
    return hashlib.sha256(seed.encode()).hexdigest()

def platform_from_url(url:str|None)->str:
    u=(url or '').lower()
    for name,host in PLATFORM_PATTERNS:
        if host in u:return name
    return 'manual'

def enforce_daily_cap(profile:dict, platform:str, today_count:int)->bool:
    caps=profile.get('platform_caps') or {}; daily=caps.get(platform)
    return today_count < int(daily) if daily is not None else today_count < int(profile.get('daily_cap_default',15))
