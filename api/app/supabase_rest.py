import httpx
from typing import Any
from .config import get_settings

class SupabaseRest:
    def __init__(self):
        s = get_settings(); self.base=s.supabase_url.rstrip('/')
        self.headers={'apikey':s.supabase_service_role_key,'Authorization':f'Bearer {s.supabase_service_role_key}','Content-Type':'application/json'}
    async def request(self,method:str,path:str,params:dict|None=None,json:Any=None) -> Any:
        async with httpx.AsyncClient(timeout=30) as client:
            r=await client.request(method,f'{self.base}/rest/v1/{path}',headers=self.headers,params=params,json=json)
            r.raise_for_status()
            return r.json() if r.content else None
    async def select(self,table:str,params:dict|None=None): return await self.request('GET',table,params=params)
    async def insert(self,table:str,row:dict|list): return await self.request('POST',table,json=row)
    async def update(self,table:str,params:dict,row:dict): return await self.request('PATCH',table,params=params,json=row)
    async def delete(self,table:str,params:dict): return await self.request('DELETE',table,params=params)
