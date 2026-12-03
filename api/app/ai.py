import httpx
from typing import Any
from .config import get_settings

async def groq(prompt:str,system:str='You are ApplyPilot, a precise recruiting assistant.')->dict:
    s=get_settings()
    if not s.groq_api_key: raise RuntimeError('GROQ_API_KEY is not configured')
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post('https://api.groq.com/openai/v1/chat/completions',headers={'Authorization':f'Bearer {s.groq_api_key}'},json={'model':'llama-3.3-70b-versatile','messages':[{'role':'system','content':system},{'role':'user','content':prompt}],'temperature':0.2,'response_format':{'type':'json_object'}})
        r.raise_for_status(); return r.json()

async def gemini(prompt:str)->dict:
    s=get_settings()
    if not s.gemini_api_key: raise RuntimeError('GEMINI_API_KEY is not configured')
    url=f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={s.gemini_api_key}'
    async with httpx.AsyncClient(timeout=90) as client:
        r=await client.post(url,json={'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'temperature':0.2,'responseMimeType':'application/json'}})
        r.raise_for_status(); return r.json()
