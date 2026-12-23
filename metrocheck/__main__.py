"""명령줄에서 쓰기.

    python -m metrocheck 검사 맵.txt          맵 검사 (check)
    python -m metrocheck 검사 맵.txt --json   결과를 JSON으로
    python -m metrocheck 생성 --방 40 --능력 5 --한쪽 0.1 --씨앗 7   실험용 맵 만들기 (gen)
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys

from . import __version__
from .analyze import analyze, route_stats
from .generate import generate
from .mapfile import MapError, load
from .report import text


def _write(text: str) -> None:
    """출력을 head 같은 명령에 넘겼다가 중간에 끊겨도 오류 없이 끝낸다."""
    try:
        sys.stdout.write(text if text.endswith('\n') else text + '\n')
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog='metrocheck', description='메트로배니아 맵 검사기 — 완주 가능 여부, 갇히는 곳, 되돌아가기를 계산해요.')
    p.add_argument('--version', action='version', version=f'metrocheck {__version__}')
    sub = p.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('검사', aliases=['check'], help='맵 파일 검사')
    c.add_argument('map', help='맵 파일 경로')
    c.add_argument('--json', action='store_true', help='결과를 JSON으로 출력')
    c.add_argument('--고칠곳없이', '--no-fix', dest='no_fix', action='store_true', help='고칠 곳 추천 계산을 건너뜀')

    g = sub.add_parser('생성', aliases=['gen'], help='실험용 무작위 맵 만들기')
    g.add_argument('--방', '--rooms', dest='rooms', type=int, default=40)
    g.add_argument('--능력', '--abilities', dest='abilities', type=int, default=5)
    g.add_argument('--한쪽', '--one-way', dest='one_way', type=float, default=0.0, help='길이 한쪽 길이 될 확률 (0~1)')
    g.add_argument('--지름길', '--shortcuts', dest='shortcuts', type=float, default=0.25, help='방 수 대비 지름길 비율')
    g.add_argument('--씨앗', '--seed', dest='seed', type=int, default=None)

    a = p.parse_args(argv)
    if a.cmd in ('검사', 'check'):
        try:
            gm = load(a.map)
        except MapError as e:
            print(f'맵 파일 오류 — {e}', file=sys.stderr)
            return 2
        except OSError as e:
            print(f'파일을 열 수 없어요: {e}', file=sys.stderr)
            return 2
        res = analyze(gm, suggest_fixes=not a.no_fix)
        if a.json:
            data = dataclasses.asdict(res)
            data['any_route_stats'] = route_stats(res.any_route)
            data['full_route_stats'] = route_stats(res.full_route)
            _write(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            _write(text(res, a.map))
        return 0 if res.beatable and res.softlock_states == 0 else 1
    gm = generate(a.rooms, a.abilities, a.one_way, a.shortcuts, seed=a.seed)
    _write(gm.to_text())
    return 0


if __name__ == '__main__':
    sys.exit(main())
