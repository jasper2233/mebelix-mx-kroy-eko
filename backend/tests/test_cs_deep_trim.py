"""KDT pilniy markazi 3+ darajali polosani avval (torsovka + propil) / 2 ga tekislaydi (2026-12-16, «1308 Diyor»:
polosa 1224.6 = 80 + 568 + 568 + 2 × 4.3 — to'liq to'ldirilgan, stanok 2.65 tekislab oxirgi detal 565.35 chiqdi).
`deep_trim` yoqiq (standart) bo'lsa optimizator har chuqur polosada shuncha joy qoldiradi; o'chiq — avvalgi xulq."""
import random

from app.models import CSCutParams, CSMaterialParams, StockSheet
from app.services import optimizer as mod
from app.services.validate import deep_violations, validate


def _cut(deep: bool) -> CSCutParams:
    return CSCutParams(kerf=4.3, trim_length=1, trim_width=1, min_trim_cut=5, max_rotations=4, quality="fast",
                       deep_trim=deep)


def test_deep_trim_value():
    assert abs(mod.deep_trim(_cut(True)) - 2.65) < 1e-9
    assert mod.deep_trim(_cut(False)) == 0
    assert CSCutParams().deep_trim is True


def _items(seed: int):
    rnd = random.Random(seed)
    items = []
    for i in range(rnd.randint(8, 25)):
        l = rnd.choice([568, 390, 600, 80, 100, 1588, 544, 2068, 716, 398, 177, 802])
        w = rnd.choice([568, 390, 300, 80, 450, 559, 2068])
        items += [mod.Item(f"p{i}", i, l, w, True) for _ in range(rnd.randint(1, 4))]
    return items


def test_deep_strips_leave_room_for_machine_trim():
    st = [StockSheet(id="s", length=2750, width=1830)]
    r = mod.deep_trim(_cut(True))
    bad_old = 0
    for seed in range(8):
        items = _items(seed)
        new = mod.optimize(items, st, _cut(True), CSMaterialParams())
        assert not validate(new, items, st, _cut(True))
        assert not [x for m in new.maps if m.strips for x in deep_violations(m.strips[0], r)]
        old = mod.optimize(items, st, _cut(False), CSMaterialParams())
        bad_old += sum(len(deep_violations(m.strips[0], r)) for m in old.maps if m.strips)
    assert bad_old > 0          # o'chiq rejimda muammo haqiqatan bor (test bo'sh o'tmasin)


def test_deep_violations_detects_1308_strip():
    # 2-darajadagi bo'lak (polosa ichida) 1224.6 — ichida 80 + 568 + 568 to'liq
    kids, y = [], 0.0
    for a in (80, 568, 568):
        kids.append(dict(k="P", x=0, y=y, l=2100, w=a, c=[]))
        y += a + 4.3
    deep = dict(k="C", a="y", x=0, y=0, l=2100, w=1224.6, c=kids)
    strip = dict(k="C", a="x", x=0, y=0, l=2750, w=1224.6, c=[deep])
    root = dict(k="C", a="y", x=0, y=0, l=2750, w=1830, c=[strip])
    assert deep_violations(root, 2.65) == [2.65]
    assert deep_violations(root, 0) == []
