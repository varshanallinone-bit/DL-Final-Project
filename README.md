# NivasConnect V2.1
**AI-powered residential arrival and doorstep assistance** — FastAPI + SQLite + HTML/CSS/JS; five connected modules and role-specific accounts. Preserves the green/amber/white design from V1.1. A new database starts empty; existing V2.0 databases can be reused. Back up your database before upgrading. New chat and alert tables are created automatically.

## Run locally (Windows, easiest)
1. Extract the project. Install Python 3.11 (recommended for the optional vision stack) and Tesseract Windows OCR from https://github.com/UB-Mannheim/tesseract/wiki .
2. Double-click `start.bat`, or run `python -m pip install -r requirements.txt` then `python run_local.py` from this folder. First run prompts for your administrator email and password (10+ characters); no default login. Open http://127.0.0.1:8001 . The launcher saves SQLite in `data/nivas.db`. On later starts the existing admin account persists. Never open index.html directly; offline authentication has been removed.
3. If OCR cannot locate Tesseract, set `TESSERACT_CMD` to its actual executable path in the same CMD before starting the app. E.g. `set "TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe"`.
4. Sign in as admin, open **User Management**, create the guard account. Sign out, create resident accounts using the registration form, sign back in as admin and approve them. Use different browser profiles for multiple roles. Residents can update their names/preferences, change password, and request administrator-assisted recovery.

### Manual server launch (fresh database)
Windows CMD:
```
set "NIVAS_ADMIN_EMAIL=your-own-admin@example.com"
set "NIVAS_ADMIN_PASSWORD=choose-your-own-long-secret"
set "NIVAS_DB_PATH=data/nivas.db"
python -m uvicorn server:app --host 127.0.0.1 --port 8001
```
Replace examples with your own credentials. Environment variables are needed only to bootstrap a new database. Never commit them. For Linux/macOS use `export` instead of `set`. If 8001 is in use change the port.

## Install real vision models
CNN weights (`models/restore.pt`, exported NumPy parameters `models/restore.json`) are included and are used by the actual backend. Tesseract is a pretrained LSTM OCR engine. Order fields are extracted with deterministic parsing and reviewed by the user.
```
python download_models.py
```
This downloads SHA-256-verified YuNet and SFace ONNX models. The UI supports face detection and **one-to-one reference comparison** with explicit consent, not face identification against a gallery or automatic access authorisation. Without weights, Haar fallback is clearly labelled non-DL; no fabricated score.

For actual parcel inference (optional dependencies and academic-only weights):
```
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-parcel.txt
python download_models.py --package-only
```
Then restart the app. Click Check image / objects in the security Doorbell Station. Ringing the station also executes backend inference automatically. The publisher's PackDet segmentation checkpoint runs using YOLO CPU inference and reports detections and model scores. No confirmation of order identity or actual delivery from image alone. External model downloads and inference could not be executed in the build environment; they must be tested by the team. If install fails, the rest of the application remains functional with manual package handover confirmation. Use no non-consenting subjects.

### Model provenance
- Original restoration model: `models/train.py`, trained 1×1 CNN, synthetic RGB patches and degradation channels. See `models/restore.json` for recorded metrics. Pixelwise colour restoration is **not** proven fog removal or face-recognition improvement in real conditions. The included checkpoint is the V1.1 model, not newly trained in this release.
- YuNet/SFace: https://github.com/opencv/opencv_zoo ; verify model-specific licenses there. Pretrained models are not trained by this team.
- PackDet: https://huggingface.co/industoai/Package-Detection ; CC BY-NC 4.0, academic use only; model based on YOLO/Ultralytics, subject to its licensing as well. Do not commercialize these weights; obtain commercial rights or substitute appropriately licensed models. `download_models.py` verifies publisher SHA-256 before use. Third-party `.pt` checkpoints are trusted executable model artifacts; never accept arbitrary uploads or replace with unverified weights.
- Tesseract: https://github.com/tesseract-ocr/tesseract . Sample order and visitor images are fictional demonstration assets, explicitly selected by the user; OCR and model output are actually computed.

