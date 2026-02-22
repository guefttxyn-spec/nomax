import os
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "nomax.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"
SECRET = os.getenv("JWT_SECRET", "NOmax_v3_KEY_CHANGE")
ALGORITHM = "HS256"
TOKEN_TTL = 60 * 24 * 30
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
STATIC_DIR = os.path.join(BASE_DIR, "static")
