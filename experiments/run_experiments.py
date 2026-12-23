"""보고서에 쓴 실험을 다시 돌리는 스크립트.

    python experiments/run_experiments.py            # 결과를 experiments/results.md 에 씀
    python experiments/run_experiments.py --quick    # 맵 수를 줄여 빨리 확인

씨앗(seed)을 고정했기 때문에 같은 컴퓨터가 아니어도 걸린 시간을 빼면 같은 숫자가 나온다.
"""
from __future__ import annotations

import argparse
import os
import platform
import statistics as stats
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from metrocheck import __version__, analyze, route_stats  # noqa: E402
from metrocheck.generate import generate  # noqa: E402


def pct(x: float) -> str:
    return f'{x * 100:.1f}%'


def exp1(n_maps: int):
    """한쪽 길 비율에 따라 완주 불가·갇히는 곳·놓치는 능력이 얼마나 생기는가."""
    rows = []
    for p in (0.0, 0.05, 0.10, 0.15, 0.20, 0.30):
        unbeat = soft = miss = fixed1 = 0
        for seed in range(n_maps):
            r = analyze(generate(rooms=40, abilities=5, one_way=p, seed=seed), suggest_fixes=True)
            if not r.beatable:
                unbeat += 1
                continue
            if r.softlock_states:
                soft += 1
                if r.fixes and r.fixes[0].softlock_after == 0:
                    fixed1 += 1
            if r.missable_states:
                miss += 1
        beat = n_maps - unbeat
        rows.append((p, unbeat / n_maps, soft / n_maps, (soft / beat) if beat else 0.0, miss / n_maps,
                     (fixed1 / soft) if soft else None, soft))
    out = ['| 한쪽 길 확률 | 완주 불가 | 갇히는 곳 있음 | (완주 가능한 맵 중) | 놓치는 능력 있음 | 갇히는 맵 중 한쪽 길 1개 수정으로 해결 |',
           '|---|---|---|---|---|---|']
    for p, u, s, sb, m, f, sc in rows:
        out.append(f'| {p:.2f} | {pct(u)} | {pct(s)} | {pct(sb)} | {pct(m)} | {pct(f) + f" ({sc}개 중)" if f is not None else "-"} |')
    return '\n'.join(out), rows


def exp2(n_maps: int):
    """능력 수에 따라 '모두 모으고 완주' 경로의 길이·되돌아가기 비율·순서 자유도가 어떻게 변하는가 (한쪽 길 없음)."""
    rows = []
    for k in (1, 2, 4, 6, 8):
        moves, ratio, orders, states = [], [], [], []
        for seed in range(n_maps):
            r = analyze(generate(rooms=60, abilities=k, one_way=0.0, seed=seed), suggest_fixes=False)
            st = route_stats(r.full_route)
            moves.append(st['moves']); ratio.append(st['ratio']); orders.append(r.orders); states.append(r.states)
        rows.append((k, stats.mean(moves), stats.mean(ratio), stats.median(orders), max(orders), stats.mean(states)))
    out = ['| 능력 수 | 평균 이동 수 | 평균 되돌아가기 비율 | 얻는 순서 경우의 수 (중앙값 / 최대) | 평균 상태 수 |',
           '|---|---|---|---|---|']
    for k, mv, ra, om, ox, sn in rows:
        out.append(f'| {k} | {mv:.1f} | {pct(ra)} | {om:g} / {ox} | {sn:.0f} |')
    return '\n'.join(out), rows


def exp3(n_maps: int):
    """문(능력 잠금)을 어디에 두느냐(바로 앞 구역 / 더 앞 구역)와 지름길 수가 되돌아가기에 주는 영향."""
    rows = []
    for back in (0.0, 0.5, 1.0):
        for sc in (0.0, 0.25, 0.5):
            moves, ratio, orders = [], [], []
            for seed in range(n_maps):
                r = analyze(generate(rooms=60, abilities=5, one_way=0.0, shortcuts=sc, back_link=back, seed=seed),
                            suggest_fixes=False)
                st = route_stats(r.full_route)
                moves.append(st['moves']); ratio.append(st['ratio']); orders.append(r.orders)
            rows.append((back, sc, stats.mean(moves), stats.mean(ratio), stats.median(orders)))
    out = ['| 문을 앞쪽 구역에 둘 확률 | 지름길 비율 | 평균 이동 수 | 평균 되돌아가기 비율 | 얻는 순서 경우의 수 (중앙값) |',
           '|---|---|---|---|---|']
    for b, sc, mv, ra, om in rows:
        out.append(f'| {b:.1f} | {sc:.2f} | {mv:.1f} | {pct(ra)} | {om:g} |')
    return '\n'.join(out), rows


