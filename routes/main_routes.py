from flask import Blueprint, render_template, request, redirect, url_for, jsonify
from utils.file_utils import read_recent_pta_results, read_recent_sdt_results
import json
from package.config import AudiometryConfig as config

main_routes = Blueprint('main_routes', __name__)

@main_routes.route('/')
def home():
    return render_template('home.html')

@main_routes.route('/calibrate', methods=['GET', 'POST'])
def calibrate():
    # 이제 이 라우트는 calibration_result.html을 직접 렌더링합니다.
    # JS 파일이 모든 UI와 로직을 처리하므로, calibration.html은 필요 없습니다.
    return render_template('calibration_result.html')

# 이 라우트는 더 이상 사용되지 않으므로 주석 처리하거나 삭제합니다.
# @main_routes.route('/run_calibration', methods=['POST'])
# def run_calibration():
#     return render_template('calibration_result.html')

@main_routes.route('/auto_calibrate_volume', methods=['POST'])
def auto_calibrate_volume():
    data = request.get_json()
    user = data.get('user', 'unknown_user')
    timestamp = data.get('timestamp')
    
    # 이제 correction_results 객체 전체를 JSON 형태로 예쁘게 기록합니다.
    # 이렇게 하면 모든 주파수별 상세 데이터를 한 번에 볼 수 있습니다.
    log_entry = {
        "timestamp": timestamp,
        "user": user,
        "calibrated_overall": data.get('calibrated'),
        "target_db": data.get('target_db'),
        "results_per_frequency": data.get('correction_results'),
        "error": data.get('error')
    }
    
    with open(f"{user}_volume_calibration_log.jsonl", "a", encoding="utf-8") as f:
        # 한 줄에 하나의 JSON 객체를 기록하는 .jsonl 형식을 사용하면 분석이 편리합니다.
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        
    return jsonify({"result": "ok"})

@main_routes.route('/measure_noise')
def measure_noise():
    return render_template('measure_noise.html')

@main_routes.route('/noise_check_complete', methods=['POST'])
def noise_check_complete():
    return redirect(url_for('main_routes.index'))

@main_routes.route('/index')
def index():
    username = "dgkim0306"
    recent_pta_results = read_recent_pta_results(username)
    recent_sdt_results = read_recent_sdt_results(username)
    return render_template(
        'index.html',
        initial_db_first_response=config.initial_db,
        recent_pta_results=recent_pta_results,
        recent_sdt_results=recent_sdt_results
    )