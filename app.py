from flask import Flask, request, jsonify
import os, json, datetime, time

from routes.main_routes import main_routes
from routes.pta_routes import pta_routes
from routes.srt_sdt_routes import srt_sdt_routes

app = Flask(__name__)

app.register_blueprint(main_routes)
app.register_blueprint(pta_routes)
app.register_blueprint(srt_sdt_routes)

@app.post("/save_log")
def save_log():
    data = request.get_json(force=True, silent=True) or {}
    today = datetime.date.today().isoformat()

    documents_dir = os.path.join(os.path.expanduser("~"), "Documents")
    base = os.path.join(documents_dir, "hearing_test_logs_data", today)
    os.makedirs(base, exist_ok=True)

    # 파일명: <kind>_YYYY-MM-DD_HHMMSS_mmm.json
    kind = str(data.get("kind", "log"))
    now = datetime.datetime.now()
    fname = f"{kind}_{today}_{now.strftime('%H%M%S_%f')[:9]}.json"  # 예: 자동보정_2025-12-22_153045_123.json

    fpath = os.path.join(base, fname)
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print("[save_log] saved:", fpath)
    return jsonify({"ok": True, "saved": fpath})

if __name__ == '__main__':
    app.run(debug=True)