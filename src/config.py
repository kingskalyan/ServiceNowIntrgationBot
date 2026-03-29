from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    telegram_bot_token: str = "your_telegram_bot_token_here"
    groq_api_key: str = "your_groq_api_key_here"
    log_level: str = "INFO"
    database_url: str = "sqlite:///bot_memory.db"
    servicenow_instance: str = ""
    servicenow_user: str = ""
    servicenow_password: str = ""

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
