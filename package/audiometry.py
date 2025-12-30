import os
import numpy as np
import simpleaudio as sa
from pydub import AudioSegment
from pydub.playback import play
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
from comtypes import CLSCTX_ALL
from ctypes import cast, POINTER

# 시스템 볼륨 설정 클래스
class SetSystemVolume():
    # 데시벨을 시스템 볼륨으로 변환하는 함수 (선형 맵핑 기반)
    # 시스템 볼륨(윈도우 기준): 0.0 ~ 1.0
    def db_to_system_volume(target_db):
        # 데시벨에 따른 시스템 볼륨 매핑 (직관적인 값)
        if target_db == 0:
            return 0.0  # 0 dB는 볼륨 0%로 설정
        elif target_db <= 25:
            return (0.1 * target_db) / 25 # 25 dB 이하의 소리는 볼륨 10%로 설정
        elif 25 < target_db <= 50:
            return 0.2 + (target_db - 25) * (0.3 - 0.2) / (50 - 25)  # 25-50 dB 구간은 20-30%
        elif 50 < target_db <= 80:
            return 0.3 + (target_db - 50) * (0.8 - 0.3) / (80 - 50)  # 50-80 dB 구간은 30-80%
        elif 80 < target_db <= 115:
            return 0.8 + (target_db - 80) * (1.0 - 0.8) / (115 - 80)  # 80-115 dB 구간은 80-100%
        else:
            return 1.0  # 115 dB 이상은 최대 볼륨

    # 시스템 볼륨과 목표 dB 값을 기반으로 볼륨을 설정하는 함수
    def set_system_volume_by_db(target_db):
        # pycaw를 이용해 시스템 볼륨 컨트롤러 가져오기
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        
        # 데시벨에 따라 시스템 볼륨 비율 결정
        normalized_volume = SetSystemVolume.db_to_system_volume(target_db)
        
        # 볼륨 값 설정 (0.0 ~ 1.0 사이)
        volume.SetMasterVolumeLevelScalar(normalized_volume, None)
        print(f"시스템 볼륨이 {target_db} dB에 맞게 {normalized_volume * 100:.2f}%로 설정되었습니다.")

        '''
        실제 상황에 맞춘 데시벨과 시스템 볼륨 매핑
        25 dB: 작은 소리 (새소리, 시냇물) → 시스템 볼륨의 약 10%
        40-50 dB: 조용한 환경 (냉장고 소리, 조용한 방) → 시스템 볼륨의 약 20-30%
        60 dB: 일상 소음 수준 (사무실, 일상 대화) → 시스템 볼륨의 약 40-50%
        80 dB: 시끄러운 환경 (지하철, 버스) → 시스템 볼륨의 약 70-80%
        100-115 dB: 매우 시끄러운 환경 (나이트클럽, 노래방) → 시스템 볼륨의 약 90-100%
        120-140 dB: 위험 수준 소음 (모터사이클, 폭죽) → 시스템 볼륨 최대(100%)
        출처: https://www.audiosoc.or.kr/info/?category=08
        '''

# 주파수와 데시벨을 입력받아 소리를 생성하는 클래스(사인파 함수 생성)
class GenerateTone():
    def generate_tone(frequency, dB, duration_ms, sample_rate):
        # Convert dB to amplitude
        amplitude = 10**(dB / 20) * 0.5
        t = np.linspace(0, duration_ms / 1000, int(sample_rate * duration_ms / 1000), endpoint=False)
        wave_raw = amplitude * np.sin(2 * np.pi * frequency * t)
        wave = np.int16(wave_raw * 32767)
        play_obj = sa.play_buffer(wave, 1, 2, sample_rate)
        play_obj.wait_done()

