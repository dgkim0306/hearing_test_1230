# routes/__init__.py

# 이 파일은 Flask Blueprint를 초기화하고, 다른 라우트 모듈을 가져옵니다.
from .main_routes import main_routes
from .pta_routes import pta_routes
from .srt_sdt_routes import srt_sdt_routes
#from .noise_reduction_routes import noise_reduction_routes

__all__ = [
    "main_routes",
    "pta_routes",
    "srt_sdt_routes"
]