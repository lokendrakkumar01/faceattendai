from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError
from app.config import settings
from app.database import close_database, get_database
from app.media import router as media_router

FRONTEND = Path(__file__).resolve().parent.parent / 'frontend'


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment == 'production' and not settings.secret_key:
        raise RuntimeError('Set SECRET_KEY in Render environment')
    yield
    close_database()


app = FastAPI(title=settings.app_name, version='1.0.0', lifespan=lifespan)
app.include_router(media_router)
app.mount('/static', StaticFiles(directory=FRONTEND), name='static')


@app.get('/health')
def health():
    try:
        get_database().command('ping')
        db_ok = True
    except (RuntimeError, PyMongoError):
        db_ok = False
    return JSONResponse({'status': 'ok' if db_ok else 'degraded', 'database': db_ok}, status_code=200 if db_ok else 503)


@app.get('/')
def home():
    return FileResponse(FRONTEND / 'index.html')