# PTA(Pure Tone Audiometry) 클래스
class PureToneAudiometry(GenerateTone):
    def hearing_test(frequencies, initial_db, db_step_response, db_step_no_response, db_step_after_first_response, duration_ms, sample_rate):
        results = {}
        
        for freq in frequencies:
            print(f"검사 주파수: {freq} Hz")
            dB = initial_db
            dB_temp = 0
            fre_result=0
            response_count = 0
            response_first= 0 #0=YES, 1=NO
            while True:
                dB=dB_temp
                print(f"현재 데시벨: {dB} dB")
                
                # play_tone(wave)
                SetSystemVolume.set_system_volume_by_db(dB)
                GenerateTone.generate_tone(freq, dB, duration_ms, sample_rate)
                # Wait for user input
                response = input("들리나요? (y/n): ").strip().lower()

                # first response 
                if response == 'y':
                    if response_first == 0: # check first response
                        response_first = 1
                        dB_temp += db_step_after_first_response
                        fre_result=dB     
                    else: 
                        dB_temp += db_step_after_first_response
                        response_count += 1
                        fre_result=dB

                elif response == 'n':
                    if response_first == 0: # check first response
                        dB_temp += db_step_response
                    
                    if response_first == 1:
                        dB_temp += db_step_no_response
                        response_count += 1

                else:
                    print("잘못된 입력입니다. 'y' 또는 'n'을 입력해 주세요.")

                
                # 0 dB HL 이하일 경우
                if dB_temp < 0:
                    dB_temp = 0

                # Record the threshold after 3 responses
                if response_count == 3:
                    results[freq] = fre_result
                    print(f"{freq} Hz의 청력 역치: {fre_result} dB")
                    break
            

        print("검사가 완료되었습니다.")
        print("청력 역치 결과:", results)

        return results


# TTS 음성을 재생하는 클래스
class PlayTone():
    def adjust_volume_and_play(file_name, dB_change, sample_rate):
        # 시스템 볼륨 조절
        SetSystemVolume.set_system_volume_by_db(dB_change)

        # TTS 음성 재생
        wave_read = AudioSegment.from_wav(file_name)
        wave_changed = wave_read.set_frame_rate(sample_rate)
        wave_changed = wave_read.set_channels(1)
        wave_changed = wave_read.set_sample_width(2)
        play(wave_changed)


# SRT(Speech Recognition Threshold) 클래스
class SpeechRecognitionThreshold(PlayTone):
    # 1음절 SRT 검사
    def srt_1_syllable(initial_db, db_step_response, db_step_no_response, db_step_after_first_response, sample_rate):
        print("SRT 검사를 시작합니다.")
        dB = initial_db
        dB_temp = 0
        db_result = 0
        response_count = 0
        response_first= 0 #0=YES, 1=NO
        randNum = np.random.randint(1, 5) # 1 ~ 4까지 단음절 폴더 랜덤 선택
        file_list = os.listdir(os.path.join(os.path.dirname(__file__), '어음TTS', '1음절', f'표{randNum}')) # 어음TTS 폴더 내 1음절 폴더 표1~4 리스트
        while True:
            dB=dB_temp
            print(f"현재 데시벨: {dB} dB")
            syllable = file_list[np.random.randint(0, len(file_list))]
            print(f"테스트 음절: {syllable.rstrip('.wav')}")
            file_name = os.path.join(os.path.dirname(__file__), '어음TTS', '1음절', f'표{randNum}', syllable)
            PlayTone.adjust_volume_and_play(file_name, dB, sample_rate)
            # Wait for user input
            response = input("들리나요? (y/n): ").strip().lower()
            
            # first response
            if response == 'y':
                if response_first == 0: # check first response
                    response_first = 1
                    dB_temp += db_step_after_first_response
                    db_result=dB     
                else: 
                    dB_temp += db_step_after_first_response
                    response_count += 1
                    db_result=dB   
                        
            elif response == 'n':
                if response_first == 0: # check first response
                    dB_temp += db_step_response
                
                if response_first == 1:
                    dB_temp += db_step_no_response
                    response_count += 1
                    
            else:
                print("잘못된 입력입니다. 'y' 또는 'n'을 입력해 주세요.")

            # Record the threshold after 3 responses
            if response_count == 3:
                break

        print("검사가 완료되었습니다.")
        print("청력 역치 결과:", db_result)
        return db_result
    
    # 2음절 SRT 검사
    def srt_2_syllable(initial_db, db_step_response, db_step_no_response, db_step_after_first_response, sample_rate):
        print("SRT 검사를 시작합니다.")
        dB = initial_db
        dB_temp = 0
        db_result = 0
        response_count = 0
        response_first= 0 #0=YES, 1=NO
        file_list = os.listdir(os.path.join(os.path.dirname(__file__), '어음TTS', '2음절')) # 어음TTS 폴더 내 2음절 폴더 리스트
        while True:
            dB=dB_temp
            print(f"현재 데시벨: {dB} dB")
            syllable = file_list[np.random.randint(0, len(file_list))]
            print(f"테스트 음절: {syllable.rstrip('.wav')}")
            file_name = os.path.join(os.path.dirname(__file__), '어음TTS', '2음절', syllable)
            PlayTone.adjust_volume_and_play(file_name, dB, sample_rate)
            # Wait for user input
            response = input("들리나요? (y/n): ").strip().lower()
            
            # first response 
            if response == 'y':
                if response_first == 0: # check first response
                    response_first = 1
                    dB_temp += db_step_after_first_response
                    db_result=dB     
                else: 
                    dB_temp += db_step_after_first_response
                    response_count += 1
                    db_result=dB   
                        
            elif response == 'n':
                if response_first == 0: # check first response
                    dB_temp += db_step_response
                
                if response_first == 1:
                    dB_temp += db_step_no_response
                    response_count += 1
                    
            else:
                print("잘못된 입력입니다. 'y' 또는 'n'을 입력해 주세요.")

            # Record the threshold after 3 responses
            if response_count == 3:
                break

        print("검사가 완료되었습니다.")
        print("청력 역치 결과:", db_result)
        return db_result


