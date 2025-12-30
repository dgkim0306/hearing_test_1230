from datetime import datetime
import os
import json
from flask import Blueprint, render_template, request, redirect, url_for
from utils.file_utils import save_pta_result, read_recent_pta_results
from package.config import AudiometryConfig as config

pta_routes = Blueprint('pta_routes', __name__)

results = {}
all_test_results = {}

# per-frequency state
freq_state = {}

# safety limits
MAX_ATTEMPTS_PER_FREQ = 8  # 전체 시도 제한: 이 횟수 초과하면 스킵

def save_pta_log_file(payload: dict) -> str:
    documents_dir = os.path.join(os.path.expanduser("~"), "Documents")
    today = datetime.now().date().isoformat()
    base = os.path.join(documents_dir, "hearing_test_logs_data", today)
    os.makedirs(base, exist_ok=True)

    now = datetime.now()
    fname = f"{payload.get('kind','pta')}_{today}_{now.strftime('%H%M%S_%f')[:9]}.json"
    fpath = os.path.join(base, fname)
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("[PTA] saved:", fpath)
    return fpath

def calc_pta6(thresholds: dict) -> float | None:
    weights = {500: 1, 1000: 2, 2000: 2, 4000: 1}
    num = den = 0
    for f, w in weights.items():
        if f in thresholds:
            num += thresholds[f] * w
            den += w
    return round(num / den, 1) if den else None

