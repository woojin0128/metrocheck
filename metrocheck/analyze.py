"""맵 검사.

플레이어의 '상태'를 (지금 있는 방, 지금까지 얻은 능력 묶음)으로 본다. 능력은 잃지 않으므로
시작 상태에서 갈 수 있는 상태를 모두 너비 우선 탐색(BFS)으로 펼치면 다음을 정확히 알 수 있다.

- 완주 가능 여부와 최단 경로 (목표 방에 들어가면 게임이 끝난다고 본다)
- 갇히는 곳(소프트락): 시작에서 갈 수는 있지만, 거기서는 어떻게 해도 목표에 닿을 수 없는 상태
- 놓치는 능력: 목표에는 갈 수 있지만 남은 능력을 더는 얻을 수 없게 되는 상태
- 능력을 얻는 순서의 경우의 수(얼마나 자유롭게 돌아다닐 수 있는지)
"""
from __future__ import annotations

import copy
import time
from collections import deque
from dataclasses import dataclass, field

from .mapfile import GameMap


@dataclass
class Trap:
    """좋은 상태에서 나쁜 상태로 넘어가게 만드는 이동 한 가지."""
    edge: str               # 맵 파일에 적힌 길
    from_room: str
    to_room: str
    have: list[str]         # 그 길을 지난 뒤 가진 능력
    path: list[str]         # 시작부터 그 길을 지난 방까지 (가장 짧은 예)
    lost: list[str] = field(default_factory=list)  # 놓치는 능력일 때: 더는 얻을 수 없게 되는 능력


@dataclass
class Fix:
    edge: str
    softlock_before: int
    softlock_after: int


@dataclass
class Result:
    rooms: int
    edges: int
    one_way: int
    abilities: list[str]
    states: int
    elapsed_ms: float
    beatable: bool
    any_route: list[str] | None
    full_route: list[str] | None
    obtainable: list[str]
    softlock_states: int
    softlocks: list[Trap]
    missable_states: int
    missables: list[Trap]
    unreachable_rooms: list[str]
    unobtainable: list[str]
    no_source: list[str]
    blocked_edges: list[str]
    spheres: list[list[str]]
    orders: int
    gate_use: dict[str, int]
    fixes: list[Fix] = field(default_factory=list)


def route_stats(route: list[str] | None) -> dict:
    """경로의 이동 수, 다시 들른 이동 수, 되돌아가기 비율."""
    if not route:
        return {'moves': 0, 'revisits': 0, 'ratio': 0.0, 'distinct': 0}
    seen, revisits = {route[0]}, 0
    for room in route[1:]:
        if room in seen:
            revisits += 1
        seen.add(room)
    moves = len(route) - 1
    return {'moves': moves, 'revisits': revisits, 'ratio': revisits / moves if moves else 0.0, 'distinct': len(seen)}


class _Graph:
    """맵을 번호로 바꾼 것. 능력은 비트 하나씩."""

    def __init__(self, gm: GameMap):
        self.gm = gm
        self.names = list(gm.rooms)
        self.idx = {n: i for i, n in enumerate(self.names)}
        self.abil = gm.abilities
        self.bit = {a: 1 << i for i, a in enumerate(self.abil)}
        self.items = [0] * len(self.names)
        for room, lst in gm.items.items():
            for a in lst:
                self.items[self.idx[room]] |= self.bit[a]
        self.adj: list[list[tuple[int, tuple[int, ...], int]]] = [[] for _ in self.names]
        for ei, e in enumerate(gm.edges):
            needs = tuple(sum(self.bit[a] for a in alt) for alt in e.need)
            s, d = self.idx[e.src], self.idx[e.dst]
            self.adj[s].append((d, needs, ei))
            if not e.one_way:
                self.adj[d].append((s, needs, ei))
        self.start = self.idx[gm.start]
        self.goal = self.idx[gm.goal]

    def names_of(self, mask: int) -> list[str]:
        return [a for a in self.abil if mask & self.bit[a]]


