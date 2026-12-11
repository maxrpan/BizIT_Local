from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
class Register(BaseModel):
    name: str=Field(min_length=1,max_length=100)
    email: str=Field(min_length=3,max_length=254,pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: str=Field(min_length=12,max_length=128)
class Login(BaseModel):
    email: str=Field(max_length=254)
    password: str=Field(max_length=128)
class Role(BaseModel):
    role: Literal['customer','provider']
class TextIn(BaseModel):
    text: str=Field(min_length=1,max_length=12000)
class Passport(BaseModel):
    model_config=ConfigDict(extra='forbid')
    industry: str|None=None
    process: str|None=None
    pain: str|None=None
    baseline: str|None=None
    goal: str|None=None
    kpi: list[str]=Field(default_factory=list,max_length=10)
    data: str|None=None
    constraints: str|None=None
    budget_rub: int|None=Field(default=None,ge=0,le=1000000000)
    deadline_days: int|None=Field(default=None,ge=1,le=3650)
    skills: list[str]=Field(default_factory=list,max_length=20)
    hypotheses: list[str]=Field(default_factory=list,max_length=5)
    route: Literal['buy','adapt','build','non_ai','unknown']='unknown'
class ProviderProfile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    company: str|None=None
    kind: Literal['company','individual','talent']='company'
    skills: list[str]=Field(default_factory=list,max_length=30)
    industries: list[str]=Field(default_factory=list,max_length=20)
    products: list[str]=Field(default_factory=list,max_length=20)
    evidence: list[str]=Field(default_factory=list,max_length=20)
    limitations: str|None=None
    price_min_rub: int|None=Field(default=None,ge=0,le=1000000000)
    available_days: int|None=Field(default=None,ge=0,le=3650)
    free_poc: bool=False
class AIResponse(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reply: str=Field(min_length=1,max_length=12000)
    passport: Passport|None=None
    provider: ProviderProfile|None=None
class Invite(BaseModel):
    project_id:str
    provider_id:str
