import base64
import cv2
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from app.config import settings

_model = None


def _get_model():
    global _model
    if _model is None:
        try:
            from insightface.app import FaceAnalysis
            _model = FaceAnalysis(name='buffalo_l', providers=['CPUExecutionProvider'])
            _model.prepare(ctx_id=-1, det_size=(640, 640))
        except Exception as exc:
            raise RuntimeError(f'Face recognition model is unavailable: {exc}') from exc
    return _model


def capture_bytes(value: str) -> bytes:
    if ',' in value:
        value = value.split(',', 1)[1]
    try:
        return base64.b64decode(value, validate=True)
    except Exception as exc:
        raise ValueError('Invalid camera capture') from exc


def embedding(value: str) -> np.ndarray:
    frame = cv2.imdecode(np.frombuffer(capture_bytes(value), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError('Could not read camera capture')
    faces = _get_model().get(frame)
    if not faces:
        raise ValueError('No face detected. Center your face and try again.')
    if len(faces) != 1:
        raise ValueError('Only one person may be in the camera frame.')
    face = faces[0]
    x1, y1, x2, y2 = map(int, face.bbox)
    crop = frame[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
    if crop.size == 0 or crop.shape[0] * crop.shape[1] < 10000:
        raise ValueError('Face is too small. Move closer to the camera.')
    if cv2.Laplacian(crop, cv2.CV_64F).var() < 30:
        raise ValueError('Image is blurry. Hold still and try again.')
    return np.asarray(face.normed_embedding, dtype=np.float32)


def encrypt(vector: np.ndarray) -> bytes:
    if not settings.biometric_encryption_key:
        raise RuntimeError('Admin has not configured biometric encryption on the server.')
    return Fernet(settings.biometric_encryption_key.encode()).encrypt(vector.astype(np.float32).tobytes())


def decrypt(value: bytes) -> np.ndarray:
    if not settings.biometric_encryption_key:
        raise RuntimeError('Biometric encryption is not configured.')
    try:
        raw = Fernet(settings.biometric_encryption_key.encode()).decrypt(value)
    except InvalidToken as exc:
        raise RuntimeError('Saved face template cannot be decrypted. Check BIOMETRIC_ENCRYPTION_KEY.') from exc
    return np.frombuffer(raw, dtype=np.float32)


def cosine(left: np.ndarray, right: np.ndarray) -> float:
    return float(np.dot(left, right) / (np.linalg.norm(left) * np.linalg.norm(right)))