def _explore(g: _Graph):
    """시작 상태에서 갈 수 있는 상태를 모두 펼친다."""
    R = len(g.names)
    start = (g.items[g.start] << 0, g.start)
    key0 = start[0] * R + start[1]
    ids = {key0: 0}
    room, mask, parent, depth = [g.start], [start[0]], [-1], [0]
    succ: list[list[tuple[int, int]]] = []
    i = 0
    while i < len(room):
        r, m = room[i], mask[i]
        out: list[tuple[int, int]] = []
        if r != g.goal:  # 목표 방에 들어가면 끝
            for d, needs, ei in g.adj[r]:
                for n in needs:
                    if n & ~m == 0:
                        break
                else:
                    continue
                nm = m | g.items[d]
                k = nm * R + d
                j = ids.get(k)
                if j is None:
                    j = len(room)
                    ids[k] = j
                    room.append(d); mask.append(nm); parent.append(i); depth.append(depth[i] + 1)
                out.append((j, ei))
        succ.append(out)
        i += 1
    return room, mask, parent, depth, succ


def _backward(targets, succ) -> set[int]:
    pred: list[list[int]] = [[] for _ in succ]
    for i, out in enumerate(succ):
        for j, _ in out:
            pred[j].append(i)
    good = set(targets)
    q = deque(targets)
    while q:
        j = q.popleft()
        for i in pred[j]:
            if i not in good:
                good.add(i)
                q.append(i)
    return good


def _path(i: int, room, parent, names) -> list[str]:
    out = []
    while i != -1:
        out.append(names[room[i]])
        i = parent[i]
    return out[::-1]


def _traps(g, room, mask, parent, depth, succ, inside: set[int], outside_ok, limit=20):
    """inside(좋은 상태)에서 inside 밖으로 나가는 이동을 길마다 하나씩, 가장 일찍 닿는 예로 모은다."""
    best: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    for i in inside:
        for j, ei in succ[i]:
            if j in inside or not outside_ok(j):
                continue
            key = (ei, room[i], room[j])
            if key not in best or depth[i] < best[key][0]:
                best[key] = (depth[i], i, j)
    traps = []
    for (ei, _, _), (_, i, j) in sorted(best.items(), key=lambda kv: (kv[1][0], kv[0])):
        traps.append((Trap(
            edge=g.gm.edges[ei].label(), from_room=g.names[room[i]], to_room=g.names[room[j]],
            have=g.names_of(mask[j]), path=_path(i, room, parent, g.names) + [g.names[room[j]]]), j))
    return traps[:limit]


def _count_orders(mask, succ, allowed: set[int], start_mask: int, full_mask: int) -> int:
    """능력 묶음이 커지는 차례(얻는 순서)의 경우의 수. allowed 상태끼리의 이동만 센다."""
    nxt: dict[int, set[int]] = {}
    for i in allowed:
        for j, _ in succ[i]:
            if j in allowed and mask[j] != mask[i]:
                nxt.setdefault(mask[i], set()).add(mask[j])
    masks = {start_mask} | {m for s in nxt.values() for m in s} | set(nxt)
    ways = {m: 0 for m in masks}
    ways[start_mask] = 1
    for m in sorted(masks, key=lambda x: bin(x).count('1')):
        for n in nxt.get(m, ()):
            ways[n] += ways[m]
    return ways.get(full_mask, 0)


def _spheres(g: _Graph) -> list[list[str]]:
    """'단계': 지금 가진 능력으로 시작 방에서 닿는 곳의 능력을 모두 얻고, 다시 넓혀 가기를 반복."""
    have, spheres = 0, []
    while True:
        seen, q = {g.start}, deque([g.start])
        while q:
            r = q.popleft()
            for d, needs, _ in g.adj[r]:
                if d not in seen and any(n & ~have == 0 for n in needs):
                    seen.add(d)
                    q.append(d)
        got = 0
        for r in seen:
            got |= g.items[r]
        new = got & ~have
        if not new:
            return spheres
        spheres.append(g.names_of(new))
        have |= new


def _softlock_count(gm: GameMap) -> int:
    g = _Graph(gm)
    room, mask, parent, depth, succ = _explore(g)
    goals = [i for i, r in enumerate(room) if r == g.goal]
    if not goals:
        return -1
    return len(room) - len(_backward(goals, succ))


