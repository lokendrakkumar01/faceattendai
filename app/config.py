from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    app_name: str = 'FaceAttend AI'
    environment: str = 'development'
    secret_key: str = ''
    frontend_origin: str = 'http://127.0.0.1:8000'
    mongodb_url: str = ''
    mongodb_database: str = 'faceattend'
    imagekit_id: str = ''
    imagekit_public_key: str = ''
    imagekit_private_key: str = ''
    imagekit_url_endpoint: str = ''
    media_upload_token: str = ''
    max_media_mb: int = 25


settings = Settings()
