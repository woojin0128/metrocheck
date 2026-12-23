"""맵 파일 읽기.

맵 파일은 한 줄에 한 가지를 적는 글자 파일이다.

    # 이 줄은 설명(주석)
    시작 마을
    목표 왕좌
    길 마을 - 숲                 양쪽으로 다닐 수 있는 길
    길 숲 - 동굴 [대시]          '대시'가 있어야 지나갈 수 있는 길
    길 절벽 > 지하수로           한쪽으로만 갈 수 있는 길(떨어지기 등)
    길 탑 - 왕좌 [대시+이단점프 | 갈고리]
                                 대시와 이단점프를 둘 다 가졌거나, 갈고리가 있으면 통과
    능력 숲 : 대시               '숲'에 가면 '대시'를 얻는다

영어 낱말(start, goal, edge, item, room)도 쓸 수 있다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

KEYWORDS = {
    '시작': 'start', 'start': 'start',
    '목표': 'goal', 'goal': 'goal',
    '길': 'edge', 'edge': 'edge',
    '능력': 'item', 'item': 'item',
    '방': 'room', 'room': 'room',
}

ARROW = re.compile(r'\s+(-|>|<)\s+')


class MapError(ValueError):
    """맵 파일에 잘못된 줄이 있을 때."""

    def __init__(self, line_no: int, line: str, reason: str):
        super().__init__(f'{line_no}번째 줄: {reason}\n    {line}')
        self.line_no = line_no
        self.reason = reason


@dataclass
class Edge:
    src: str
    dst: str
    # 통과 조건: 여러 '경우' 중 하나만 맞으면 된다. 각 경우는 함께 가져야 하는 능력 묶음.
    # 조건이 없는 길은 [frozenset()] 이다.
    need: list[frozenset[str]]
    one_way: bool
    line_no: int = 0

    def label(self) -> str:
        arrow = '>' if self.one_way else '-'
        text = f'{self.src} {arrow} {self.dst}'
        if self.need != [frozenset()]:
            text += ' [' + ' | '.join('+'.join(sorted(a)) for a in self.need) + ']'
        return text


@dataclass
class GameMap:
    rooms: list[str] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    items: dict[str, list[str]] = field(default_factory=dict)  # 방 이름 → 그 방에서 얻는 능력들
    start: str | None = None
    goal: str | None = None

    def add_room(self, name: str) -> None:
        if name not in self.rooms:
            self.rooms.append(name)

    @property
    def abilities(self) -> list[str]:
        """맵에 나오는 모든 능력 (얻는 곳이나 길 조건에 나온 것), 처음 나온 차례대로."""
        seen: list[str] = []
        for room in self.rooms:
            for a in self.items.get(room, []):
                if a not in seen:
                    seen.append(a)
        for e in self.edges:
            for alt in e.need:
                for a in sorted(alt):
                    if a not in seen:
                        seen.append(a)
        return seen

    def to_text(self) -> str:
        """맵을 다시 맵 파일 글자로 바꾼다 (생성기가 쓴다)."""
        out = [f'시작 {self.start}', f'목표 {self.goal}', '']
        for e in self.edges:
            out.append('길 ' + e.label())
        out.append('')
        for room in self.rooms:
            if self.items.get(room):
                out.append(f'능력 {room} : ' + ', '.join(self.items[room]))
        return '\n'.join(out) + '\n'


def _parse_need(text: str, line_no: int, line: str) -> list[frozenset[str]]:
    alts = []
    for part in text.split('|'):
        names = [n.strip() for n in re.split(r'[+,]', part) if n.strip()]
        if not names:
            raise MapError(line_no, line, '[ ] 안의 조건이 비어 있어요')
        alts.append(frozenset(names))
    return alts


def parse(text: str) -> GameMap:
    gm = GameMap()
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        word, _, rest = line.partition(' ')
        kind = KEYWORDS.get(word.lower())
        rest = rest.strip()
        if kind is None:
            raise MapError(line_no, raw, f"'{word}'은(는) 모르는 낱말이에요 (시작/목표/길/능력/방 중 하나)")
        if not rest:
            raise MapError(line_no, raw, '이름이 빠졌어요')

        if kind in ('start', 'goal'):
            if getattr(gm, kind) is not None:
                raise MapError(line_no, raw, f"'{word}'이(가) 두 번 나왔어요")
            setattr(gm, kind, rest)
            gm.add_room(rest)
        elif kind == 'room':
            gm.add_room(rest)
        elif kind == 'item':
            room, sep, names = rest.partition(':')
            room = room.strip()
            if not sep or not room:
                raise MapError(line_no, raw, "'능력 방이름 : 능력이름' 꼴로 적어 주세요")
            abilities = [n.strip() for n in names.split(',') if n.strip()]
            if not abilities:
                raise MapError(line_no, raw, '얻는 능력 이름이 빠졌어요')
            gm.add_room(room)
            gm.items.setdefault(room, []).extend(abilities)
        else:  # edge
            need = [frozenset()]
            m = re.search(r'\[(.*)\]\s*$', rest)
            if m:
                need = _parse_need(m.group(1), line_no, raw)
                rest = rest[:m.start()].strip()
            parts = ARROW.split(rest)
            if len(parts) != 3 or not parts[0].strip() or not parts[2].strip():
                raise MapError(line_no, raw, "'길 방A - 방B' 또는 '길 방A > 방B' 꼴로 적어 주세요 (기호 양옆에 띄어쓰기)")
            a, arrow, b = parts[0].strip(), parts[1], parts[2].strip()
            if arrow == '<':
                a, b, arrow = b, a, '>'
            if a == b:
                raise MapError(line_no, raw, '같은 방끼리 잇는 길이에요')
            gm.add_room(a)
            gm.add_room(b)
            gm.edges.append(Edge(a, b, need, arrow == '>', line_no))

    if gm.start is None:
        raise MapError(0, '', "'시작 방이름' 줄이 없어요")
    if gm.goal is None:
        raise MapError(0, '', "'목표 방이름' 줄이 없어요")
    seen_items: dict[str, str] = {}
    for room in gm.rooms:
        for a in gm.items.get(room, []):
            if a in seen_items:
                raise MapError(0, '', f"능력 '{a}'을(를) 얻는 곳이 두 군데예요 ({seen_items[a]}, {room})")
            seen_items[a] = room
    return gm


def load(path: str) -> GameMap:
    """UTF-8로 읽고, 안 되면 윈도우 메모장의 옛 한글 인코딩(cp949)으로 다시 읽는다."""
    with open(path, 'rb') as f:
        raw = f.read()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp949')
    return parse(text)