# SDT(Speech Discrimination Test) 클래스
class SpeechDiscriminationTest(PlayTone):
    # 1음절 SDT 검사
    def sdt_1_syllable(test_dB, sample_rate):
        print("SDT 검사를 시작합니다.")
        randNum = np.random.randint(1, 5) # 1 ~ 4까지 TTS 음성 폴더 랜덤 선택
        file_list = os.listdir(os.path.join(os.path.dirname(__file__), '어음TTS', '1음절', f'표{randNum}')) # 어음TTS 폴더 내 1음절 폴더 표1~4 리스트
        random_sample_list = np.random.choice(file_list, 10, replace=False) # 10개의 음절 랜덤 선택
        db = test_dB + 30 # SRT 결과값에 30 dB 더한 값으로 설정
        yes_count = 0

        print("랜덤 음절 리스트:", random_sample_list)
        print(f"검사 데시벨: {db} dB")
        
        for syllable in random_sample_list:
            file_name = os.path.join(os.path.dirname(__file__), '어음TTS', '1음절', f'표{randNum}', syllable)
            print(f"테스트 음절: {syllable.rstrip('.wav')}")
            result_list = []
            PlayTone.adjust_volume_and_play(file_name, db, sample_rate)
            response = input("들리나요? (y/n): ").strip().lower()
            # first response 
            if response == 'y':
                yes_count += 1
                result_list.append("y")
            
            elif response == 'n':
                result_list.append("n")

            else:
                print("잘못된 입력입니다. 'y' 또는 'n'을 입력해 주세요.")
        
        final_result = {
            "단어 리스트": list(map(lambda x: x.rstrip('.wav'), random_sample_list)),
            "단어 감지 횟수": yes_count
        }
        print("테스트 결과:", final_result)
        
        return final_result
    
    # 2음절 SDT 검사
    def sdt_2_syllable(test_dB, sample_rate):
        print("SDT 검사를 시작합니다.")
        file_list = os.listdir(os.path.join(os.path.dirname(__file__), '어음TTS', '2음절')) # 어음TTS 폴더 내 2음절 폴더 표1~4 리스트
        random_sample_list = np.random.choice(file_list, 10, replace=False) # 10개의 음절 랜덤 선택
        db = test_dB + 30 # SRT 결과값에 30 dB 더한 값으로 설정
        yes_count = 0

        print("랜덤 음절 리스트:", random_sample_list)
        print(f"검사 데시벨: {db} dB")
        
        for syllable in random_sample_list:
            file_name = os.path.join(os.path.dirname(__file__), '어음TTS', '2음절', syllable)
            print(f"테스트 음절: {syllable.rstrip('.wav')}")
            result_list = []
            PlayTone.adjust_volume_and_play(file_name, db, sample_rate)
            response = input("들리나요? (y/n): ").strip().lower()
            # first response 
            if response == 'y':
                yes_count += 1
                result_list.append("y")
            
            elif response == 'n':
                result_list.append("n")

            else:
                print("잘못된 입력입니다. 'y' 또는 'n'을 입력해 주세요.")
        
        final_result = {
            "단어 리스트": list(map(lambda x: x.rstrip('.wav'), random_sample_list)),
            "단어 감지 횟수": yes_count
        }
        print("테스트 결과:", final_result)
        
        return final_result