def analyze(gm: GameMap, suggest_fixes: bool = True) -> Result:
    t0 = time.perf_counter()
    g = _Graph(gm)
    room, mask, parent, depth, succ = _explore(g)
    n = len(room)

    goals = [i for i in range(n) if room[i] == g.goal]
    beatable = bool(goals)
    any_route = _path(min(goals), room, parent, g.names) if beatable else None  # BFS 순서 = 가장 짧은 것

    obtainable_mask = 0
    for m in mask:
        obtainable_mask |= m
    full = [i for i in goals if mask[i] == obtainable_mask]
    full_route = _path(min(full), room, parent, g.names) if full else None

    good = _backward(goals, succ) if beatable else set()
    full_good = _backward(full, succ) if full else set()

    softlocks = []
    if beatable:
        softlocks = [t for t, _ in _traps(g, room, mask, parent, depth, succ, good, lambda j: True)]
    missables = []
    if full:
        # 목표 방에 들어가 게임을 끝내는 것은 '놓침'으로 치지 않는다
        for t, j in _traps(g, room, mask, parent, depth, succ, full_good,
                           lambda j: j in good and room[j] != g.goal):
            missables.append(t)  # 그 길을 지난 뒤 더는 얻을 수 없는 능력을 찾는다
            reach, q = {j}, deque([j])
            while q:
                x = q.popleft()
                for y, _ in succ[x]:
                    if y not in reach:
                        reach.add(y)
                        q.append(y)
            later = 0
            for x in reach:
                later |= mask[x]
            t.lost = g.names_of(obtainable_mask & ~later)

    reached_rooms = {room[i] for i in range(n)}
    unreachable = [g.names[r] for r in range(len(g.names)) if r not in reached_rooms]
    has_source = {a for lst in gm.items.values() for a in lst}
    no_source = [a for a in g.abil if a not in has_source]
    unobtainable = [a for a in g.abil if a in has_source and not obtainable_mask & g.bit[a]]
    blocked = []  # 간 곳과 못 간 곳 사이에 걸친 길 (잠긴 문이거나, 반대 방향 한쪽 길)
    for e in gm.edges:
        s, d = g.idx[e.src], g.idx[e.dst]
        if (s in reached_rooms) != (d in reached_rooms):
            blocked.append(e.label())

    if full_good:
        orders = _count_orders(mask, succ, full_good, mask[0], obtainable_mask)
    else:
        orders = 0

    gate_use = {a: 0 for a in g.abil}
    for e in gm.edges:
        for a in set().union(*e.need):
            gate_use[a] += 1

    elapsed = (time.perf_counter() - t0) * 1000
    res = Result(
        rooms=len(g.names), edges=len(gm.edges), one_way=sum(e.one_way for e in gm.edges),
        abilities=list(g.abil), states=n, elapsed_ms=elapsed, beatable=beatable,
        any_route=any_route, full_route=full_route, obtainable=g.names_of(obtainable_mask),
        softlock_states=(n - len(good)) if beatable else 0, softlocks=softlocks,
        missable_states=sum(1 for i in good if i not in full_good and room[i] != g.goal) if full else 0,
        missables=missables,
        unreachable_rooms=unreachable, unobtainable=unobtainable, no_source=no_source,
        blocked_edges=blocked, spheres=_spheres(g), orders=orders, gate_use=gate_use)

    if suggest_fixes and beatable and res.softlock_states:
        res.fixes = suggest(gm, res.softlock_states)
    return res


def suggest(gm: GameMap, before: int) -> list[Fix]:
    """한쪽 길을 하나씩 양쪽 길로 바꿔 보고, 갇히는 상태가 줄어드는 것을 적게 남는 차례로 알려 준다."""
    fixes = []
    for ei, e in enumerate(gm.edges):
        if not e.one_way:
            continue
        trial = copy.copy(gm)
        trial.edges = list(gm.edges)
        trial.edges[ei] = copy.copy(e)
        trial.edges[ei].one_way = False
        after = _softlock_count(trial)
        if 0 <= after < before:
            fixes.append(Fix(e.label(), before, after))
    fixes.sort(key=lambda f: (f.softlock_after, f.edge))
    return fixes
