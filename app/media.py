import base64
import hmac
from datetime import datetime, timezone
from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from pymongo.errors import PyMongoError
import requests
from app.config import settings
from app.database import get_database

router = APIRouter(prefix='/api/media', tags=['media'])
IMAGE_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}
VIDEO_TYPES = {'video/mp4', 'video/webm', 'video/quicktime'}


def require_upload_token(value: str | None):
    if not settings.media_upload_token:
        raise HTTPException(503, 'Media uploads are not configured')
    if not value or not hmac.compare_digest(value, settings.media_upload_token):
        raise HTTPException(401, 'Invalid upload token')


@router.get('')
def list_media():
    try:
        db = get_database()
        rows = db.media.find({}, {'_id': 0}).sort('created_at', -1).limit(100)
        return list(rows)
    except (RuntimeError, PyMongoError):
        raise HTTPException(503, 'Media database unavailable')


@router.post('/upload', status_code=201)
def upload_media(file: UploadFile = File(...), kind: str = 'image', x_upload_token: str | None = Header(default=None)):
    require_upload_token(x_upload_token)
    if kind not in {'image', 'video'}:
        raise HTTPException(422, 'kind must be image or video')
    allowed = IMAGE_TYPES if kind == 'image' else VIDEO_TYPES
    if file.content_type not in allowed:
        raise HTTPException(415, f'Unsupported {kind} content type')
    if not all((settings.imagekit_private_key, settings.imagekit_url_endpoint, settings.imagekit_public_key)):
        raise HTTPException(503, 'ImageKit is not configured')
    content = file.file.read(settings.max_media_mb * 1024 * 1024 + 1)
    if not content:
        raise HTTPException(400, 'File is empty')
    if len(content) > settings.max_media_mb * 1024 * 1024:
        raise HTTPException(413, f'File exceeds {settings.max_media_mb} MB limit')
    name = (file.filename or 'upload').replace('\\', '_').replace('/', '_')[:160]
    try:
        response = requests.post(
            'https://upload.imagekit.io/api/v1/files/upload',
            auth=(settings.imagekit_private_key, ''),
            data={'file': base64.b64encode(content).decode('ascii'), 'fileName': name,
                  'folder': '/faceattend/' + kind, 'useUniqueFileName': 'true'},
            timeout=60,
        )
        if response.status_code >= 400:
            raise HTTPException(502, 'ImageKit rejected the upload; verify the ImageKit settings')
        asset = response.json()
        record = {'file_id': asset.get('fileId'), 'name': asset.get('name', name),
                  'url': asset.get('url'), 'file_type': kind, 'mime_type': file.content_type,
                  'size': asset.get('size', len(content)), 'created_at': datetime.now(timezone.utc).isoformat()}
        get_database().media.insert_one(record)
        record.pop('_id', None)
        return record
    except requests.RequestException:
        raise HTTPException(502, 'Could not reach ImageKit upload service')
    except PyMongoError:
        raise HTTPException(503, 'Upload succeeded but MongoDB metadata could not be saved')


@router.get('/health')
def media_health():
    return {'imagekit_configured': bool(settings.imagekit_private_key and settings.imagekit_url_endpoint),
            'upload_token_configured': bool(settings.media_upload_token)}