def exp4(n_maps: int):
    """맵 크기·능력 수에 따른 검사 시간."""
    rows = []
    for k in (4, 8, 12):
        for n in (50, 100, 200, 400):
            ms, states = [], []
            for seed in range(n_maps):
                gm = generate(rooms=n, abilities=k, one_way=0.0, seed=seed)
                t0 = time.perf_counter()
                r = analyze(gm, suggest_fixes=False)
                ms.append((time.perf_counter() - t0) * 1000)
                states.append(r.states)
            rows.append((k, n, stats.mean(states), stats.mean(ms), max(ms)))
    out = ['| 능력 수 | 방 수 | 평균 상태 수 | 평균 검사 시간 | 가장 오래 걸린 맵 |', '|---|---|---|---|---|']
    for k, n, sn, mean_ms, max_ms in rows:
        out.append(f'| {k} | {n} | {sn:.0f} | {mean_ms:.1f}ms | {max_ms:.1f}ms |')
    return '\n'.join(out), rows


def naive_states(gm):
    """능력을 이름 묶음(frozenset)으로, 길을 매번 전부 훑는 단순한 방법. 상태 수만 센다."""
    from collections import deque
    items = {r: frozenset(v) for r, v in gm.items.items()}
    start = (gm.start, items.get(gm.start, frozenset()))
    seen, q = {start}, deque([start])
    while q:
        room, have = q.popleft()
        if room == gm.goal:
            continue
        for e in gm.edges:
            if not any(alt <= have for alt in e.need):
                continue
            for a, b in ((e.src, e.dst),) + (() if e.one_way else ((e.dst, e.src),)):
                if a == room:
                    s = (b, have | items.get(b, frozenset()))
                    if s not in seen:
                        seen.add(s)
                        q.append(s)
    return len(seen)


def exp5(n_maps: int):
    """같은 맵을 단순한 방법과 메트로체크 방법으로 펼쳐 상태 수가 같은지, 시간은 얼마나 다른지."""
    t_naive = t_fast = 0.0
    same = 0
    for seed in range(n_maps):
        gm = generate(rooms=60, abilities=6, one_way=0.1, seed=seed)
        t0 = time.perf_counter(); a = naive_states(gm); t_naive += time.perf_counter() - t0
        t0 = time.perf_counter(); b = analyze(gm, suggest_fixes=False).states; t_fast += time.perf_counter() - t0
        same += a == b
    out = ['| 방법 | 맵 하나 평균 시간 | 상태 수 일치 |', '|---|---|---|',
           f'| 단순한 방법 (상태 펼치기만) | {t_naive / n_maps * 1000:.1f}ms | - |',
           f'| 메트로체크 (비트 + 이웃 목록, 전체 분석 포함) | {t_fast / n_maps * 1000:.1f}ms | {same}/{n_maps} |',
           '', f'→ 약 {t_naive / t_fast:.1f}배 빠름']
    return '\n'.join(out), (t_naive, t_fast, same)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    a = ap.parse_args()
    n1, n2, n3, n4, n5 = (100, 50, 30, 2, 10) if a.quick else (1000, 500, 300, 10, 100)
    t0 = time.perf_counter()
    parts = [f'# 메트로체크 실험 결과 (metrocheck {__version__})', '',
             f'- 파이썬 {platform.python_version()}, {platform.system()} {platform.machine()}',
             f'- 맵 수: 실험1 조건마다 {n1}개, 실험2 {n2}개, 실험3 {n3}개, 실험4 {n4}개, 실험5 {n5}개 (씨앗 0번부터)', '']
    for title, fn, n in (
        ('실험 1. 한쪽 길 확률 (방 40, 능력 5)', exp1, n1),
        ('실험 2. 능력 수 (방 60, 한쪽 길 없음)', exp2, n2),
        ('실험 3. 문 위치와 지름길 (방 60, 능력 5, 한쪽 길 없음)', exp3, n3),
        ('실험 4. 검사 시간 (한쪽 길 없음)', exp4, n4),
        ('실험 5. 능력을 비트로 나타낸 효과 (방 60, 능력 6, 한쪽 길 0.1)', exp5, n5),
    ):
        t = time.perf_counter()
        table, _ = fn(n)
        parts += [f'## {title}', '', table, '', f'(이 실험에 걸린 시간 {time.perf_counter() - t:.1f}초)', '']
        print(f'{title} 끝', file=sys.stderr)
    parts.append(f'전체 {time.perf_counter() - t0:.1f}초')
    text = '\n'.join(parts) + '\n'
    path = os.path.join(os.path.dirname(__file__), 'results_quick.md' if a.quick else 'results.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print(text)


if __name__ == '__main__':
    main()
