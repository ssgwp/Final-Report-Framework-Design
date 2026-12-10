# Hospital testing UI (React)

Browser front end for the hybrid scheduling simulation. Hospitals upload their
own CSV/Excel data; the Python API in `../web_api.py` runs the same engine as
the desktop UI and CLI scripts.

```
# API (from the project root)
python start_web.py

# UI, during development (this folder)
npm install
npm run dev
```

Production: `npm run build`, then `python start_web.py` serves `dist/` at
http://127.0.0.1:8000/. Or double-click `Run Web App.bat` in the project root.
