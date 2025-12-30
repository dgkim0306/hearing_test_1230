# utils/volume_utils.py

from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

def set_system_volume(volume_level):
    """
    시스템의 마스터 볼륨을 설정합니다.

    Args:
        volume_level (int): 설정할 볼륨 수준 (0-100)
    """
    try:
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(
            IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        volume.SetMasterVolumeLevelScalar(volume_level / 100, None)
        print(f"System volume set to {volume_level}%")
    except Exception as e:
        print(f"Failed to set system volume: {e}")