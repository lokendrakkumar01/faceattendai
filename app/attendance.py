from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Header, HTTPException
from jose import JWTError, jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pymongo.errors import DuplicateKeyError, PyMongoError
from sqlalchemy.util import deprecated
from app.config import settings
from app.database import get_database
from app import face

router = APIRouter(prefix='/api', tags=['attendance'])
_hasher = PasswordHasher()
ALGORITHM = 'HS256'


def token(account):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': str(account['_id']), 'role': 'admin', 'iat': now,
                       'exp': now + timedelta(hours=8)}, settings.secret_key, algorithm=ALGORITHM)


def admin_account(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(401, 'Admin sign-in required')
    try:
        data = jwt.decode(authorization[7:], settings.secret_key, algorithms=[ALGORITHM])
        if data.get('role') != 'admin':
            raise HTTPException(403, 'Admin access required')
        account = get_database().admins.find_one({'_id': data['sub'], 'active': True})
        if not account:
            raise HTTPException(401, 'Admin account is unavailable')
        return account
    except JWTError as exc:
        raise HTTPException(401, 'Session expired; sign in again') from exc


@router.post('/auth/login')
def admin_login(payload: dict):
    email = str(payload.get('email', '')).strip().lower()
    password = str(payload.get('password', ''))
    account = get_database().admins.find_one({'email': email, 'active': True})
    if not account:
        raise HTTPException(401, 'Invalid email or password')
    try:
        _hasher.verify(account['password_hash'], password)
    except (VerifyMismatchError, Exception):
        raise HTTPException(401, 'Invalid email or password')
    return {'access_token': token(account), 'token_type': 'bearer', 'name': account['name']}


@router.get('/admin/dashboard')
def dashboard(account=Depends(admin_account)):
    db = get_database()
    today = datetime.now(ZoneInfo(settings.timezone)).date().isoformat()
    total = db.users.count_documents({'active': True})
    present = db.attendance.count_documents({'work_date': today})
    late = db.attendance.count_documents({'work_date': today, 'status': 'late'})
    users = list(db.users.find({'active': True}, {'_id': 0, 'employee_id': 1, 'full_name': 1,
        'department': 1, 'email': 1, 'face_template': 1}).sort('full_name', 1).limit(500))
    for user in users:
        user['face_enrolled'] = bool(user.pop('face_template', None))
    records = list(db.attendance.find({'work_date': today}, {'_id': 0}).sort('check_in', -1).limit(500))
    return {'total_users': total, 'present_today': present, 'late_today': late,
            'absent_so_far': max(0, total-present), 'attendance_percentage': round(present*100/total, 1) if total else 0,
            'users': users, 'records': records}


@router.post('/users', status_code=201)
def create_user(payload: dict, account=Depends(admin_account)):
    required = ['employee_id', 'full_name', 'email']
    values = {k: str(payload.get(k, '')).strip() for k in required}
    if any(not x for x in values.values()):
        raise HTTPException(422, 'Full name, employee ID, and email are required')
    if payload.get('consent') is not True:
        raise HTTPException(400, 'Explicit biometric consent is required before face enrollment')
    user = {**values, 'department': str(payload.get('department', '')).strip(),
            'designation': str(payload.get('designation', '')).strip(), 'active': True,
            'consent_at': datetime.now(timezone.utc).isoformat(), 'face_template': None,
            'created_at': datetime.now(timezone.utc).isoformat()}
    try:
        get_database().users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(409, 'That employee ID or email is already registered') from exc
    return {'employee_id': user['employee_id'], 'full_name': user['full_name'], 'enrollment': 'pending'}


@router.post('/face/enroll')
def enroll(payload: dict, account=Depends(admin_account)):
    employee_id = str(payload.get('employee_id', '')).strip()
    samples = payload.get('samples', [])
    if payload.get('consent') is not True:
        raise HTTPException(400, 'Explicit biometric consent is required')
    if not 3 <= len(samples) <= 8:
        raise HTTPException(422, 'Capture 3 to 8 live camera samples to enroll')
    db = get_database()
    user = db.users.find_one({'employee_id': employee_id, 'active': True, 'consent_at': {'$exists': True}})
    if not user:
        raise HTTPException(404, 'User not found or consent was not recorded')
    try:
        import numpy as np
        vectors = [face.embedding(x) for x in samples]
        if min(face.cosine(vectors[0], x) for x in vectors[1:]) < settings.face_match_threshold:
            raise HTTPException(422, 'Samples do not match consistently. Retake them with the same person.')
        mean = np.mean(vectors, axis=0); mean /= np.linalg.norm(mean)
        encrypted = face.encrypt(mean)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    db.users.update_one({'_id': user['_id']}, {'$set': {'face_template': encrypted,
        'face_model': 'InsightFace buffalo_l', 'face_samples': len(vectors),
        'enrolled_at': datetime.now(timezone.utc).isoformat()}})
    return {'status': 'enrolled', 'samples': len(vectors)}


@router.post('/attendance/check-in')
def check_in(payload: dict):
    employee_id = str(payload.get('employee_id', '')).strip()
    capture = payload.get('capture', '')
    user = get_database().users.find_one({'employee_id': employee_id, 'active': True, 'consent_at': {'$exists': True}})
    if not user:
        raise HTTPException(404, 'Unknown employee ID')
    if not user.get('face_template'):
        raise HTTPException(409, 'Face is not enrolled. Contact your administrator.')
    try:
        vector = face.embedding(capture)
        score = face.cosine(vector, face.decrypt(user['face_template']))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    if score < settings.face_match_threshold:
        raise HTTPException(401, 'Face did not match the registered template')
    local = datetime.now(ZoneInfo(settings.timezone))
    work_date = local.date().isoformat()
    start = datetime.strptime(settings.office_start, '%H:%M').time()
    cutoff = (datetime.combine(local.date(), start) + timedelta(minutes=settings.grace_minutes)).time()
    late = local.time().replace(tzinfo=None) > cutoff
    row = {'employee_id': user['employee_id'], 'full_name': user['full_name'],
           'department': user.get('department', ''), 'work_date': work_date,
           'check_in': local.isoformat(), 'status': 'late' if late else 'present',
           'confidence': round(score, 4), 'source': 'live_face'}
    try:
        get_database().attendance.insert_one(row)
    except DuplicateKeyError as exc:
        raise HTTPException(409, 'Attendance was already marked today') from exc
    row.pop('_id', None)
    return {'verified': True, 'user': {'full_name': user['full_name'], 'employee_id': user['employee_id']}, **row}


@router.get('/user/me')
def my_attendance(employee_id: str):
    rows = list(get_database().attendance.find({'employee_id': employee_id}, {'_id': 0}).sort('work_date', -1).limit(60))
    return rows
