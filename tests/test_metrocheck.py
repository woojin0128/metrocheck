import contextlib
import io
import os
import tempfile
import unittest
from collections import deque

from metrocheck import analyze, parse, route_stats
from metrocheck.__main__ import main
from metrocheck.generate import generate
from metrocheck.mapfile import MapError

LINEAR = """
시작 A
목표 D
길 A - B
길 B - C [대시]
길 C - D [이단점프]
능력 B : 대시
능력 C : 이단점프
"""

SOFTLOCK = """
시작 A
목표 G
길 A - B
길 B - C
길 A > PIT           # 떨어지면 대시가 있어야 나올 수 있음
길 PIT - B [대시]
길 C - G [대시]
능력 C : 대시
"""


class ParseTest(unittest.TestCase):
    def test_basic(self):
        gm = parse(LINEAR)
        self.assertEqual(gm.start, 'A')
        self.assertEqual(gm.goal, 'D')
        self.assertEqual(gm.rooms, ['A', 'D', 'B', 'C'])
        self.assertEqual(gm.abilities, ['대시', '이단점프'])
        self.assertFalse(gm.edges[0].one_way)

    def test_or_and_reverse_arrow(self):
        gm = parse('시작 A\n목표 B\n길 B < A [대시+갈고리 | 이단점프]\n')
        e = gm.edges[0]
        self.assertTrue(e.one_way)
        self.assertEqual((e.src, e.dst), ('A', 'B'))
        self.assertEqual(e.need, [frozenset({'대시', '갈고리'}), frozenset({'이단점프'})])

    def test_english_keywords_and_spaces_in_names(self):
        gm = parse('start Main Hall\ngoal Throne Room\nedge Main Hall - Throne Room\n')
        self.assertEqual(gm.rooms, ['Main Hall', 'Throne Room'])
        self.assertTrue(analyze(gm).beatable)

    def test_errors(self):
        cases = {
            '시작 A\n목표 B\n문 A - B\n': '모르는 낱말',
            '목표 B\n길 A - B\n': '시작',
            '시작 A\n목표 B\n길 A B\n': '꼴로',
            '시작 A\n목표 B\n길 A - B\n능력 A : 대시\n능력 B : 대시\n': '두 군데',
            '시작 A\n목표 B\n길 A - B []\n': '비어',
            '시작 A\n시작 C\n목표 B\n': '두 번',
        }
        for text, word in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(MapError) as cm:
                    parse(text)
                self.assertIn(word, str(cm.exception))


class AnalyzeTest(unittest.TestCase):
    def test_linear(self):
        r = analyze(parse(LINEAR))
        self.assertTrue(r.beatable)
        self.assertEqual(r.any_route, ['A', 'B', 'C', 'D'])
        self.assertEqual(r.softlock_states, 0)
        self.assertEqual(r.spheres, [['대시'], ['이단점프']])
        self.assertEqual(r.orders, 1)

    def test_softlock_found_and_fixed(self):
        r = analyze(parse(SOFTLOCK))
        self.assertTrue(r.beatable)
        self.assertEqual(r.softlock_states, 1)
        t = r.softlocks[0]
        self.assertEqual((t.edge, t.to_room, t.have), ('A > PIT', 'PIT', []))
        self.assertEqual(t.path, ['A', 'PIT'])
        self.assertEqual([f.edge for f in r.fixes], ['A > PIT'])
        self.assertEqual(r.fixes[0].softlock_after, 0)

    def test_softlock_not_reported_when_you_have_the_ability(self):
        # 대시를 먼저 얻고 떨어지면 괜찮다 → 갇히는 상태는 '능력 없음'일 때 하나뿐
        r = analyze(parse(SOFTLOCK))
        self.assertNotIn(['대시'], [t.have for t in r.softlocks])

    def test_missable(self):
        text = """
        시작 A
        목표 G
        길 A - B
        길 B > G2          # 돌아올 수 없는 낭떠러지
        길 G2 - G
        길 A - S
        능력 S : 수영
        """
        r = analyze(parse(text))
        self.assertTrue(r.beatable)
        self.assertEqual(r.softlock_states, 0)
        self.assertEqual(r.missable_states, 1)  # (G2, 없음) — 목표 방에 들어가 끝내는 것은 놓침이 아님
        self.assertEqual(r.missables[0].lost, ['수영'])
        self.assertEqual(r.missables[0].edge, 'B > G2')

    def test_unbeatable_reports_blocking_edge(self):
        r = analyze(parse('시작 A\n목표 C\n길 A - B\n길 B - C [폭탄]\n'))
        self.assertFalse(r.beatable)
        self.assertEqual(r.no_source, ['폭탄'])
        self.assertEqual(r.blocked_edges, ['B - C [폭탄]'])
        self.assertEqual(r.unreachable_rooms, ['C'])

    def test_or_requirement(self):
        text = '시작 A\n목표 D\n길 A - B\n길 A - C\n길 B - D [대시+이단점프 | 갈고리]\n능력 C : 갈고리\n'
        r = analyze(parse(text))
        self.assertTrue(r.beatable)
        self.assertEqual(r.any_route, ['A', 'C', 'A', 'B', 'D'])
        self.assertEqual(r.no_source, ['대시', '이단점프'])

    def test_goal_is_terminal(self):
        # 목표 방을 지나쳐 능력을 얻을 수는 없다
        r = analyze(parse('시작 A\n목표 G\n길 A - G\n길 G - X\n능력 X : 대시\n'))
        self.assertEqual(r.unreachable_rooms, ['X'])
        self.assertEqual(r.unobtainable, ['대시'])

    def test_orders_counts_free_order(self):
        text = '시작 A\n목표 G\n길 A - B\n길 A - C\n길 A - G [대시+수영]\n능력 B : 대시\n능력 C : 수영\n'
        self.assertEqual(analyze(parse(text)).orders, 2)

    def test_route_stats(self):
        st = route_stats(['A', 'B', 'A', 'C', 'A'])
        self.assertEqual(st, {'moves': 4, 'revisits': 2, 'ratio': 0.5, 'distinct': 3})
        self.assertEqual(route_stats(None)['moves'], 0)