## Main workflows
- Resident registration → pending → administrator approval → personal login. Security accounts provisioned by admin. Password hashes use salted PBKDF2; expiring opaque tokens stored as hashes; disabling or password reset revokes sessions. No self-assignment of admin role.
- Visitors, orders, services all create per-resident arrival records. Security chooses a destination resident; matching today's schedule is suggested using type/name context, and guard confirms it. Resident approval yields an entry token. Gate receipt, doorstep confirmation, collection and checkout are separate status transitions.
- AI Doorbell: upload/capture → actual CNN enhancement and optional detector → link active gate visit (suggest only if unambiguous and confirm) → send in-app notification → resident response. Guard selects recipient. App does not infer identity/importance from appearance.
- Maintenance request → schedule/assign → arrival record → service completion. Notices are shared across community. Calendar shows monthly counts, reschedule/cancel, and date filtering. Activity is searchable. Dashboard counts use database state; notifications poll every 2.5 seconds while app is open.
- Data isolation is per individual account, even if two residents have same flat. Staff can view operational records for residents; security sees order ID, platform, expected arrival and handling instructions, but not the private product/contact fields or original screenshot. No cross-community tenancy yet.

## Editable files
`app.js`, `style.css`, `template.html` are editable frontend. `python build.py` regenerates `index.html`. `server.py` is the API and workflow layer; `auth.py` manages SQLite accounts and sessions; `restoration.py` implements CPU CNN inference; `download_models.py` fetches optional weights. `run_local.py` launches first-time setup. `Dockerfile`, `render.yaml`, and `DEPLOY_RENDER.md` cover deployment. `test_v2.py`, `test_v21.py`, `test_browser_v21.py` and `TEST_RESULTS.txt` record actual tests. `screenshots/` contains screenshots captured in the test browser, with test accounts/records.

## Testing
Install `python -m pip install -r requirements-test.txt` then run `python test_v2.py` and `python test_v21.py` separately. Optional browser tests: install Chromium with `python -m playwright install chromium`, then `python test_browser_v21.py` (set CHROMIUM_PATH if needed). This creates a temporary isolated DB, not your application database. The included test uses actual Tesseract and CNN output, requires Tesseract installed. Do not run the test against production. See TEST_RESULTS for test coverage, including browser bridge limitations.

## Limitations
Academic prototype, not production security product. One community, SQLite single-process storage, capped activity and doorbell history, no email verification/reset service (admin-assisted reset exists), no native push or background monitoring, no live Amazon/Swiggy API, no physical hardware, no full audit or encryption at rest, no complete biometric evaluation, no verified face/parcel benchmark or cloud deployment. Do not store real personal information; the release is intended for fictional/consented test inputs. No migration of old V1.1 records: V2 uses separate tables and starts fresh. Paid Render persistent disk needed for durable SQLite across restart/redeploy. See DEPLOY_RENDER.md.

## V2.1 classroom demonstration (three separate browser profiles)
1. As admin create a security account, approve two newly registered residents.
2. Resident A: My Orders → upload a redacted screenshot or sample → Extract details → confirm fields/date → Confirm & add to schedule.
3. Security: Gate Operations → order ID and instruction visible → Register arrival + photo → choose/capture a gate photo → Send approval request. Resident receives notification in Visitors.
4. Resident: approve, deny, wait or keep at security. Both accounts see status. A valid approved pass is displayed to resident and guard; guard physically verifies the visitor and enters the pass (expires after four hours). The pass is single-use; it does not prove identity.
5. Security: Message resident opens a private thread linked to the arrival. Resident: Messages → reply. Text is stored in SQLite, unread counts update while app is open. Administrator cannot read private chat.
6. Gate receipt path: security clicks Receive parcel; resident clicks Received & close. Doorstep path: security checks in, opens Doorstep station, captures a **separate** photo or selects fictional sample, rings; backend automatically runs CNN and available detectors; resident receives original/enhanced images and responds. Guard can record doorstep handover and checkout; resident confirms receipt even after courier leaves. Closed records remain in history, not the active arrival queue.
7. Maintenance: request → admin assigns time and technician → guard registers arrival → approval → check-in → separate doorstep event → resident completes service → guard checks out. Community notices notify residents.
8. Use two residents to verify that unrelated orders, messages and notifications never appear on the other resident dashboard. Click the bell icon to see personal alerts; mark read.

### V2.1 implementation notes
- Guard station is an authenticated software simulator, not actual installed doorbell hardware. Residents cannot ring their own doorbell, including through API.
- Optional one-to-one reference comparison is consent-based; reference image used for comparison is not persisted. Similarity is not a calibrated identity decision. No automatic recognition of unknown people or face-based access.
- Notifications and chat use polling every 2.5 seconds while open; not native background push. Message history displays latest 200 records per thread; database retains them.
- Approval/receipt/checkout are separate state transitions. Gate staff see issued passes after approval for handover to visitors.
- SQLite V2.0 schema is preserved. Existing records remain; old records may lack new metadata until updated. Keep old database backed up and do not commit it to GitHub.
- No externally downloaded vision weights are bundled or verified by inference in this release; Docker and model download configurations remain. Actual CNN restoration and OCR tested. See TEST_RESULTS.txt.
