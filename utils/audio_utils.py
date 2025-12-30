import numpy as np
import simpleaudio as sa
from scipy.signal import butter, lfilter

class GenerateTone:
    @staticmethod
    def generate_tone(frequency, db, duration_ms, sample_rate):
        amplitude = 10**(db / 20) * 0.5
        t = np.linspace(0, duration_ms / 1000, int(sample_rate * duration_ms / 1000), endpoint=False)
        wave_raw = amplitude * np.sin(2 * np.pi * frequency * t)
        wave = np.int16(wave_raw * 32767)
        play_obj = sa.play_buffer(wave, 1, 2, sample_rate)
        play_obj.wait_done()

    @staticmethod
    def play_syllable(syllable_file, db):
        print(f"Playing syllable file: {syllable_file} at {db} dB")
        wave_obj = sa.WaveObject.from_wave_file(syllable_file)
        audio_data = np.frombuffer(wave_obj.audio_data, dtype=np.int16)
        
        def low_pass_filter(data, cutoff_freq, sample_rate):
            nyquist = 0.5 * sample_rate
            normal_cutoff = cutoff_freq / nyquist
            b, a = butter(1, normal_cutoff, btype='low', analog=False)
            y = lfilter(b, a, data)
            return y