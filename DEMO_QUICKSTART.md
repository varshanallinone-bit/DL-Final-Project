# V2.1 quick demonstration

**Use the server, not index.html.** Extract ZIP, open CMD in NivasConnect, run `python -m pip install -r requirements.txt`, then `python run_local.py` (or start.bat). Existing V2.0 database can be reused: back up its data/nivas.db, copy it into the new folder before launch, and use existing credentials. New DB prompts for admin email/password. Local URL: http://127.0.0.1:8001.

Use Chrome, Edge and a separate browser profile to keep accounts separate. Admin creates guard and approves two registered residents. Follow README V2.1 classroom demonstration. Use today's date (India time). Gate photo and doorstep photo are different events; both may use consenting volunteer images. Use sample image for the doorbell. If external weights aren't installed, display the real CNN and OCR results and explicitly note missing detector weights. To test optional models follow README.

**GitHub and Render:** upload contents of NivasConnect, not its parent directory. Follow DEPLOY_RENDER.md. Paid Standard + persistent disk is the default Blueprint; review cost first. Free fallback disables heavy parcel model and loses durable cloud storage. Never commit database or real visitor images.

**Do not claim production readiness.** This is a functional academic prototype. The actual device camera, external model inference and cloud hosting still need on-machine checks.
