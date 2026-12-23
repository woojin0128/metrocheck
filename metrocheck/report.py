"""검사 결과를 글자로 보여 주기."""
from __future__ import annotations

from .analyze import Result, route_stats


def _abil(names: list[str]) -> str:
    return '{' + ', '.join(names) + '}' if names else '{없음}'


def _route(route: list[str], width: int = 6) -> str:
    if len(route) <= width * 2:
        return ' → '.join(route)
    return ' → '.join(route[:width]) + f' → …({len(route) - width * 2}칸)… → ' + ' → '.join(route[-width:])


def text(res: Result, title: str = '') -> str:
    L = []
    L.append(f'메트로체크 검사 결과{": " + title if title else ""}')
    L.append('-' * 48)
    L.append(f'방 {res.rooms}개 · 길 {res.edges}개 (한쪽 길 {res.one_way}개) · 능력 {len(res.abilities)}개')
    L.append(f'살펴본 상태(방 × 가진 능력) {res.states}개 · 걸린 시간 {res.elapsed_ms:.1f}ms')
    L.append('')

    if res.beatable:
        st = route_stats(res.any_route)
        L.append(f'[1] 완주: 가능 — 가장 짧은 길 {st["moves"]}칸 이동')
        L.append(f'    {_route(res.any_route)}')
    else:
        L.append('[1] 완주: 불가능 — 시작에서 목표 방까지 갈 방법이 없어요')
        if res.blocked_edges:
            L.append('    갈 수 있는 곳과 못 가는 곳 사이의 길 (잠긴 문이거나 반대 방향 한쪽 길):')
            for e in res.blocked_edges[:10]:
                L.append(f'      · {e}')

    if res.full_route:
        st = route_stats(res.full_route)
        L.append(f'[2] 능력 모두 모으고 완주: 가능 — {st["moves"]}칸 이동, 이 중 {st["revisits"]}칸은 이미 간 방으로 '
                 f'되돌아가기 (되돌아가기 비율 {st["ratio"] * 100:.0f}%)')
    elif res.beatable:
        L.append('[2] 능력 모두 모으고 완주: 불가능')

    if not res.beatable:
        L.append('[3] 갇히는 곳: (완주할 수 없는 맵이라 따로 따지지 않아요)')
    elif res.softlock_states == 0:
        L.append('[3] 갇히는 곳(소프트락): 없음')
    else:
        L.append(f'[3] 갇히는 곳(소프트락): 갇히는 상태 {res.softlock_states}개, 들어가게 되는 길 {len(res.softlocks)}가지')
        for t in res.softlocks[:5]:
            L.append(f"    · '{t.edge}' 길로 {t.to_room}에 가면, 능력 {_abil(t.have)}로는 다시 목표에 갈 수 없어요")
            L.append(f'      예: {_route(t.path)}')

    if res.missables:
        L.append(f'[4] 놓치면 다시 못 얻는 능력: 해당 상태 {res.missable_states}개')
        for t in res.missables[:5]:
            L.append(f"    · '{t.edge}' 길로 {t.to_room}에 가면 {_abil(t.lost)}을(를) 더는 얻을 수 없어요")
            L.append(f'      예: {_route(t.path)}')
    else:
        L.append('[4] 놓치면 다시 못 얻는 능력: 없음')

    L.append('[5] 갈 수 없는 방: ' + (', '.join(res.unreachable_rooms) if res.unreachable_rooms else '없음'))
    bad = res.unobtainable + [f'{a}(얻는 곳 없음)' for a in res.no_source]
    L.append('[6] 얻을 수 없는 능력: ' + (', '.join(bad) if bad else '없음'))

    if res.spheres:
        L.append('[7] 능력을 얻는 단계: ' + ' → '.join(f'{i}단계 {", ".join(s)}' for i, s in enumerate(res.spheres, 1)))
    else:
        L.append('[7] 능력을 얻는 단계: 얻을 수 있는 능력 없음')
    if res.full_route:
        L.append(f'[8] 능력을 얻는 순서의 경우의 수: {res.orders}가지 (1이면 순서가 하나로 정해진 일자 구조)')
    if res.gate_use:
        L.append('[9] 능력마다 막고 있는 길 수: ' + ', '.join(f'{a} {c}' for a, c in res.gate_use.items()))

    if res.fixes:
        L.append('')
        L.append('고칠 곳 추천 (한쪽 길을 양쪽 길로 바꾸면):')
        for f in res.fixes[:5]:
            L.append(f"    · '{f.edge}' → 갇히는 상태 {f.softlock_before}개가 {f.softlock_after}개로")
    elif res.beatable and res.softlock_states:
        L.append('')
        L.append('고칠 곳 추천: 한쪽 길 하나만 바꿔서는 줄지 않아요. 갇히는 방에서 나가는 길을 새로 만들어 보세요.')
    return '\n'.join(L)
