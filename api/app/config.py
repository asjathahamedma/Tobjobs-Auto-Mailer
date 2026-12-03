from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str = ''
    supabase_url: str = 'https://moholagprsmcxctnedlu.supabase.co'
    supabase_service_role_key: str = ''
    supabase_jwt_secret: str = ''
    groq_api_key: str = ''
    gemini_api_key: str = ''
    google_client_id: str = ''
    google_client_secret: str = ''
    google_redirect_uri: str = ''
    adzuna_app_id: str = ''
    adzuna_app_key: str = ''
    reed_api_key: str = ''
    rapidapi_key: str = ''
    allowed_origins: str = 'http://localhost:3000'
    daily_cap_default: int = 15

@lru_cache
def get_settings() -> Settings:
    return Settings()
