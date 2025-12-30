class AudiometryConfig:
    sample_rate = 44100  # Sample rate in Hz
    initial_db = 30  # Starting dB level
    initial_db_subsequent_response = 20  # Decrease in dB for a correct response
    db_step_no_response = 5  # Increase in dB for no response
    db_step_after_first_response = 10  # Increase in dB after the first response without a response
    frequencies = [250, 500, 1000, 2000, 4000, 8000]  # Frequencies to test
    duration_ms = 500  # Duration of each tone in milliseconds
    syllable_dir_1 = r'D:/dgmif/청력테스트/hearingtest_updata_1219/package/package/어음TTS/1음절'
    syllable_dir_2 = r'D:/dgmif/청력테스트/hearingtest_updata_1219/package/package/어음TTS/2음절'
    WORD_POOL_TXT = r"D:/dgmif/청력테스트/hearingtest_updata_1219/package/package/korean_words.txt"
