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
    admin_email: str = ''
    admin_password: str = ''
    biometric_encryption_key: str = ''
    timezone: str = 'Asia/Kolkata'
    office_start: str = '09:15'
    grace_minutes: int = 15
    face_match_threshold: float = 0.50


settings = Settings()