def naive(gm):
    """비트·번호를 쓰지 않는 단순한 다른 구현 — 결과를 맞춰 보는 용도."""
    def items(room):
        return frozenset(a for a in gm.items.get(room, []))

    def moves(room, have):
        if room == gm.goal:
            return
        for e in gm.edges:
            ok = any(alt <= have for alt in e.need)
            if not ok:
                continue
            if e.src == room:
                yield e.dst
            if not e.one_way and e.dst == room:
                yield e.src

    start = (gm.start, items(gm.start))
    seen, q, dist = {start}, deque([start]), {start: 0}
    graph = {}
    while q:
        room, have = q.popleft()
        nxt = set()
        for d in moves(room, have):
            s = (d, have | items(d))
            nxt.add(s)
            if s not in seen:
                seen.add(s)
                dist[s] = dist[(room, have)] + 1
                q.append(s)
        graph[(room, have)] = nxt

    def can_win(s, memo={}):
        stack, visited = [s], {s}
        while stack:
            x = stack.pop()
            if x[0] == gm.goal:
                return True
            for y in graph[x]:
                if y not in visited:
                    visited.add(y)
                    stack.append(y)
        return False

    wins = [s for s in seen if s[0] == gm.goal]
    beatable = bool(wins)
    soft = sum(1 for s in seen if not can_win(s)) if beatable else 0
    shortest = min(dist[s] for s in wins) if wins else None
    return len(seen), beatable, soft, shortest


class CrossCheckTest(unittest.TestCase):
    def test_against_naive_implementation(self):
        for seed in range(300):
            gm = generate(rooms=12, abilities=3, one_way=0.3, shortcuts=0.4, seed=seed)
            gm = parse(gm.to_text())
            r = analyze(gm, suggest_fixes=False)
            n, beatable, soft, shortest = naive(gm)
            with self.subTest(seed=seed):
                self.assertEqual(r.states, n)
                self.assertEqual(r.beatable, beatable)
                self.assertEqual(r.softlock_states, soft)
                if beatable:
                    self.assertEqual(route_stats(r.any_route)['moves'], shortest)


class GenerateTest(unittest.TestCase):
    def test_without_one_way_always_beatable_and_safe(self):
        for seed in range(200):
            gm = generate(rooms=30, abilities=5, one_way=0.0, seed=seed)
            r = analyze(gm, suggest_fixes=False)
            with self.subTest(seed=seed):
                self.assertTrue(r.beatable)
                self.assertEqual(r.softlock_states, 0)
                self.assertEqual(r.obtainable, r.abilities)
                self.assertIsNotNone(r.full_route)

    def test_roundtrip_text(self):
        gm = generate(rooms=25, abilities=4, one_way=0.2, seed=11)
        again = parse(gm.to_text())
        a, b = analyze(gm, False), analyze(again, False)
        self.assertEqual((a.states, a.beatable, a.softlock_states), (b.states, b.beatable, b.softlock_states))

    def test_same_seed_same_map(self):
        self.assertEqual(generate(seed=5).to_text(), generate(seed=5).to_text())


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main(list(args))
        return code, out.getvalue()

    def test_check_example(self):
        path = os.path.join(os.path.dirname(__file__), '..', 'examples', '성채.txt')
        code, out = self.run_cli('검사', path)
        self.assertEqual(code, 1)
        self.assertIn('우물 > 지하수로', out)

    def test_fixed_example_passes(self):
        path = os.path.join(os.path.dirname(__file__), '..', 'examples', '성채_고친판.txt')
        code, out = self.run_cli('check', path)
        self.assertEqual(code, 0, out)
        self.assertIn('갇히는 곳(소프트락): 없음', out)

    def test_bad_file(self):
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8') as f:
            f.write('시작 A\n목표 B\n문 A - B\n')
        try:
            code, out = self.run_cli('검사', f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(code, 2)
        self.assertIn('3번째 줄', out)

    def test_gen_then_check(self):
        code, out = self.run_cli('생성', '--방', '20', '--능력', '3', '--씨앗', '1')
        self.assertEqual(code, 0)
        self.assertTrue(analyze(parse(out)).beatable)


if __name__ == '__main__':
    unittest.main()
