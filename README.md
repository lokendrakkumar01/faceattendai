# FaceAttend AI

Face attendance admin and registration application. FastAPI serves the Python backend and static HTML/CSS/JavaScript frontend from the same Render web service. MongoDB Atlas stores application records. ImageKit stores uploaded image and video assets.

## Deploy on Render

1. Create a MongoDB Atlas database and database user. Add Render's outbound access to Atlas Network Access (for a quick setup use `0.0.0.0/0`; for production restrict this to Render's current outbound IPs or use a private networking option where available).
2. In Render choose **New → Blueprint**, connect this repository, and deploy `render.yaml`. Alternatively create a Python Web Service with build command `pip install -r requirements.txt` and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
3. In the Render service Environment page set `MONGODB_URL` to the Atlas connection string, `MONGODB_DATABASE=faceattend`, `IMAGEKIT_PUBLIC_KEY`, `IMAGEKIT_PRIVATE_KEY`, `IMAGEKIT_URL_ENDPOINT`, and a long random `SECRET_KEY`. Set `FRONTEND_ORIGIN` to the service's Render URL. Never commit `.env` or paste private values in source code.
4. Deploy. Open `/` for the app and `/docs` for FastAPI API documentation. The Render health check is `/health`.

Render's blueprint prompts for secret values marked `sync: false`. The frontend is served by FastAPI at the same origin, so no separate static-site service or CORS setup is needed. For a separately deployed frontend, configure `FRONTEND_ORIGIN` and `API_BASE_URL` to point to the Render backend.

## Run locally (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `.env` with MongoDB Atlas and ImageKit credentials, then run:

```powershell
uvicorn app.main:app --reload
```

Visit `http://127.0.0.1:8000`. Image upload API: `POST /api/media/upload` with multipart form fields `file` and `kind` (`image` or `video`). Uploads are validated, sent to ImageKit from the server, and only the asset URL and metadata are saved in MongoDB. Private keys are never sent to the browser.

## Configuration keys

See `.env.example`. Required Render secrets are `MONGODB_URL`, `IMAGEKIT_PUBLIC_KEY`, `IMAGEKIT_PRIVATE_KEY`, `IMAGEKIT_URL_ENDPOINT`, and `SECRET_KEY`. Keep all credentials in Render's Environment dashboard or local `.env`, not source files.

## Admin and live user portals

The Admin portal is `/admin` (also `/`) and the User attendance portal is `/user/attendance`. For production, set `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `BIOMETRIC_ENCRYPTION_KEY` in Render. On first startup the app creates the admin account if that email is not already present. Use a unique long admin password. Generate a Fernet key locally with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and add it as a Render secret. The browser camera captures enrollment samples and check-in frames; raw frames are processed in memory and not stored in MongoDB/ImageKit. MongoDB stores only encrypted face templates and attendance metadata. InsightFace downloads its `buffalo_l` model on first face use; allow deployment outbound access and adequate startup/request time. The admin portal enrolls each user from at least three webcam samples. The user portal asks for an employee ID, captures one live frame, verifies against the saved template, then records one check-in per local workday. Set `OFFICE_START`, `GRACE_MINUTES`, `TIMEZONE`, and `FACE_MATCH_THRESHOLD` for the organization.

Face matching is not a certified liveness/presentation-attack defense; the interface does not claim otherwise. Provide supervised manual fallback before using in a real attendance setting.
