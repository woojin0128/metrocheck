"""실험용 무작위 맵 만들기 (자물쇠-열쇠 구조).

1. 방들을 '구역' (능력 수 + 1)개로 나눈다. 0번 구역에 시작 방이 있다.
2. 구역 안의 방은 조건 없는 양쪽 길로 나무 모양이 되게 잇는다.
3. j번 능력은 j번 구역 어딘가에 두고, (j+1)번 구역으로 들어가는 길은 j번 능력이 있어야 열린다.
   이 길은 바로 앞 구역이 아니라 더 앞의 구역에서 시작될 수도 있어서, 되돌아가기가 생긴다.
4. 지름길을 몇 개 더 놓는다. 지름길의 조건은 그 구역보다 앞에서 얻는 능력으로만 정한다.
5. 길마다 정해진 확률로 '한쪽 길'로 바꾼다. 한쪽 길이 생기면 갇히는 곳이 생길 수 있다.

1~4만 하면 언제나 완주할 수 있는 맵이 된다. 5가 실험에서 바꿔 보는 값이다.
"""
from __future__ import annotations

import random

from .mapfile import Edge, GameMap

ABILITY_NAMES = ['대시', '이단점프', '벽타기', '갈고리', '수영', '폭탄', '변신', '미끄러지기',
                 '내려찍기', '투시', '공중대시', '용암보호', '중력반전', '순간이동', '구르기', '불꽃']


def ability_name(j: int) -> str:
    return ABILITY_NAMES[j] if j < len(ABILITY_NAMES) else f'능력{j + 1}'


def generate(rooms: int = 40, abilities: int = 5, one_way: float = 0.0, shortcuts: float = 0.25,
             back_link: float = 0.5, seed: int | None = None) -> GameMap:
    if rooms < abilities + 2:
        raise ValueError('방 수는 능력 수 + 2 이상이어야 해요')
    rnd = random.Random(seed)
    zones_n = abilities + 1
    width = len(str(rooms))
    names = [f'방{i + 1:0{width}d}' for i in range(rooms)]

    # 구역 크기: 구역마다 적어도 1개(0번 구역은 시작 + 능력 자리로 2개), 나머지는 무작위
    sizes = [1] * zones_n
    sizes[0] = 2 if abilities else 1
    for _ in range(rooms - sum(sizes)):
        sizes[rnd.randrange(zones_n)] += 1
    zones, k = [], 0
    for s in sizes:
        zones.append(names[k:k + s])
        k += s
    zone_of = {r: z for z, zr in enumerate(zones) for r in zr}

    gm = GameMap(rooms=list(names), start=zones[0][0], goal=zones[-1][-1])
    edges: list[tuple[str, str, frozenset]] = []
    for zr in zones:  # 구역 안의 나무
        for i in range(1, len(zr)):
            edges.append((zr[rnd.randrange(i)], zr[i], frozenset()))
    for j in range(abilities):  # 능력 j → 구역 j+1 들어가는 문
        src_zone = j if rnd.random() >= back_link or j == 0 else rnd.randrange(j)
        src = rnd.choice(zones[src_zone])
        dst = zones[j + 1][0]
        edges.append((src, dst, frozenset([ability_name(j)])))
        # 능력 j는 구역 j 안, 시작 방·목표 방이 아닌 곳에
        spots = [r for r in zones[j] if r not in (gm.start, gm.goal)] or [r for r in zones[j] if r != gm.goal]
        gm.items[rnd.choice(spots)] = [ability_name(j)]
    have_pairs = {frozenset((a, b)) for a, b, _ in edges}
    for _ in range(round(shortcuts * rooms)):  # 지름길
        a, b = rnd.sample(names, 2)
        if frozenset((a, b)) in have_pairs or gm.goal in (a, b):
            continue
        zmax = max(zone_of[a], zone_of[b])
        if zmax == 0:
            need = frozenset()
        else:
            need = frozenset(ability_name(j) for j in rnd.sample(range(zmax), rnd.randint(1, min(2, zmax))))
        have_pairs.add(frozenset((a, b)))
        edges.append((a, b, need))

    for a, b, need in edges:
        ow = rnd.random() < one_way
        if ow and rnd.random() < 0.5:
            a, b = b, a
        gm.edges.append(Edge(a, b, [need], ow))
    return gm
