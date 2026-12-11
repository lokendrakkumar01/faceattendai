import base64
import hmac
import io
from datetime import datetime, timezone
from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pymongo.errors import PyMongoError
import requests
from app.config import settings
from app.database import get_database

router = APIRouter(prefix='/api/media', tags=['media'])
IMAGE_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}
VIDEO_TYPES = {'video/mp4', 'video/webm', 'video/quicktime'}
MAX_DELIVERY_PIXELS = 24_000_000  # ImageKit's documented source image limit is 25 MP.


def require_upload_token(value: str | None):
    if not settings.media_upload_token:
        raise HTTPException(503, 'Media uploads are not configured')
    if not value or not hmac.compare_digest(value, settings.media_upload_token):
        raise HTTPException(401, 'Invalid upload token')


def optimize_image(content: bytes, mime_type: str) -> tuple[bytes, int, int, bool]:
    try:
        image = Image.open(io.BytesIO(content))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(415, 'The selected file is not a valid supported image') from exc
    width, height = image.size
    if width * height <= MAX_DELIVERY_PIXELS:
        return content, width, height, False
    if image.format == 'GIF':
        raise HTTPException(413, 'This GIF exceeds ImageKit\'s 25 MP delivery limit. Resize or convert it to MP4 and upload as video.')
    ratio = (MAX_DELIVERY_PIXELS / (width * height)) ** 0.5
    new_size = (max(1, int(width * ratio)), max(1, int(height * ratio)))
    image = ImageOps.exif_transpose(image).convert('RGBA' if image.mode in ('RGBA', 'LA') else 'RGB')
    image = image.resize(new_size, Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, format='PNG' if mime_type == 'image/png' else 'WEBP' if mime_type == 'image/webp' else 'JPEG', optimize=True, quality=88)
    return output.getvalue(), image.width, image.height, True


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
    name = (file.filename or 'upload').replace('\\\\', '_').replace('/', '_')[:160]
    optimized = False
    dimensions = None
    if kind == 'image':
        content, width, height, optimized = optimize_image(content, file.content_type)
        dimensions = {'width': width, 'height': height}
        if optimized:
            stem = name.rsplit('.', 1)[0]
            ext = 'png' if file.content_type == 'image/png' else 'webp' if file.content_type == 'image/webp' else 'jpg'
            name = f'{stem}_optimized.{ext}'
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
                  'size': asset.get('size', len(content)), 'optimized': optimized,
                  'dimensions': dimensions, 'created_at': datetime.now(timezone.utc).isoformat()}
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
