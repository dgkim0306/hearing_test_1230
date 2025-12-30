from datetime import datetime
import os
import json
import re
import random
import numpy as np
import simpleaudio as sa
from flask import jsonify, Blueprint, render_template, request, redirect, url_for, send_file, abort
from scipy.signal import butter, lfilter
from package.config import AudiometryConfig as config
from utils.file_utils import save_sdt_result, read_recent_pta_results

srt_sdt_routes = Blueprint('srt_sdt_routes', __name__)

# SDT 검사에 대한 결과 저장
sdt_results = []
sdt_selected_files = []  # SDT 테스트에서 선택된 파일을 저장
srt_trial_logs = []      # SRT 개별 제시/응답 로그

# per-syllable-type SRT state (similar to PTA freq_state)
# 구조: {
#   syllable_type: {
#       "phase": "searching" | "threshold_check",
#       "candidate_db": int | None,
#       "trials": int,
#       "yes": int,
#       "zero_trials": int,
#       "zero_yes": int,
#       "attempts_total": int
#   }
# }
srt_state = {}

# ---- 외부 단어 풀 (TXT) 설정 ----
#WORD_POOL_TXT = r"D:\dgmif\청력테스트\hearingtest_updata_1219\package\package\korean_words.txt"
_word_pool_cache = None


