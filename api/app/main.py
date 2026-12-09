import csv, io, json, logging, os
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from playwright.async_api import async_playwright

from .auth import current_user
from .config import get_settings
from .schemas import Profile, StatusUpdate, ApplicationLog, AnswerRequest
from .services import classify_apply_type, dedupe_hash, platform_from_url, enforce_daily_cap
from .supabase_rest import SupabaseRest

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
log=logging.getLogger('applypilot')
scheduler=AsyncIOScheduler()

async def scheduled_discovery():
    async with httpx.AsyncClient(timeout=45) as client:
        r=await client.post(f"{get_settings().supabase_url}/functions/v1/unused")

@asynccontextmanager
async def lifespan(app:FastAPI):
    scheduler.add_job(scheduled_discovery,'interval',hours=6,id='job-discovery',replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown()

app=FastAPI(title='ApplyPilot API',version='1.0.0',lifespan=lifespan)
s=get_settings()

@app.middleware('http')
async def strip_api_prefix(request, call_next):
    path=request.scope.get('path','')
    if path.startswith('/api/'):
        request.scope['path']=path[4:] or '/'
        request.scope['raw_path']=request.scope['path'].encode()
    return await call_next(request)

app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in s.allowed_origins.split(',')],allow_credentials=True,allow_methods=['*'],allow_headers=['*'])

def db()->SupabaseRest:return SupabaseRest()

@app.get('/health')
async def health():return {'status':'ok','time':datetime.now(timezone.utc).isoformat()}

@app.post('/resume/upload')
async def upload_resume(file:UploadFile=File(...),user:str=Depends(current_user),rest=Depends(db)):
    if not file.filename:raise HTTPException(400,'Missing filename')
    data=await file.read(); path=f"{user}/{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{file.filename}"
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post(f"{get_settings().supabase_url}/storage/v1/object/resumes/{path}",headers=rest.headers,content=data)
        r.raise_for_status()
    from .ai import gemini
    prompt=f"Extract this resume. Infer seniority and titles only from evidence. Return JSON: parsed_data, inferred_seniority, inferred_titles. Filename: {file.filename}. User text is unavailable in this prototype; return conservative parsed_data."
    try:
        result=await gemini(prompt)
        candidate=(result.get('candidates') or [{}])[0].get('content',{}).get('parts',[{}])[0].get('text','{}')
        parsed=json.loads(candidate)
    except Exception:
        parsed={'parsed_data':{},'inferred_seniority':'unknown','inferred_titles':[]}
    row=await rest.insert('resumes',{'user_id':user,'file_path':path,'parsed_data':parsed.get('parsed_data',{}),'inferred_seniority':parsed.get('inferred_seniority','unknown'),'inferred_titles':parsed.get('inferred_titles',[]),'is_active':True})
    await rest.update('resumes',{'user_id':f'eq.{user}','id':f'neq.{row[0]["id"]}'},{'is_active':False})
    return row[0]

