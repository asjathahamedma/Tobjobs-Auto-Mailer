from pydantic import BaseModel, Field
from typing import Any

class Profile(BaseModel):
    full_name: str|None=None; email:str|None=None; phone:str|None=None; location:str|None=None
    work_authorization:str|None=None; notice_period:str|None=None
    expected_salary_min:int|None=None; expected_salary_max:int|None=None
    expected_salary_currency:str='USD'; linkedin_url:str|None=None; github_url:str|None=None
    portfolio_url:str|None=None; skills_experience:dict[str,Any]={}; standard_answers:dict[str,Any]={}
    target_countries:list[str]=[]; remote_preference:str|None=None
    platform_caps:dict[str,int]={}; approval_mode_by_platform:dict[str,bool]={}

class StatusUpdate(BaseModel): status:str; notes:str|None=None
class ApplicationLog(BaseModel):
    job_id:str|None=None; platform:str; apply_method:str='manual'; status:str='applied'
    apply_url:str|None=None; answers_used:dict[str,Any]={}; failure_reason:str|None=None
    job:dict[str,Any]|None=None
class AnswerRequest(BaseModel): question:str
class ScoreResponse(BaseModel): fit_score:int=Field(ge=0,le=100); reasons:list[str]=[]
