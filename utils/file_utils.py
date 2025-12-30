import json
import os
from datetime import datetime

def read_recent_pta_results(username, limit=5):
    filepath = f'{username}_pta_results.txt'
    if not os.path.exists(filepath):
        return []

    with open(filepath, 'r') as file:
        data = json.load(file)
                            
    recent_results = data[-limit:]
    return recent_results

def read_recent_sdt_results(username, limit=5):
    filepath = f'{username}_sdt_results.txt'
    if not os.path.exists(filepath):
        return []

    with open(filepath, 'r') as file:
        data = json.load(file)

    recent_results = data[-limit:]
    return recent_results

def save_pta_result(username,results):
    filepath = f'{username}_pta_results.txt'
    test_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    result_entry = {'date': test_date, 'results': results}
    if os.path.exists(filepath):
        with open(filepath, 'r') as file:
            data = json.load(file)
    else:
        data = []
    data.append(result_entry)
    with open(filepath, 'w') as file:
        json.dump(data, file, ensure_ascii=False, indent=4)

def save_sdt_result(username,results):
    print("Debugging sdt_results:", results)  # 데이터 구조 확인을 위한 디버깅 출력
    filepath = f'{username}_sdt_results.txt'  # 확장자는 .txt지만 내용은 JSON 형식으로 저장

    # 테스트 결과만 필터링
    valid_results = [res for res in results if 'correct_answer' in res]

    # 1음절 및 2음절 별 결과 요약
    one_syllable_results = [res for res in valid_results if res['syllable_type'] == 1]
    two_syllable_results = [res for res in valid_results if res['syllable_type'] == 2]

    # 맞춘 단어 수 계산
    one_syllable_correct_count = sum(1 for res in one_syllable_results if res.get('correct', False))
    two_syllable_correct_count = sum(1 for res in two_syllable_results if res.get('correct', False))

    # 역치 데시벨 (threshold) 계산
    one_syllable_threshold = one_syllable_results[0]['final_threshold'] if one_syllable_results else "N/A"
    two_syllable_threshold = two_syllable_results[0]['final_threshold'] if two_syllable_results else "N/A"

    # 새로운 결과 구성
    result_entry = {
        'date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        '1_syllable_results': [
            {
                'correct_words': one_syllable_correct_count,
                'threshold': one_syllable_threshold
            }
        ],
        '2_syllable_results': [
            {
                'correct_words': two_syllable_correct_count,
                'threshold': two_syllable_threshold
            }
        ]
    }

    # 기존 파일 읽기
    if os.path.exists(filepath):
        with open(filepath, 'r') as file:
            existing_data = json.load(file)
    else:
        existing_data = []

    # 중복 확인 후 저장
    if result_entry not in existing_data:  # 동일한 결과가 없을 경우에만 추가
        existing_data.append(result_entry)
        with open(filepath, 'w') as file:
            json.dump(existing_data, file, ensure_ascii=False, indent=4)