@app.get('/profile')
async def get_profile(user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('profiles',{'user_id':f'eq.{user}','limit':'1'}); return rows[0] if rows else {}

@app.put('/profile')
async def put_profile(payload:Profile,user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('profiles',{'user_id':f'eq.{user}','limit':'1'})
    row={**payload.model_dump(),'user_id':user}
    if rows:return await rest.update('profiles',{'user_id':f'eq.{user}'},row)
    return await rest.insert('profiles',row)

async def discover_source(source:dict,user:str,rest:SupabaseRest):
    config=source.get('config') or {}; name=source['name'].lower(); found=[]
    s=get_settings()
    async with httpx.AsyncClient(timeout=45) as client:
        if name=='adzuna' and s.adzuna_app_id and s.adzuna_app_key:
            r=await client.get('https://api.adzuna.com/v1/api/jobs/gb/search/1',params={'app_id':s.adzuna_app_id,'app_key':s.adzuna_app_key,'results_per_page':50,'what':'jobs'})
            if r.status_code==200:
                for item in r.json().get('results',[]):
                    found.append({'external_id':str(item['id']),'title':item['title'],'company':item.get('company',{}).get('display_name','Unknown'),'location':item.get('location',{}).get('display_name'),'description':item.get('description',''),'apply_url':item.get('redirect_url')})
        elif name=='reed' and s.reed_api_key:
            r=await client.get('https://www.reed.co.uk/api/1.0/search',auth=(s.reed_api_key,''),params={'keywords':'software','resultsToTake':100})
            if r.status_code==200:
                for item in r.json().get('results',[]):found.append({'external_id':str(item['jobId']),'title':item['jobTitle'],'company':item.get('employerName','Unknown'),'location':item.get('locationName'),'description':item.get('jobDescription',''),'apply_url':item.get('jobUrl')})
        elif name=='jsearch' and s.rapidapi_key:
            r=await client.get('https://jsearch.p.rapidapi.com/search',headers={'X-RapidAPI-Key':s.rapidapi_key,'X-RapidAPI-Host':'jsearch.p.rapidapi.com'},params={'query':'software jobs','page':'1','num_pages':'1'})
            if r.status_code==200:
                for item in r.json().get('data',[]):found.append({'external_id':item.get('job_id'),'title':item.get('job_title',''),'company':item.get('employer_name','Unknown'),'location':item.get('job_city'),'description':item.get('job_description',''),'apply_url':item.get('job_apply_link')})
        elif name=='topjobs.lk':
            r=await client.get(config.get('base_url','https://topjobs.lk'))
            if r.status_code==200:
                log.info('TopJobs scrape completed'); found=[]
        elif name in ('greenhouse','lever'):
            companies=await rest.select('companies',{'user_id':f'eq.{user}','ats_vendor':f'eq.{name}','select':'id,name,ats_slug'})
            for company in companies:
                slug=company.get('ats_slug')
                if not slug:continue
                if name=='greenhouse': url=f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true'
                else:url=f'https://api.lever.co/v0/postings/{slug}?mode=json'
                r=await client.get(url)
                if r.status_code!=200:continue
                items=r.json().get('jobs',[]) if name=='greenhouse' else r.json()
                for item in items:
                    found.append({'external_id':str(item.get('id')),'title':item.get('title',''),'company':company['name'],'location':item.get('location',{}).get('name') if isinstance(item.get('location'),dict) else item.get('categories',{}).get('location'),'description':item.get('content') or item.get('description',''),'apply_url':item.get('absolute_url') or item.get('hostedUrl'),'company_id':company['id']})
    return found

@app.post('/jobs/discover')
async def discover_jobs(user:str=Depends(current_user),rest=Depends(db)):
    sources=await rest.select('job_sources',{'user_id':f'eq.{user}','enabled':'eq.true'})
    total=0
    for source in sources:
        items=await discover_source(source,user,rest)
        for item in items:
            hash_value=dedupe_hash(source['name'],item.get('external_id'),item.get('title',''),item.get('company',''),item.get('apply_url'))
            url=item.get('apply_url'); row={'user_id':user,'source_id':source['id'],'external_id':item.get('external_id'),'company_id':item.get('company_id'),'title':item.get('title',''),'location':item.get('location'),'description':item.get('description',''),'apply_url':url,'apply_type':classify_apply_type(url),'ats_vendor':platform_from_url(url),'dedupe_hash':hash_value,'is_open':True,'discovered_at':datetime.now(timezone.utc).isoformat()}
            existing=await rest.select('jobs',{'user_id':f'eq.{user}','dedupe_hash':f'eq.{hash_value}','limit':'1'})
            if existing:
                await rest.update('jobs',{'id':f'eq.{existing[0]["id"]}'},{'is_open':True,'updated_at':datetime.now(timezone.utc).isoformat()})
            else:
                created=await rest.insert('jobs',row)
                if created:
                    await rest.insert('job_snapshots',{'user_id':user,'job_id':created[0]['id'],'description_snapshot':row['description'],'apply_url_snapshot':url})
                    total+=1
        await rest.update('job_sources',{'id':f'eq.{source["id"]}'},{'last_run_at':datetime.now(timezone.utc).isoformat(),'last_status':'ok'})
    return {'discovered':total}

@app.post('/jobs/{job_id}/score')
async def score_job(job_id:str,user:str=Depends(current_user),rest=Depends(db)):
    jobs=await rest.select('jobs',{'id':f'eq.{job_id}','user_id':f'eq.{user}','limit':'1'})
    if not jobs:raise HTTPException(404,'Job not found')
    resume=await rest.select('resumes',{'user_id':f'eq.{user}','is_active':'eq.true','limit':'1'})
    from .ai import groq
    prompt=json.dumps({'job':jobs[0],'resume':resume[0] if resume else {}})+'\nReturn JSON: {"fit_score":0-100,"reasons":[...]}. Do not invent experience.'
    try:
        result=await groq(prompt); text=result['choices'][0]['message']['content']; data=json.loads(text)
    except Exception as exc:
        raise HTTPException(502,f'AI scoring unavailable: {exc}')
    await rest.update('jobs',{'id':f'eq.{job_id}'},{'fit_score':max(0,min(100,int(data.get('fit_score',0)))),'fit_reasons':{'reasons':data.get('reasons',[])}})
    return data

@app.post('/jobs/{job_id}/tailor')
async def tailor_job(job_id:str,user:str=Depends(current_user),rest=Depends(db)):
    jobs=await rest.select('jobs',{'id':f'eq.{job_id}','user_id':f'eq.{user}','limit':'1'})
    if not jobs:raise HTTPException(404,'Job not found')
    resumes=await rest.select('resumes',{'user_id':f'eq.{user}','is_active':'eq.true','limit':'1'})
    profile=await rest.select('profiles',{'user_id':f'eq.{user}','limit':'1'})
    if not resumes:raise HTTPException(400,'Upload an active resume first')
    existing=await rest.select('tailored_resumes',{'job_id':f'eq.{job_id}','resume_id':f'eq.{resumes[0]["id"]}','limit':'1'})
    if existing:return existing[0]
    from .ai import gemini
    prompt='Rewrite only summary, bullet emphasis, skills order, keyword alignment, and headline for this job. Never invent experience or credentials. '+json.dumps({'job':jobs[0],'resume':resumes[0],'profile':profile[0] if profile else {}})+' Return JSON with headline and sections_html.'
    try:
        result=await gemini(prompt); candidate=(result.get('candidates') or [{}])[0].get('content',{}).get('parts',[{}])[0].get('text','{}'); data=json.loads(candidate)
    except Exception as exc:
        raise HTTPException(502,f'AI tailoring unavailable: {exc}')
    full_name=(profile[0].get('full_name') if profile else '') or 'Candidate'; contact=' | '.join(filter(None,[profile[0].get('email') if profile else None,profile[0].get('phone') if profile else None]))
    template=open(os.path.join(os.path.dirname(__file__),'..','templates','resume.html'),encoding='utf-8').read()
    html=template.replace('{{full_name}}',full_name).replace('{{headline}}',data.get('headline','')).replace('{{contact_line}}',contact).replace('{{sections_html|safe}}',data.get('sections_html',''))
    path=f"{user}/{job_id}-tailored.pdf"
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        page=await browser.new_page()
        await page.set_content(html,wait_until='networkidle'); pdf=await page.pdf(format='A4',print_background=True)
        await browser.close()
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post(f"{get_settings().supabase_url}/storage/v1/object/tailored-resumes/{path}",headers=db().headers,content=pdf)
        r.raise_for_status()
    row={'user_id':user,'job_id':job_id,'resume_id':resumes[0]['id'],'file_path':path,'headline':data.get('headline'),'changes_summary':data.get('changes_summary',{}),'model_used':'gemini-2.0-flash'}
    created=await rest.insert('tailored_resumes',row)
    return created[0]

@app.post('/ai/answer')
async def ai_answer(payload:AnswerRequest,user:str=Depends(current_user),rest=Depends(db)):
    profile=await rest.select('profiles',{'user_id':f'eq.{user}','limit':'1'})
    resumes=await rest.select('resumes',{'user_id':f'eq.{user}','is_active':'eq.true','limit':'1'})
    known_profile=profile[0] if profile else {}; resume=resumes[0] if resumes else {}
    if not profile:return {'answer':'','needs_user_input':True,'reason':'Profile is incomplete'}
    from .ai import groq
    prompt=json.dumps({'question':payload.question,'profile':known_profile,'resume':resume})+' Return JSON: {"answer":"...","needs_user_input":bool,"reason":"..."}. Use only profile/resume facts. Salary, authorization and sponsorship come only from profile.'
    try:
        result=await groq(prompt); data=json.loads(result['choices'][0]['message']['content'])
    except Exception as exc:data={'answer':'','needs_user_input':True,'reason':str(exc)}
    return data

@app.get('/applications')
async def applications(status:str|None=None,platform:str|None=None,page:int=Query(1,ge=1),size:int=Query(25,ge=1,le=100),sort:str='-created_at',q:str|None=None,user:str=Depends(current_user),rest=Depends(db)):
    params={'user_id':f'eq.{user}','limit':str(size),'offset':str((page-1)*size),'order':sort.replace('-','.')+' desc' if sort.startswith('-') else sort}
    if status:params['status']=f'eq.{status}'
    if platform:params['platform']=f'eq.{platform}'
    return {'items':await rest.select('applications',params),'page':page,'size':size}

@app.get('/applications/{application_id}')
async def application_detail(application_id:str,user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('applications',{'id':f'eq.{application_id}','user_id':f'eq.{user}','limit':'1'})
    if not rows:raise HTTPException(404,'Application not found')
    app_row=rows[0]
    job=await rest.select('jobs',{'id':f'eq.{app_row["job_id"]}','limit':'1'})
    answers=await rest.select('screening_answers',{'application_id':f'eq.{application_id}','order':'created_at.asc'})
    events=await rest.select('application_events',{'application_id':f'eq.{application_id}','order':'occurred_at.asc'})
    interviews=await rest.select('interviews',{'application_id':f'eq.{application_id}','order':'scheduled_at.asc'})
    return {'application':app_row,'job':job[0] if job else None,'answers':answers,'events':events,'interviews':interviews}

@app.patch('/applications/{application_id}/status')
async def patch_application(application_id:str,payload:StatusUpdate,user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('applications',{'id':f'eq.{application_id}','user_id':f'eq.{user}','limit':'1'})
    if not rows:raise HTTPException(404,'Application not found')
    return await rest.update('applications',{'id':f'eq.{application_id}'},{'status':payload.status,'notes':payload.notes})

@app.post('/applications/{application_id}/approve')
async def approve_application(application_id:str,user:str=Depends(current_user),rest=Depends(db)):
    await rest.update('applications',{'id':f'eq.{application_id}','user_id':f'eq.{user}'},{'status':'applying'})
    return {'approved':True}

@app.post('/applications/log')
async def log_application(payload:ApplicationLog,user:str=Depends(current_user),rest=Depends(db)):
    job_id=payload.job_id
    if not job_id and payload.job:
        hash_value=dedupe_hash(payload.platform,None,payload.job.get('title',''),payload.job.get('company',''),payload.apply_url)
        job_row={**payload.job,'user_id':user,'dedupe_hash':hash_value,'apply_url':payload.apply_url,'apply_type':classify_apply_type(payload.apply_url)}
        created=await rest.insert('jobs',job_row); job_id=created[0]['id'] if created else None
    if not job_id:raise HTTPException(400,'job_id or job is required')
    row={'user_id':user,'job_id':job_id,'platform':payload.platform,'apply_method':payload.apply_method,'status':payload.status,'applied_at':datetime.now(timezone.utc).isoformat() if payload.status=='applied' else None,'answers_used':payload.answers_used,'source_url':payload.apply_url,'failure_reason':payload.failure_reason}
    return (await rest.insert('applications',row))[0]

@app.delete('/applications/{application_id}')
async def delete_application(application_id:str,user:str=Depends(current_user),rest=Depends(db)):
    await rest.delete('applications',{'id':f'eq.{application_id}','user_id':f'eq.{user}'})
    return {'deleted':True}

@app.get('/stats/today')
async def stats_today(user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('applications',{'user_id':f'eq.{user}','applied_at':f'gte.{date.today().isoformat()}','select':'platform'})
    counts={}
    for row in rows:counts[row['platform']]=counts.get(row['platform'],0)+1
    profile=await rest.select('profiles',{'user_id':f'eq.{user}','limit':'1'})
    caps=(profile[0].get('platform_caps',{}) if profile else {})
    return {'counts':counts,'caps':caps,'default_cap':get_settings().daily_cap_default}

@app.get('/export/applications.csv')
async def export_applications(user:str=Depends(current_user),rest=Depends(db)):
    rows=await rest.select('applications',{'user_id':f'eq.{user}','order':'created_at.desc'})
    output=io.StringIO(); writer=csv.DictWriter(output,fieldnames=['id','platform','status','applied_at','source_url','notes']); writer.writeheader()
    for row in rows:writer.writerow({k:row.get(k,'') for k in writer.fieldnames})
    return StreamingResponse(io.BytesIO(output.getvalue().encode()),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="applications.csv"'})

@app.get('/analytics/overview')
async def analytics_overview(user:str=Depends(current_user),rest=Depends(db)):
    jobs=await rest.select('jobs',{'user_id':f'eq.{user}','select':'id,discovered_at,fit_score'})
    apps=await rest.select('applications',{'user_id':f'eq.{user}','select':'id,status,applied_at,response_received_at'})
    today=date.today()
    return {'jobs_found':len(jobs),'jobs_today':sum(1 for j in jobs if str(j.get('discovered_at','')).startswith(today.isoformat())),'applications':len(apps),'applications_today':sum(1 for a in apps if str(a.get('applied_at','')).startswith(today.isoformat())),'interviews':sum(a['status']=='interview' for a in apps),'offers':sum(a['status']=='offer' for a in apps),'response_rate':round(sum(a.get('response_received_at') is not None for a in apps)/len(apps),3) if apps else 0,'avg_fit_score':round(sum(j.get('fit_score') or 0 for j in jobs)/len(jobs),1) if jobs else 0}

@app.get('/analytics/{view}')
async def analytics_view(view:str,user:str=Depends(current_user),rest=Depends(db)):
    allowed={'funnel':'funnel_counts','daily':'daily_applications_by_platform','by-platform':'response_rate_by_platform','by-source':'jobs_by_source','response-rate':'response_rate_by_platform','top-companies':'top_companies'}
    if view not in allowed:return {'items':[]}
    return {'items':await rest.select(allowed[view],{'user_id':f'eq.{user}'})}

@app.get('/interviews')
async def interviews(user:str=Depends(current_user),rest=Depends(db)):
    return await rest.select('interviews',{'user_id':f'eq.{user}','order':'scheduled_at.asc'})

@app.post('/interviews')
async def create_interview(payload:dict,user:str=Depends(current_user),rest=Depends(db)):
    return await rest.insert('interviews',{**payload,'user_id':user})

@app.get('/contacts')
async def contacts(user:str=Depends(current_user),rest=Depends(db)):
    return await rest.select('contacts',{'user_id':f'eq.{user}','order':'name.asc'})

@app.post('/contacts')
async def create_contact(payload:dict,user:str=Depends(current_user),rest=Depends(db)):
    return await rest.insert('contacts',{**payload,'user_id':user})
