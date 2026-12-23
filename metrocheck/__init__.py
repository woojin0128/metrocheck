"""메트로체크: 메트로배니아 맵의 능력 잠금 구조를 검사하는 프로그램."""
__version__ = '1.0.0'

from .analyze import analyze, route_stats  # noqa: F401
from .mapfile import GameMap, MapError, load, parse  # noqa: F401
