from pymongo import MongoClient
from pymongo.server_api import ServerApi
from app.config import settings


_client = None
_database = None


def get_database():
    global _client, _database
    if _database is not None:
        return _database
    if not settings.mongodb_url:
        raise RuntimeError('Set MONGODB_URL in the service environment')
    _client = MongoClient(settings.mongodb_url, server_api=ServerApi('1'), serverSelectionTimeoutMS=8000)
    _client.admin.command('ping')
    _database = _client[settings.mongodb_database]
    return _database


def close_database():
    global _client, _database
    if _client is not None:
        _client.close()
    _client = None
    _database = None