@pta_routes.route(
    '/pta_test/<int:index>/<int:db>/<int:response_count>/<int:response_first>/<int:db_temp>/<int:fre_result>',
    methods=['GET', 'POST']
)
def pta_test(index, db, response_count, response_first, db_temp, fre_result):
    current_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    current_user = "dgkim0306"

    # bounds check for index
    if index < 0 or index >= len(config.frequencies):
        return "Invalid frequency index", 400
    freq = config.frequencies[index]

    # init state for freq
    if freq not in freq_state:
        freq_state[freq] = {
            "phase": "searching",
            "candidate_db": None,
            "trials": 0,
            "yes": 0,
            "zero_trials": 0,
            "zero_yes": 0,
            "attempts_total": 0  # how many times we've entered threshold_check or tried candidate
        }
    state = freq_state[freq]

    if request.method == 'POST':
        presented_db = db
        if freq not in all_test_results:
            all_test_results[freq] = []
        all_test_results[freq].append(presented_db)

        # normalized response(s)
        check_responses_raw = request.form.get('check_responses')
        response_single = request.form.get('response')  # legacy single response
        response = None
        if response_single is not None:
            response = response_single.strip().lower()
        print(f"[PTA] POST freq={freq} db={presented_db} phase={state['phase']} candidate={state['candidate_db']} "
              f"trials={state['trials']} yes={state['yes']} zero_trials={state['zero_trials']} zero_yes={state['zero_yes']} "
              f"attempts_total={state['attempts_total']} resp={response} check_responses={bool(check_responses_raw)}")

        # parse aggregated responses if present
        if check_responses_raw:
            try:
                cr = json.loads(check_responses_raw)
                responses = cr.get('responses', [])
                responses = [str(r).strip().lower()[0] if r else 'n' for r in responses]
            except Exception as e:
                print("[PTA] failed parse check_responses:", e)
                responses = []
        else:
            responses = []

        # A) aggregated threshold_check handling
        if state["phase"] == "threshold_check" and responses:
            state["attempts_total"] = state.get("attempts_total", 0) + 1
            consecutive_no = 0
            early_failed = False
            db = presented_db  # default unless changed below
            for r in responses:
                state["trials"] += 1
                if r == 'y':
                    state["yes"] += 1
                    consecutive_no = 0
                else:
                    consecutive_no += 1
                # early fail if first two are No
                if state["trials"] <= 2 and consecutive_no >= 2:
                    # early candidate failure
                    print(f"  [PTA] early-fail detected for freq={freq} candidate={state['candidate_db']}")
                    db_temp = max(0, state["candidate_db"] - config.db_step_after_first_response)
                    state["phase"] = "searching"
                    state["candidate_db"] = None
                    state["trials"] = 0
                    state["yes"] = 0
                    state['zero_trials'] = 0
                    state['zero_yes'] = 0
                    if db_temp < 0:
                        db_temp = 0
                    db = db_temp
                    early_failed = True
                    break
            if not early_failed:
                if state["trials"] >= 3:
                    if state["yes"] >= 2:
                        # success -> threshold confirmed
                        results[freq] = state["candidate_db"]
                        print(f"[PTA][THRESHOLD] freq={freq} threshold={state['candidate_db']}")
                        next_index = index + 1
                        freq_state.pop(freq, None)
                        # redirect to next frequency (or finish)
                        if next_index < len(config.frequencies):
                            return redirect(url_for(
                                'pta_routes.pta_test',
                                index=next_index,
                                db=config.initial_db,
                                response_count=0,
                                response_first=0,
                                db_temp=config.initial_db,
                                fre_result=0
                            ))
                        else:
                            save_pta_result(current_user, results)
                            recent_pta_results = read_recent_pta_results(current_user)
                            results_copy = results.copy()
                            raw_levels_copy = {k: v[:] for k, v in all_test_results.items()}
                            pta6_avg = calc_pta6(results_copy)
                            payload = {
                                "kind": "pta",
                                "user": current_user,
                                "timestamp": datetime.now().isoformat(),
                                "thresholds": results_copy,
                                "raw_levels": raw_levels_copy,
                                "frequencies": config.frequencies,
                                "pta6_avg": pta6_avg,
                            }
                            save_pta_log_file(payload)
                            results.clear()
                            all_test_results.clear()
                            freq_state.clear()
                            return render_template(
                                'test_result.html',
                                final_thresholds=results_copy,
                                recent_results=recent_pta_results,
                                frequencies=config.frequencies,
                                pta6_avg=pta6_avg
                            )
                    else:
                        db = max(0, state["candidate_db"] - config.db_step_after_first_response)
                        print(f"  [PTA] candidate failed -> back to searching, next db {db}")
                        state["phase"] = "searching"
                        state["candidate_db"] = None
                        state["trials"] = 0
                        state["yes"] = 0
                        state['zero_trials'] = 0
                        state['zero_yes'] = 0

            # enforce attempts_total limit
            if state.get("attempts_total", 0) > MAX_ATTEMPTS_PER_FREQ:
                print(f"[PTA] freq={freq} exceeded attempts limit -> skipping")
                results[freq] = None
                next_index = index + 1
                freq_state.pop(freq, None)
                if next_index < len(config.frequencies):
                    return redirect(url_for(
                        'pta_routes.pta_test',
                        index=next_index,
                        db=config.initial_db,
                        response_count=0,
                        response_first=0,
                        db_temp=config.initial_db,
                        fre_result=0
                    ))
                else:
                    save_pta_result(current_user, results)
                    recent_pta_results = read_recent_pta_results(current_user)
                    results_copy = results.copy()
                    raw_levels_copy = {k: v[:] for k, v in all_test_results.items()}
                    pta6_avg = calc_pta6(results_copy)
                    payload = {
                        "kind": "pta",
                        "user": current_user,
                        "timestamp": datetime.now().isoformat(),
                        "thresholds": results_copy,
                        "raw_levels": raw_levels_copy,
                        "frequencies": config.frequencies,
                        "pta6_avg": pta6_avg,
                    }
                    save_pta_log_file(payload)
                    results.clear()
                    all_test_results.clear()
                    freq_state.clear()
                    return render_template(
                        'test_result.html',
                        final_thresholds=results_copy,
                        recent_results=recent_pta_results,
                        frequencies=config.frequencies,
                        pta6_avg=pta6_avg
                    )

            # Redirect to reflect db change (or remain same) so client URL and payload stay consistent
            return redirect(url_for(
                'pta_routes.pta_test',
                index=index,
                db=db,
                response_count=response_count,
                response_first=response_first,
                db_temp=db,
                fre_result=fre_result
            ))

        # B) normal (non-aggregated) handling - searching & fallback threshold_check
        # default next db set to presented_db unless changed
        db = presented_db

        if state["phase"] == "searching":
            # 0dB special when in main phase
            if presented_db == 0 and response_first == 1:
                if response == 'y':
                    state['zero_trials'] += 1
                    state['zero_yes'] += 1
                    print(f"  [searching@0dB] YES -> zero_trials={state['zero_trials']} zero_yes={state['zero_yes']}")
                    if state['zero_trials'] >= 3:
                        if state['zero_yes'] >= 2:
                            results[freq] = 0
                            print(f"[PTA][THRESHOLD] freq={freq} threshold=0")
                            next_index = index + 1
                            freq_state.pop(freq, None)
                            if next_index < len(config.frequencies):
                                return redirect(url_for(
                                    'pta_routes.pta_test',
                                    index=next_index,
                                    db=config.initial_db,
                                    response_count=0,
                                    response_first=0,
                                    db_temp=config.initial_db,
                                    fre_result=0
                                ))
                            else:
                                save_pta_result(current_user, results)
                                recent_pta_results = read_recent_pta_results(current_user)
                                results_copy = results.copy()
                                raw_levels_copy = {k: v[:] for k, v in all_test_results.items()}
                                pta6_avg = calc_pta6(results_copy)
                                payload = {
                                    "kind": "pta",
                                    "user": current_user,
                                    "timestamp": datetime.now().isoformat(),
                                    "thresholds": results_copy,
                                    "raw_levels": raw_levels_copy,
                                    "frequencies": config.frequencies,
                                    "pta6_avg": pta6_avg,
                                }
                                save_pta_log_file(payload)
                                results.clear()
                                all_test_results.clear()
                                freq_state.clear()
                                return render_template(
                                    'test_result.html',
                                    final_thresholds=results_copy,
                                    recent_results=recent_pta_results,
                                    frequencies=config.frequencies,
                                    pta6_avg=pta6_avg
                                )
                        else:
                            # failure at 0dB -> remain at floor (reset counters)
                            state['zero_trials'] = 0
                            state['zero_yes'] = 0
                            db = 0
                    else:
                        db = 0
                elif response == 'n':
                    # Enter threshold_check candidate = 0 + step (change here: go to threshold_check immediately)
                    candidate_db = max(0, presented_db + config.db_step_no_response)
                    state["phase"] = "threshold_check"
                    state["candidate_db"] = candidate_db
                    state["trials"] = 0
                    state["yes"] = 0
                    state["attempts_total"] = state.get("attempts_total", 0) + 1
                    state['zero_trials'] = 0
                    state['zero_yes'] = 0
                    db = candidate_db
                    print(f"  [searching@0dB] NO -> entering threshold_check candidate_db={candidate_db}")
                else:
                    # treat missing as No -> same as above
                    candidate_db = max(0, presented_db + config.db_step_no_response)
                    state["phase"] = "threshold_check"
                    state["candidate_db"] = candidate_db
                    state["trials"] = 0
                    state["yes"] = 0
                    state["attempts_total"] = state.get("attempts_total", 0) + 1
                    state['zero_trials'] = 0
                    state['zero_yes'] = 0
                    db = candidate_db
            else:
                # normal searching
                state['zero_trials'] = 0
                state['zero_yes'] = 0
                if response == 'y':
                    if response_first == 0:
                        response_first = 1
                        response_count = 1
                        fre_result = presented_db
                        db = max(0, presented_db - config.db_step_after_first_response)
                    else:
                        response_count += 1
                        fre_result = presented_db
                        db = max(0, presented_db - config.db_step_after_first_response)
                    print(f"  [searching] Yes -> next db {db}")
                elif response == 'n':
                    if response_first == 0:
                        db = presented_db + config.initial_db_subsequent_response
                    else:
                        candidate_db = max(0, presented_db + config.db_step_no_response)
                        state["phase"] = "threshold_check"
                        state["candidate_db"] = candidate_db
                        state["trials"] = 0
                        state["yes"] = 0
                        state["attempts_total"] = state.get("attempts_total", 0) + 1
                        state['zero_trials'] = 0
                        state['zero_yes'] = 0
                        db = candidate_db
                        print(f"  [searching] (main) No -> entering threshold_check candidate_db={candidate_db}")
                else:
                    # invalid -> treat as No
                    if response_first == 0:
                        db = presented_db + config.initial_db_subsequent_response
                    else:
                        db = presented_db + config.db_step_no_response
                    if db < 0:
                        db = 0

        elif state["phase"] == "threshold_check":
            # fallback single-response handling in case aggregated path not used
            candidate = state["candidate_db"]
            if presented_db != candidate:
                db = candidate
            else:
                state["trials"] += 1
                if response == 'y':
                    state["yes"] += 1
                print(f"  [threshold_check fallback] candidate={candidate} trials={state['trials']} yes={state['yes']}")
                if state["trials"] >= 3:
                    if state["yes"] >= 2:
                        results[freq] = candidate
                        print(f"[PTA][THRESHOLD] freq={freq} threshold={candidate}")
                        next_index = index + 1
                        freq_state.pop(freq, None)
                        if next_index < len(config.frequencies):
                            return redirect(url_for(
                                'pta_routes.pta_test',
                                index=next_index,
                                db=config.initial_db,
                                response_count=0,
                                response_first=0,
                                db_temp=config.initial_db,
                                fre_result=0
                            ))
                        else:
                            save_pta_result(current_user, results)
                            recent_pta_results = read_recent_pta_results(current_user)
                            results_copy = results.copy()
                            raw_levels_copy = {k: v[:] for k, v in all_test_results.items()}
                            pta6_avg = calc_pta6(results_copy)
                            payload = {
                                "kind": "pta",
                                "user": current_user,
                                "timestamp": datetime.now().isoformat(),
                                "thresholds": results_copy,
                                "raw_levels": raw_levels_copy,
                                "frequencies": config.frequencies,
                                "pta6_avg": pta6_avg,
                            }
                            save_pta_log_file(payload)
                            results.clear()
                            all_test_results.clear()
                            freq_state.clear()
                            return render_template(
                                'test_result.html',
                                final_thresholds=results_copy,
                                recent_results=recent_pta_results,
                                frequencies=config.frequencies,
                                pta6_avg=pta6_avg
                            )
                    else:
                        db = max(0, candidate - config.db_step_after_first_response)
                        print(f"  [threshold_check fallback] candidate failed -> back to searching, next db {db}")
                        state["phase"] = "searching"
                        state["candidate_db"] = None
                        state["trials"] = 0
                        state["yes"] = 0

        # enforce attempts_total limit to avoid infinite cycles
        if state.get("attempts_total", 0) > MAX_ATTEMPTS_PER_FREQ:
            print(f"[PTA] freq={freq} exceeded attempts_total limit -> skipping and marking None")
            results[freq] = None
            next_index = index + 1
            freq_state.pop(freq, None)
            if next_index < len(config.frequencies):
                return redirect(url_for(
                    'pta_routes.pta_test',
                    index=next_index,
                    db=config.initial_db,
                    response_count=0,
                    response_first=0,
                    db_temp=config.initial_db,
                    fre_result=0
                ))
            else:
                save_pta_result(current_user, results)
                recent_pta_results = read_recent_pta_results(current_user)
                results_copy = results.copy()
                raw_levels_copy = {k: v[:] for k, v in all_test_results.items()}
                pta6_avg = calc_pta6(results_copy)
                payload = {
                    "kind": "pta",
                    "user": current_user,
                    "timestamp": datetime.now().isoformat(),
                    "thresholds": results_copy,
                    "raw_levels": raw_levels_copy,
                    "frequencies": config.frequencies,
                    "pta6_avg": pta6_avg,
                }
                save_pta_log_file(payload)
                results.clear()
                all_test_results.clear()
                freq_state.clear()
                return render_template(
                    'test_result.html',
                    final_thresholds=results_copy,
                    recent_results=recent_pta_results,
                    frequencies=config.frequencies,
                    pta6_avg=pta6_avg
                )

        # After POST processing, redirect to the same route with updated db so client URL / template match state
        return redirect(url_for(
            'pta_routes.pta_test',
            index=index,
            db=db,
            response_count=response_count,
            response_first=response_first,
            db_temp=db,
            fre_result=fre_result
        ))

    # GET: render page
    return render_template(
        'pta_test.html',
        index=index,
        db=db,
        response_count=response_count,
        response_first=response_first,
        db_temp=db_temp,
        fre_result=fre_result,
        freq=freq,
        current_date=current_date,
        current_user=current_user,
        # pass phase and candidate_db for client auto mode
        phase=freq_state[freq]['phase'],
        candidate_db=freq_state[freq]['candidate_db']
    )