# Database engine + SessionLocal
# Infrastructure Config only

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.logger import logger

class Settings(BaseSettings):
    SECRET_KEY: str 
    ACCESS_TOKENS_EXPIRE_MINUTES: int
    OLLAMA_MODEL: str 
    OLLAMA_URL: str
    OLLAMA_NUM_CTX: PositiveInt = 8192
    OLLAMA_NUM_PREDICT: PositiveInt | None = None
    ALGORITHM: str
    DATABASE_URL: str
    CHAT_LIMIT: PositiveInt = 10
    CHAT_WINDOW_SECONDS: PositiveInt = 60
    MAX_HISTORY: PositiveInt
    REDIS_URL: str = "redis://localhost:6379/0"
    HISTORY_TTL_SECONDS: PositiveInt = 86400
    RESPONSE_TTL_SECONDS: PositiveInt = 300
    CSV_PATH: str = ""
    DEFAULT_PASSWORD: str = ""
    DATA_PATH: str

    model_config = SettingsConfigDict(env_file=".env")

settings = Settings()
logger.info("Application settings loaded successfully.")
logger.info(f"Ollama Model: {settings.OLLAMA_MODEL}")
logger.info(f"Token Expiry (minutes): {settings.ACCESS_TOKENS_EXPIRE_MINUTES}")

DATABASE_URL = settings.DATABASE_URL
logger.info("Initializing database engine...")

engine = create_engine(DATABASE_URL,connect_args={"check_same_thread": False})
logger.info("Database engine initialized successfully.")

SessionLocal = sessionmaker(autoflush=False,autocommit = False,bind = engine)
logger.info("SessionLocal configured successfully.")
logger.info("-" * 60)