def load_word_pool_from_txt(txt_path=config.WORD_POOL_TXT, max_syllable_len=2):
    global _word_pool_cache
    if _word_pool_cache is not None:
        return _word_pool_cache
    if not os.path.isfile(txt_path):
        _word_pool_cache = []
        return _word_pool_cache

    words = []
    with open(txt_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = re.split(r'[\t, ]+', line)
            if len(parts) < 2:
                continue
            word_raw = parts[1].strip()
            word = re.sub(r"\d+$", "", word_raw)
            if not re.fullmatch(r"[가-힣]{1,%d}" % max_syllable_len, word):
                continue
            words.append(word)
    _word_pool_cache = sorted(list(set(words)))
    return _word_pool_cache


def extract_text_from_filename(filename):
    base_name = os.path.basename(filename)
    text = base_name.split('_', 1)[-1].rsplit('.', 1)[0]
    return text


def get_all_syllable_files(syllable_type):
    if syllable_type == 1:
        dir_path = config.syllable_dir_1
        all_files = []
        for subdir in [os.path.join(dir_path, d) for d in os.listdir(dir_path) if os.path.isdir(os.path.join(dir_path, d))]:
            all_files.extend([os.path.join(subdir, f) for f in os.listdir(subdir) if os.path.isfile(os.path.join(subdir, f))])
    elif syllable_type == 2:
        dir_path = config.syllable_dir_2
        all_files = [os.path.join(dir_path, f) for f in os.listdir(dir_path) if os.path.isfile(os.path.join(dir_path, f))]
    else:
        all_files = []
    return all_files


def get_word_list_by_type(syllable_type):
    files = get_all_syllable_files(syllable_type)
    words = []
    for f in files:
        try:
            words.append(extract_text_from_filename(f))
        except Exception:
            continue
    return sorted(list({w for w in words if w}))


def decompose_char(ch):
    code = ord(ch)
    if 0xAC00 <= code <= 0xD7A3:
        s = code - 0xAC00
        jong = s % 28
        jung = ((s - jong) // 28) % 21
        cho = ((s - jong) // 28) // 21
        return (cho, jung, jong)
    return None


CHO_GROUPS = [
    {0, 1, 2},                    # ㄱ ㄲ ㅋ
    {3, 4, 5, 6, 7},              # ㄴ ㄷ ㄸ ㄹ ㅁ
    {8, 9, 10},                   # ㅂ ㅃ ㅍ
    {11, 12, 13, 14, 15, 16, 17}  # ㅅ ㅆ ㅇ ㅈ ㅉ ㅊ ㅋ ㅌ ㅍ ㅎ
]


def cho_group(cho):
    for i, g in enumerate(CHO_GROUPS):
        if cho in g:
            return i
    return cho


def hangul_phonetic_distance(a: str, b: str) -> float:
    if len(a) != len(b):
        return abs(len(a) - len(b)) * 3.0
    dist = 0.0
    for ca, cb in zip(a, b):
        da, db = decompose_char(ca), decompose_char(cb)
        if not da or not db:
            dist += 3.0
            continue
        cho_a, jung_a, jong_a = da
        cho_b, jung_b, jong_b = db

        dist += 0 if cho_a == cho_b else (0.5 if cho_group(cho_a) == cho_group(cho_b) else 1.0)
        dist += 0 if jung_a == jung_b else 1.5
        if jong_a == jong_b:
            pass
        elif (jong_a == 0) != (jong_b == 0):
            dist += 0.7
        else:
            dist += 0.5
    return dist


def pick_similar_words(correct: str, word_pool: list, k: int = 3, top_n: int = 20) -> list:
    pool = [w for w in word_pool if w and w != correct and len(w) == len(correct)]
    if not pool:
        pool = [w for w in word_pool if w and w != correct]
    if not pool:
        return []

    random.shuffle(pool)
    scored = sorted(((hangul_phonetic_distance(correct, w), w) for w in pool), key=lambda x: x[0])

    candidates = [w for _, w in scored[:top_n]] if len(scored) > top_n else [w for _, w in scored]
    random.shuffle(candidates)
    return candidates[:k]


def get_random_syllable(syllable_type):
    if syllable_type == 1:
        dir_path = config.syllable_dir_1
        subdirs = [os.path.join(dir_path, d) for d in os.listdir(dir_path) if os.path.isdir(os.path.join(dir_path, d))]
        if not subdirs:
            raise ValueError("No subdirs for syllable type 1")
        selected_dir = random.choice(subdirs)
        files = [os.path.join(selected_dir, f) for f in os.listdir(selected_dir) if os.path.isfile(os.path.join(selected_dir, f))]
    elif syllable_type == 2:
        dir_path = config.syllable_dir_2
        files = [os.path.join(dir_path, f) for f in os.listdir(dir_path) if os.path.isfile(os.path.join(dir_path, f))]
    else:
        files = []
    if not files:
        raise ValueError(f"No files found in the specified directory for syllable_type={syllable_type}")
    selected_file = random.choice(files)
    return selected_file.replace("\\", "/")


def save_kind_log_file(payload: dict, kind_default: str = "sdt") -> str:
    documents_dir = os.path.join(os.path.expanduser("~"), "Documents")
    today = datetime.now().date().isoformat()
    base = os.path.join(documents_dir, "hearing_test_logs_data", today)
    os.makedirs(base, exist_ok=True)

    now = datetime.now()
    fname = f"{payload.get('kind', kind_default)}_{today}_{now.strftime('%H%M%S_%f')[:9]}.json"
    fpath = os.path.join(base, fname)
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[{payload.get('kind', kind_default).upper()}] saved:", fpath)
    return fpath


class GenerateTone():
    @staticmethod
    def play_syllable(syllable_file, db):
        wave_obj = sa.WaveObject.from_wave_file(syllable_file)
        audio_data = np.frombuffer(wave_obj.audio_data, dtype=np.int16)

        def low_pass_filter(data, cutoff_freq, sample_rate):
            nyquist = 0.5 * sample_rate
            normal_cutoff = cutoff_freq / nyquist
            b, a = butter(1, normal_cutoff, btype='low', analog=False)
            y = lfilter(b, a, data)
            return y

        audio_data = audio_data.astype(np.float32)
        filtered_audio_data = low_pass_filter(audio_data, cutoff_freq=8000, sample_rate=wave_obj.sample_rate)

        max_val = np.max(np.abs(filtered_audio_data))
        normalized_audio_data = filtered_audio_data / max_val
        amplitude = 10 ** (db / 20)
        adjusted_audio_data = normalized_audio_data * amplitude * 32767
        adjusted_audio_data = np.clip(adjusted_audio_data, -32768, 32767)
        adjusted_audio_data = adjusted_audio_data.astype(np.int16)

        play_obj = sa.play_buffer(adjusted_audio_data, wave_obj.num_channels, wave_obj.bytes_per_sample, wave_obj.sample_rate)
        play_obj.wait_done()


@srt_sdt_routes.route('/play_syllable', methods=['POST'])
def play_syllable():
    syllable_file = request.json.get('syllable_file')
    db = request.json.get('db')
    try:
        GenerateTone.play_syllable(syllable_file, db)
        return jsonify({"success": True})
    except Exception as e:
        print(f"Error playing syllable: {e}")
        return jsonify({"success": False, "error": str(e)})


@srt_sdt_routes.route('/fetch_syllable')
def fetch_syllable():
    path = request.args.get('path')
    if not path:
        abort(400, "path is required")

    abs1 = os.path.abspath(config.syllable_dir_1)
    abs2 = os.path.abspath(config.syllable_dir_2)

    path_abs = os.path.abspath(path)
    if not (path_abs.startswith(abs1) or path_abs.startswith(abs2)):
        abort(403, "invalid path")

    if not os.path.isfile(path_abs):
        abort(404, "file not found")

    return send_file(path_abs, as_attachment=False)


# ----------------------------
# Helper: read latest pta json and return pta6_avg and file path (no recompute)
# ----------------------------
def get_latest_pta6_from_files():
    """
    Return tuple (pta6_avg: float | None, path: str | None) for most recent pta_*.json file,
    or (None, None) if not available.
    """
    try:
        docs = os.path.join(os.path.expanduser("~"), "Documents", "hearing_test_logs_data")
        if not os.path.isdir(docs):
            return None, None

        latest_path = None
        latest_mtime = 0.0
        for root, _, files in os.walk(docs):
            for fn in files:
                if fn.startswith("pta_") and fn.endswith(".json"):
                    fpath = os.path.join(root, fn)
                    try:
                        m = os.path.getmtime(fpath)
                        if m > latest_mtime:
                            latest_mtime = m
                            latest_path = fpath
                    except Exception:
                        continue

        if not latest_path:
            return None, None

        with open(latest_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict) and "pta6_avg" in data and data["pta6_avg"] is not None:
            try:
                return float(data["pta6_avg"]), latest_path
            except Exception:
                return None, latest_path

        return None, latest_path
    except Exception as e:
        print("get_latest_pta6_from_files error:", e)
        return None, None


# ----------------------------
# Debug endpoint to inspect read_recent_pta_results and latest pta file
# ----------------------------
@srt_sdt_routes.route('/debug/recent_pta')
def debug_recent_pta():
    user = "dgkim0306"
    try:
        recent = read_recent_pta_results(user)
    except Exception as e:
        recent = f"read_recent_pta_results raised: {e!r}"
    # scan Documents for latest pta file
    docs = os.path.join(os.path.expanduser("~"), "Documents", "hearing_test_logs_data")
    latest_path = None
    latest_mtime = 0
    if os.path.isdir(docs):
        for root, _, files in os.walk(docs):
            for fn in files:
                if fn.startswith("pta_") and fn.endswith(".json"):
                    fpath = os.path.join(root, fn)
                    try:
                        m = os.path.getmtime(fpath)
                        if m > latest_mtime:
                            latest_mtime = m
                            latest_path = fpath
                    except Exception:
                        pass
    latest_preview = None
    if latest_path:
        try:
            with open(latest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            latest_preview = {
                "path": latest_path,
                "pta6_avg": data.get("pta6_avg"),
                "thresholds_keys": list(data.get("thresholds", {}).keys()) if isinstance(data.get("thresholds"), dict) else None,
                "keys": list(data.keys())[:50] if isinstance(data, dict) else None
            }
        except Exception as e:
            latest_preview = {"path": latest_path, "error": str(e)}
    return {
        "read_recent_pta_results_type": str(type(recent)),
        "read_recent_pta_results_repr": repr(recent)[:4000],
        "latest_pta_file": latest_preview
    }


# ----------------------------
# Simplified SRT entry: read latest pta json and use pta6_avg + 20 as initial first-response level
# ----------------------------
@srt_sdt_routes.route('/srt_test')
def srt_test():
    """
    Compute initial SRT first-response level as (pta6_avg + 20) if latest PTA json exists,
    otherwise fallback to config.initial_db. Log the source and chosen initial value.
    Then redirect to the first syllable test route (syllable_type=1).
    """
    current_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    current_user = "dgkim0306"

    pta6, pta_path = get_latest_pta6_from_files()
    if pta6 is not None:
        initial_srt_first = int(round(pta6 + 20))
        print(f"[SRT] Using latest PTA file: {pta_path}")
        print(f"[SRT] pta6_avg={pta6} -> initial_srt_first={initial_srt_first}")
    else:
        initial_srt_first = config.initial_db
        print("[SRT] No PTA pta6_avg found; falling back to config.initial_db =", initial_srt_first)

    # Redirect to the first syllable route so the test starts with that db
    return redirect(url_for(
        'srt_sdt_routes.srt_test_syllable',
        syllable_type=1,
        db=initial_srt_first,
        response_count=0,
        response_first=0,
        db_temp=initial_srt_first,
        fre_result=0,
        reset=0
    ))


# ----------------------------
# SRT syllable handler (unchanged logic, kept here as previously implemented)
# ----------------------------
@srt_sdt_routes.route('/srt_test/syllable/<int:syllable_type>/<int:db>/<int:response_count>/<int:response_first>/<int:db_temp>/<int:fre_result>/<int:reset>', methods=['GET', 'POST'])
def srt_test_syllable(syllable_type, db, response_count, response_first, db_temp, fre_result, reset):
    """
    Implements modified Hughson-Westlake for SRT similar to PTA:
    - searching phase: Yes -> down 10, No -> up 5 (first-phase No -> +20)
    - when No in main phase -> candidate = presented_db + 5 and enter threshold_check
    - threshold_check: candidate is presented repeatedly until 3 trials accumulated (server- or client-enforced)
      -> if >=2/3 Yes => threshold confirmed
      -> else -> candidate -10 and return to searching
    """
    # ensure srt_state entry for this syllable_type
    if syllable_type not in srt_state:
        srt_state[syllable_type] = {
            "phase": "searching",
            "candidate_db": None,
            "trials": 0,
            "yes": 0,
            "zero_trials": 0,
            "zero_yes": 0,
            "attempts_total": 0
        }
    state = srt_state[syllable_type]

    syllable_file = get_random_syllable(syllable_type)

    if request.method == 'POST':
        presented_db = db
        response = request.form.get('response')  # 'y' or 'n'

        # log each trial
        srt_trial_logs.append({
            "timestamp": datetime.now().isoformat(),
            "syllable_type": syllable_type,
            "syllable_file": syllable_file,
            "db": presented_db,
            "response": response,
            "response_first": response_first,
            "response_count": response_count,
        })

        # If we're in threshold_check but client did not use aggregated path, handle fallback single-post
        if state["phase"] == "threshold_check":
            candidate = state["candidate_db"]
            # ensure attempts_total increments when entering candidate (some paths may have incremented already)
            # accumulate single response
            if presented_db != candidate:
                # client hasn't navigated to candidate yet; redirect to candidate
                return redirect(url_for(
                    'srt_sdt_routes.srt_test_syllable',
                    syllable_type=syllable_type,
                    db=candidate,
                    response_count=response_count,
                    response_first=response_first,
                    db_temp=candidate,
                    fre_result=fre_result,
                    reset=reset
                ))
            # accumulate
            state["trials"] += 1
            if response == 'y':
                state["yes"] += 1
            # early-fail: if first two are No (single-mode fallback cannot detect sequence precisely), we check trials==2 and yes==0
            if state["trials"] == 2 and state["yes"] == 0:
                # early fail -> go back to searching and step down candidate -10
                db_next = max(0, candidate - config.db_step_after_first_response)
                state["phase"] = "searching"
                state["candidate_db"] = None
                state["trials"] = 0
                state["yes"] = 0
                state["zero_trials"] = 0
                state["zero_yes"] = 0
                return redirect(url_for(
                    'srt_sdt_routes.srt_test_syllable',
                    syllable_type=syllable_type,
                    db=db_next,
                    response_count=0,
                    response_first=response_first,
                    db_temp=db_next,
                    fre_result=fre_result,
                    reset=reset
                ))
            # final decision after 3 trials
            if state["trials"] >= 3:
                if state["yes"] >= 2:
                    final_threshold = candidate
                    # save result
                    payload = {
                        "kind": "srt",
                        "user": "dgkim0306",
                        "timestamp": datetime.now().isoformat(),
                        "syllable_type": syllable_type,
                        "threshold": final_threshold,
                        "trials": list(srt_trial_logs),
                    }
                    try:
                        save_kind_log_file(payload, kind_default="srt")
                    except Exception as e:
                        print("save_kind_log_file (SRT) failed:", e)
                    srt_trial_logs.clear()
                    # clear state for this syllable_type
                    srt_state.pop(syllable_type, None)
                    # redirect to SDT test with final_threshold
                    return redirect(url_for(
                        'srt_sdt_routes.sdt_test',
                        final_threshold=final_threshold,
                        iteration=1,
                        syllable_type=syllable_type,
                        reset=reset
                    ))
                else:
                    # failure: step down candidate -10 and back to searching
                    db_next = max(0, candidate - config.db_step_after_first_response)
                    state["phase"] = "searching"
                    state["candidate_db"] = None
                    state["trials"] = 0
                    state["yes"] = 0
                    state["zero_trials"] = 0
                    state["zero_yes"] = 0
                    return redirect(url_for(
                        'srt_sdt_routes.srt_test_syllable',
                        syllable_type=syllable_type,
                        db=db_next,
                        response_count=0,
                        response_first=response_first,
                        db_temp=db_next,
                        fre_result=fre_result,
                        reset=reset
                    ))

        else:
            # searching phase logic
            if presented_db == 0 and response_first == 1:
                # 0 dB special: if user responds 'y' enough times, threshold=0; if 'n', candidate -> threshold_check
                if response == 'y':
                    state['zero_trials'] += 1
                    state['zero_yes'] += 1
                    if state['zero_trials'] >= 3:
                        if state['zero_yes'] >= 2:
                            final_threshold = 0
                            payload = {
                                "kind": "srt",
                                "user": "dgkim0306",
                                "timestamp": datetime.now().isoformat(),
                                "syllable_type": syllable_type,
                                "threshold": final_threshold,
                                "trials": list(srt_trial_logs),
                            }
                            try:
                                save_kind_log_file(payload, kind_default="srt")
                            except Exception as e:
                                print("save_kind_log_file (SRT) failed:", e)
                            srt_trial_logs.clear()
                            srt_state.pop(syllable_type, None)
                            return redirect(url_for(
                                'srt_sdt_routes.sdt_test',
                                final_threshold=final_threshold,
                                iteration=1,
                                syllable_type=syllable_type,
                                reset=reset
                            ))
                        else:
                            # remain at 0 (floor)
                            state['zero_trials'] = 0
                            state['zero_yes'] = 0
                            db_next = 0
                            return redirect(url_for(
                                'srt_sdt_routes.srt_test_syllable',
                                syllable_type=syllable_type,
                                db=db_next,
                                response_count=response_count,
                                response_first=response_first,
                                db_temp=db_next,
                                fre_result=fre_result,
                                reset=reset
                            ))
                    else:
                        db_next = 0
                        return redirect(url_for(
                            'srt_sdt_routes.srt_test_syllable',
                            syllable_type=syllable_type,
                            db=db_next,
                            response_count=response_count,
                            response_first=response_first,
                            db_temp=db_next,
                            fre_result=fre_result,
                            reset=reset
                        ))
                elif response == 'n':
                    # treat 0->No as enter candidate (=0+5) and go to threshold_check
                    candidate_db = max(0, presented_db + config.db_step_no_response)
                    state["phase"] = "threshold_check"
                    state["candidate_db"] = candidate_db
                    state["trials"] = 0
                    state["yes"] = 0
                    state["attempts_total"] = state.get("attempts_total", 0) + 1
                    state['zero_trials'] = 0
                    state['zero_yes'] = 0
                    return redirect(url_for(
                        'srt_sdt_routes.srt_test_syllable',
                        syllable_type=syllable_type,
                        db=candidate_db,
                        response_count=response_count,
                        response_first=response_first,
                        db_temp=candidate_db,
                        fre_result=fre_result,
                        reset=reset
                    ))
                else:
                    # missing response -> treat as No
                    candidate_db = max(0, presented_db + config.db_step_no_response)
                    state["phase"] = "threshold_check"
                    state["candidate_db"] = candidate_db
                    state["trials"] = 0
                    state["yes"] = 0
                    state["attempts_total"] = state.get("attempts_total", 0) + 1
                    state['zero_trials'] = 0
                    state['zero_yes'] = 0
                    return redirect(url_for(
                        'srt_sdt_routes.srt_test_syllable',
                        syllable_type=syllable_type,
                        db=candidate_db,
                        response_count=response_count,
                        response_first=response_first,
                        db_temp=candidate_db,
                        fre_result=fre_result,
                        reset=reset
                    ))
            else:
                # normal searching behavior
                state['zero_trials'] = 0
                state['zero_yes'] = 0
                if response == 'y':
                    if response_first == 0:
                        response_first = 1
                        response_count = 1
                        fre_result = presented_db
                        db_next = max(0, presented_db - config.db_step_after_first_response)
                    else:
                        response_count += 1
                        fre_result = presented_db
                        # For SRT we follow same "3 consecutive Yes finalization" as before only in threshold_check
                        # In searching, a Yes simply steps down by 10.
                        db_next = max(0, presented_db - config.db_step_after_first_response)
                    return redirect(url_for(
                        'srt_sdt_routes.srt_test_syllable',
                        syllable_type=syllable_type,
                        db=db_next,
                        response_count=response_count,
                        response_first=response_first,
                        db_temp=db_next,
                        fre_result=fre_result,
                        reset=reset
                    ))
                elif response == 'n':
                    if response_first == 0:
                        db_next = presented_db + config.initial_db_subsequent_response
                        return redirect(url_for(
                            'srt_sdt_routes.srt_test_syllable',
                            syllable_type=syllable_type,
                            db=db_next,
                            response_count=response_count,
                            response_first=response_first,
                            db_temp=db_next,
                            fre_result=fre_result,
                            reset=reset
                        ))
                    else:
                        # main phase No -> candidate and threshold_check
                        candidate_db = max(0, presented_db + config.db_step_no_response)
                        state["phase"] = "threshold_check"
                        state["candidate_db"] = candidate_db
                        state["trials"] = 0
                        state["yes"] = 0
                        state["attempts_total"] = state.get("attempts_total", 0) + 1
                        return redirect(url_for(
                            'srt_sdt_routes.srt_test_syllable',
                            syllable_type=syllable_type,
                            db=candidate_db,
                            response_count=0,
                            response_first=response_first,
                            db_temp=candidate_db,
                            fre_result=fre_result,
                            reset=reset
                        ))
                else:
                    # invalid -> treat as No
                    if response_first == 0:
                        db_next = presented_db + config.initial_db_subsequent_response
                    else:
                        db_next = presented_db + config.db_step_no_response
                    return redirect(url_for(
                        'srt_sdt_routes.srt_test_syllable',
                        syllable_type=syllable_type,
                        db=db_next,
                        response_count=response_count,
                        response_first=response_first,
                        db_temp=db_next,
                        fre_result=fre_result,
                        reset=reset
                    ))

    # GET rendering
    current_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    return render_template(
        'srt_test_syllable.html',
        syllable_type=syllable_type,
        db=db,
        response_count=response_count,
        response_first=response_first,
        db_temp=db_temp,
        fre_result=fre_result,
        syllable_file=syllable_file,
        current_user="dgkim0306",
        current_date=current_date,
        reset=reset
    )


@srt_sdt_routes.route('/sdt_test/<int:final_threshold>/<int:iteration>/<int:syllable_type>/<int:reset>', methods=['GET', 'POST'])
def sdt_test(final_threshold, iteration, syllable_type, reset):
    """
    SDT uses final_threshold from SRT as base. That is, sdt_db = final_threshold + 30.

    Changed selection logic:
    - On the first iteration we pre-sample up to 10 unique files from the available
      syllable files for this syllable_type and store them in sdt_selected_files.
    - Each iteration uses the next file from that list, so no file repeats within the
      SDT session.
    - If available files < 10, the test will run only for the number of available files;
      when iterations exceed the number of sampled files we redirect to results.
    - This function otherwise preserves the previous behavior (options, recording results).
    """
    print(f"Current iteration: {iteration}")
    sdt_db = final_threshold + 30

    # On new SDT session (reset != 1 or iteration==1 GET), prepare selected files
    if not reset == 1:
        sdt_results.clear()
    reset = 1

    # If first iteration, build the non-duplicating selection list
    if iteration == 1:
        sdt_selected_files.clear()
        all_files = get_all_syllable_files(syllable_type)
        all_files_abs = [os.path.abspath(p) for p in all_files]
        if not all_files_abs:
            print(f"[SDT] No syllable files found for type={syllable_type}")
            return render_template('sdt_test.html',
                                   sdt_db=sdt_db,
                                   selected_file=None,
                                   options=[],
                                   result="No syllable files available",
                                   final_threshold=final_threshold,
                                   iteration=iteration,
                                   syllable_type=syllable_type,
                                   reset=reset,
                                   correct_answer=None,
                                   word_list=[])
        # sample up to 10 unique files
        sample_count = min(10, len(all_files_abs))
        random.shuffle(all_files_abs)
        sampled = all_files_abs[:sample_count]
        sdt_selected_files.extend(sampled)
        print(f"[SDT] Pre-sampled {len(sdt_selected_files)} unique files for this session.")

    # If the requested iteration exceeds the number of pre-sampled files, finish early
    if iteration > len(sdt_selected_files):
        print(f"[SDT] iteration {iteration} exceeds sampled files ({len(sdt_selected_files)}). Redirecting to result.")
        return redirect(url_for('srt_sdt_routes.sdt_test_result', final_threshold=final_threshold, syllable_type=syllable_type))

    # select the file for this iteration (1-based index)
    selected_file = sdt_selected_files[iteration - 1]
    # normalize path to forward-slashes (client 안전) and print debug
    selected_file = selected_file.replace("\\", "/")
    print(f"[SDT DEBUG] selected_file (normalized) = {selected_file}")
    correct_text = extract_text_from_filename(selected_file)

    # 후보 풀: 외부 TXT → 없으면 기존 디렉터리-derived word list
    full_pool = load_word_pool_from_txt(config.WORD_POOL_TXT, max_syllable_len=2)
    if syllable_type in (1, 2):
        full_pool = [w for w in full_pool if len(w) == syllable_type]
    if not full_pool:
        # build from files' names if TXT pool missing
        full_pool = get_word_list_by_type(syllable_type)

    distractors = pick_similar_words(correct_text, full_pool, k=3, top_n=20)
    option_texts = [correct_text] + distractors
    random.shuffle(option_texts)

    print(f"Correct answer: {correct_text}, options={option_texts}")

    if request.method == 'POST':
        selected_option = request.form.get('selected_option', '').strip()
        spoken = request.form.get('recognized_text', '').strip()
        selected_option = spoken or selected_option
        correct = selected_option == correct_text

        sdt_results.append({
            'syllable_type': syllable_type,
            'correct_answer': correct_text,
            'user_answer': selected_option,
            'correct': correct,
            'final_threshold': final_threshold
        })

        iteration += 1
        # If next iteration is beyond sampled files, go to result; else continue
        if iteration <= len(sdt_selected_files):
            return redirect(url_for('srt_sdt_routes.sdt_test', final_threshold=final_threshold, iteration=iteration, syllable_type=syllable_type, reset=reset))
        else:
            return redirect(url_for('srt_sdt_routes.sdt_test_result', final_threshold=final_threshold, syllable_type=syllable_type))

    return render_template(
        'sdt_test.html',
        sdt_db=sdt_db,
        selected_file=selected_file,
        options=option_texts,
        result=None,
        final_threshold=final_threshold,
        iteration=iteration,
        syllable_type=syllable_type,
        reset=reset,
        correct_answer=correct_text,
        word_list=option_texts  # 보기용
    )


@srt_sdt_routes.route('/sdt_test_result/<int:final_threshold>/<int:syllable_type>', methods=['GET'])
def sdt_test_result(final_threshold, syllable_type):
    recent_results = sdt_results[-10:]

    ordered_results = []
    for idx, res in enumerate(recent_results, start=1):
        res_copy = res.copy()
        res_copy['order'] = idx
        ordered_results.append(res_copy)

    correct_count = sum(1 for res in ordered_results if res.get('correct', False))
    total_tests = len(ordered_results)
    accuracy = correct_count / total_tests * 100 if total_tests > 0 else 0

    # Save SDT results
    try:
        save_sdt_result("dgkim0306", sdt_results)
    except Exception as e:
        print("save_sdt_result failed:", e)

    payload = {
        "kind": "sdt",
        "user": "dgkim0306",
        "timestamp": datetime.now().isoformat(),
        "syllable_type": syllable_type,
        "final_threshold": final_threshold,
        "accuracy": accuracy,
        "tests": list(sdt_results),
    }

    try:
        save_kind_log_file(payload, kind_default="sdt")
    except Exception as e:
        print("save_kind_log_file (SDT) failed:", e)

    return render_template('sdt_test_result.html',
                           final_threshold=final_threshold,
                           syllable_type=syllable_type,
                           correct_count=correct_count,
                           total_tests=total_tests,
                           accuracy=accuracy,
                           ordered_results=ordered_results)