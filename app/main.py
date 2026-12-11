from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError
from app.config import settings
from app.database import close_database, get_database
from app.media import router as media_router
from app.attendance import router as attendance_router

FRONTEND = Path(__file__).resolve().parent.parent / 'frontend'


def prepare_database():
    db = get_database()
    db.admins.create_index('email', unique=True)
    db.users.create_index('employee_id', unique=True)
    db.users.create_index('email', unique=True)
    db.attendance.create_index([('employee_id', 1), ('work_date', 1)], unique=True)
    if settings.admin_email and settings.admin_password:
        email = settings.admin_email.strip().lower()
        if not db.admins.find_one({'email': email}):
            db.admins.insert_one({'_id': str(uuid4()), 'name': 'FaceAttend Admin', 'email': email,
                'password_hash': PasswordHasher().hash(settings.admin_password), 'role': 'admin', 'active': True})


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment == 'production':
        if len(settings.secret_key) < 32:
            raise RuntimeError('Set a long random SECRET_KEY in the service environment')
        if not settings.admin_email or not settings.admin_password:
            raise RuntimeError('Set ADMIN_EMAIL and ADMIN_PASSWORD in the service environment')
        if not settings.biometric_encryption_key:
            raise RuntimeError('Set BIOMETRIC_ENCRYPTION_KEY in the service environment')
    try:
        prepare_database()
    except (RuntimeError, PyMongoError):
        if settings.environment == 'production':
            raise
    yield
    close_database()


app = FastAPI(title=settings.app_name, version='2.0.0', description='Live camera attendance with MongoDB-backed records', lifespan=lifespan)
app.include_router(attendance_router)
app.include_router(media_router)
app.mount('/static', StaticFiles(directory=FRONTEND), name='static')


@app.get('/health')
def health():
    try:
        get_database().command('ping')
        return {'status': 'ok', 'database': True}
    except (RuntimeError, PyMongoError):
        return JSONResponse({'status': 'degraded', 'database': False}, status_code=503)


@app.get('/')
def home():
    return FileResponse(FRONTEND / 'admin.html')


@app.get('/admin')
def admin_portal():
    return FileResponse(FRONTEND / 'admin.html')


@app.get('/user/attendance')
def user_portal():
    return FileResponse(FRONTEND / 'attendance.html')


@app.get('/media')
def media_portal():
    return FileResponse(FRONTEND / 'index.html')
