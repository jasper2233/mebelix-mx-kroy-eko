"""Figurali detal: arraga to'g'ri to'rtburchak (zagotovka) beriladi, keyin XNC «teshib o'tuvchi» freza bilan figura / burchak
kesiladi. Bu modul arrachi va kromkachi cheki uchun detal figurasini hisoblaydi (2026-11-22, foydalanuvchi talabi):

  removed — kesib olib tashlanadigan qism(lar): chekda yo'l-yo'l chiziq (shtrix) bilan; halqalar `evenodd` qoidasi bilan
            chiziladi (tashqi figura konturi bo'lsa — to'rtburchak + kontur halqasi: oradagi qism shtrixlanadi);
  cuts    — kesishdan keyin paydo bo'ladigan YANGI qirralar (detal ichidan o'tgan freza yo'li): har birida uzunlik va
            kromka (bo'lsa) — kromka belgisi chekda shu qirra bo'ylab, metraji EL hisobiga (`calc.edge_usage`) qo'shiladi.

Koordinatalar — detalning chap-yuqori burchagidan, X uzunlik bo'ylab (o'ngga), Y en bo'ylab (pastga), mm; y = 0 — «top»
(elt) tomoni, x = 0 — «left» (ell). Bu XNC chizmasining fizik ko'rinishi (`xnc.machine_program`, burishsiz) bilan bir xil; orqa
yuzadagi dastur lits yuzaga akslantiriladi (`xnc_constraints.machine_side` — chap ↔ o'ng).

Yangi qirra kromkasi — manba ustuvorligi:
  1. Bazis `.project` ichidagi `<part mxFigure>` (`Part.figure_edges`): korxona eksport skripti 2.00 MX har kontur
     elementining kromkasini XNC koordinatalarida va EL havolasi bilan yozadi (v2); zaxira — `tools/bazis/` skripti (v1);
  2. avtomatik qoida (`.project` da egri / kesilgan qirra kromkasi yozilmaydi — 114 loyihada tekshirildi):
     - kesilgan bo'lak biror tomonni deyarli butunlay (≥ FULL_SIDE) olib tashlasa (yoy tepa, figurali yuqori qirra) —
       yangi qirra o'sha tomon kromkasini oladi (tomon yo'q bo'ldi, kromkasi figuraga o'tadi);
     - eski eksport (≤ 1.99) tutash tomonga «!СмЧт <material>» yozgan bo'lsa — shu kromka (figurali element kromkali belgisi);
     - aks holda (burchak kesigi, yumaloq burchak) — kesilgan bo'lak tekkan HAMMA tomonlarda bir xil kromka bo'lsa — shu kromka,
       bittasida bo'lmasa — kromkasiz (masalan orqa / ko'rinmas burchak);
     - detal ichidagi yopiq kesim (rakovina, teshik) — kromkasiz.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Optional

from ..models import OpType, Operation, Part, Project

FULL_SIDE = 0.95            # tomon «butunlay olib tashlangan» ulushi
ON_SIDE_TOL = 0.6           # nuqta tomon ustida deb hisoblanadigan masofa, mm
MIN_CUT_LEN = 1.0           # bundan qisqa yangi qirra e'tiborsiz, mm
OUTLINE_COVER = 0.90        # yopiq kontur detal tashqi konturi bo'lishi uchun gabaritning ulushi
OUTLINE_AREA = 0.5         # tomonga tekkan yopiq kontur shu ulushdan katta bo'lsa — detalning o'zi (tashqi kontur)
KEEP_MIN = 0.5              # ochiq kesim olib tashlaydigan bo'lak bundan katta bo'lmaydi (aks holda — kichik bo'lak)
THROUGH_TOL = 0.5          # chuqurlik ≥ qalinlik − THROUGH_TOL — teshib o'tadi
SMCHT = "!СмЧт"              # eski Bazis eksporti: «смотри чертёж» — figurali qirra kromkasi tutash tomonga yozilgan
_SIDES = ("top", "right", "bottom", "left")
_CACHE: dict[str, dict] = {}
_CACHE_MAX = 512


def _xops(project: Project, part: Part) -> list[Operation]:
    return [o for o in project.operations if o.type == OpType.XNC and o.xnc and o.id in (part.xnc_op_ids or [])]


def _has_through_mill(op: Operation) -> bool:
    from .render import _flatten
    return any(c.enabled and c.cmd in ("MillStart", "MillRect", "MillEllipse") for c in _flatten(op.xnc.program))


def _contours(project: Project, op: Operation) -> tuple[list[dict], float, float]:
    """Teshib o'tuvchi freza konturlari fizik (burishsiz) koordinatalarda: [{start, segs, C}], dx, dy."""
    from . import xnc as X
    x = op.xnc
    op2 = op if not x.rotation else op.model_copy(update={"xnc": x.model_copy(update={"rotation": 0})})
    prog = X.machine_program(op2, project)
    dx, dy = float(prog["size"]["length"]), float(prog["size"]["width"])
    th = float(x.thickness or 0.0)
    back = not bool(x.face_side)
    out: list[dict] = []
    cur: Optional[dict] = None

    def fx(px: float) -> float:
        return dx - px if back else px

    def close():
        nonlocal cur
        if cur is not None and cur["segs"] and not cur["pocket"] and cur["dp"] >= th - THROUGH_TOL:
            out.append(cur)
        cur = None
    for o in prog["ops"]:
        k = o.get("kind")
        if k == "mill_start":
            close()
            if o.get("ok", True) is False:
                continue
            c = int(o.get("correction") or 0)
            if back and c in (1, 2):
                c = 3 - c                              # akslantirish korreksiya tomonini almashtiradi
            cur = dict(start=(fx(o["x"]), o["y"]), segs=[], C=c, pocket=bool(o.get("pocket")),
                       dp=float(o.get("depth") or th))
        elif k == "mill_line" and cur is not None:
            cur["segs"].append(dict(type="line", x=fx(o["x"]), y=o["y"]))
            cur["dp"] = max(cur["dp"], float(o.get("depth") or 0.0))
        elif k == "mill_arc" and cur is not None:
            cw = bool(o.get("clockwise"))
            cur["segs"].append(dict(type="arc", x=fx(o["x"]), y=o["y"], cx=fx(o["cx"]), cy=o["cy"], r=float(o["radius"]),
                                    cw=(not cw) if back else cw, sweep=math.radians(abs(float(o.get("angle") or 0.0)))))
            cur["dp"] = max(cur["dp"], float(o.get("depth") or 0.0))
        else:
            close()
            if k in ("rect", "ellipse") and not o.get("pocket") and float(o.get("depth") or th) >= th - THROUGH_TOL:
                pts = []
                for s in o.get("path") or []:
                    if s.get("type") == "arc" and pts:
                        # yoy → nuqtalar (3° qadam)
                        a0 = math.atan2(pts[-1][1] - s["cy"], pts[-1][0] - s["cx"])
                        a1 = math.atan2(s["y"] - s["cy"], s["x"] - s["cx"])
                        sw = (a1 - a0) % (2 * math.pi) if s.get("clockwise") else -((a0 - a1) % (2 * math.pi))
                        r = s.get("radius") or math.dist(pts[-1], (s["cx"], s["cy"]))
                        n = max(2, int(abs(sw) / math.radians(3)) + 1)
                        pts += [(s["cx"] + r * math.cos(a0 + sw * i / n), s["cy"] + r * math.sin(a0 + sw * i / n))
                                for i in range(1, n + 1)]
                    else:
                        pts.append((s["x"], s["y"]))
                if len(pts) >= 3:
                    pts = [(fx(a), b) for a, b in pts]
                    out.append(dict(start=pts[0], segs=[dict(type="line", x=a, y=b) for a, b in pts[1:] + [pts[0]]], C=0,
                                    pocket=False, dp=th))
    close()
    return out, dx, dy


def _area(ring) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2


def _is_outline(ring, W: float, H: float) -> bool:
    """Yopiq kontur detalning TASHQI konturimi (kesilgandan keyin qoladigan qism — ichi saqlanadi) yoki ichki o'yiqmi
    (rakovina, oyna — ichi olib tashlanadi). Tashqi: gabarit ikkala o'q bo'yicha ≥ 90 %; yoki kontur zagotovka tomonlariga
    tegadi (ichki o'yiq tomonga tegmaydi) va zagotovka maydonining yarmidan ko'pini egallaydi (egri planka, figurali yon)."""
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    if (max(xs) - min(xs)) >= OUTLINE_COVER * W and (max(ys) - min(ys)) >= OUTLINE_COVER * H:
        return True
    cov = _side_cover(ring, W, H)
    touches = sum(1 for v in cov.values() if v > ON_SIDE_TOL * 2)
    return touches >= 1 and _area(ring) >= OUTLINE_AREA * W * H


def _plen(pts) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _side_of(p, W: float, H: float, tol: float = ON_SIDE_TOL) -> Optional[str]:
    d = {"top": abs(p[1]), "bottom": abs(H - p[1]), "left": abs(p[0]), "right": abs(W - p[0])}
    s = min(d, key=d.get)
    return s if d[s] <= tol else None


def _side_cover(poly, W: float, H: float) -> dict[str, float]:
    """Bo'lak chegarasining har tomonga tushgan uzunligi (mm)."""
    cov = {s: 0.0 for s in _SIDES}
    for a, b in zip(poly, poly[1:] + poly[:1]):
        sa, sb = _side_of(a, W, H), _side_of(b, W, H)
        if sa and sa == sb:
            cov[sa] += math.dist(a, b)
        elif sa and sb and sa != sb:
            # burchak orqali o'tgan kesma (ikki tomon uchi) — ikkalasiga bo'linadi
            for s in (sa, sb):
                cov[s] += math.dist(a, b) / 2
    return cov


def _r(v: float) -> float:
    return round(float(v), 1)


def _ring(pts) -> list[list[float]]:
    return [[_r(a), _r(b)] for a, b in pts]


SKIM_MM = 2.2               # to'g'ri tomondan shuncha ichkaridagi parallel qirra — tomonning o'zi (kromka qalinligi o'lchamga qo'shilgan)


def _tail_loop(pts: list, kinds: list[str]) -> Optional[tuple[list, list[str]]]:
    """Kirish yoyi va chiqish «dumi» bilan yozilgan yopiq kontur (to'liq oval stol, 2026-11-30): yo'l o'zining boshlang'ich
    nuqtalaridan birini qayta bosib o'tadi — o'sha halqa. Yo'q bo'lsa None."""
    n = len(pts)
    if n < 6 or math.dist(pts[0], pts[-1]) < 0.05:
        return None
    total = _plen(pts)
    done = 0.0
    for i in range(n - 4):
        if i and (done := done + math.dist(pts[i - 1], pts[i])) > 0.3 * total:
            return None                                    # kirish qismi uzun emas
        for k in range(n - 2, max(i + 2, n - 4), -1):      # oxirgi kesmalar: dum boshi
            if _dist_seg(pts[i], pts[k], pts[k + 1]) < 0.3:
                ring = list(pts[i:k + 1])
                if math.dist(ring[-1], pts[i]) >= 0.05:
                    return ring + [pts[i]], list(kinds[i:k]) + [kinds[k]]
                if len(ring) > 4:
                    return ring[:-1] + [pts[i]], list(kinds[i:k])
    return None


def _snap_skims(pts: list, kinds: list[str], edges: dict, W: float, H: float) -> list:
    """Bazis panelida kromka qalinligi o'lchamga qo'shilgan bo'lsa (ClipPanel = yo'q) kontur kromkali tomonlardan 1–2 mm ichkarida
    yuradi: shu to'g'ri qismlar tomonning o'ziga yopishtiriladi — aks holda tomon «kesilgan» sanalib, chekda to'g'ri kromka
    yo'qolar, o'rniga soxta figurali qirra chiqardi."""
    q = [list(p) for p in pts]
    for k, kd in enumerate(kinds):
        a, b = pts[k], pts[k + 1]
        if kd != "L" or math.dist(a, b) < 20:
            continue
        for s, ax, v in (("top", 1, 0.0), ("bottom", 1, H), ("left", 0, 0.0), ("right", 0, W)):
            if s in edges and abs(a[ax] - v) <= SKIM_MM and abs(b[ax] - v) <= SKIM_MM:
                q[k][ax] = q[k + 1][ax] = v
    if math.dist(pts[0], pts[-1]) < 0.05 and q[0] != q[-1]:      # yopiq kontur yopiqligicha qolsin
        ends = [z for z, o in ((q[0], pts[0]), (q[-1], pts[-1])) if tuple(z) != tuple(o)]
        if ends:
            q[0] = q[-1] = ends[0]
    return [tuple(p) for p in q]


def _covered(poly, removed: list) -> float:
    """Yangi bo'lakning allaqachon olib tashlangan ulushi (0…1). Bazisda bir kesik ikki yo'l bilan berilishi mumkin (qiya propil +
    kontur, 1240 «planka», 2026-11-30): shtrix `evenodd` — ustma-ust halqa shtrixni o'chirib yuborardi, kromka ikki marta sanalardi."""
    if not removed:
        return 0.0
    from . import xnc as X
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    n = hit = 0
    for i in range(16):
        for j in range(16):
            q = (x0 + w * (i + 0.5) / 16, y0 + h * (j + 0.5) / 16)
            if X._in_poly(q, poly):
                n += 1
                hit += sum(X._in_poly(q, [tuple(p) for p in r]) for r in removed) % 2
    return hit / n if n else 0.0


DUP_COVER = 0.95            # bo'lakning shuncha qismi allaqachon kesilgan bo'lsa — takror kesik


def _auto_edge(cov: dict[str, float], W: float, H: float, edges: dict) -> tuple[Optional[str], str]:
    """(tomon | None, qoida) — yangi qirra qaysi tomon kromkasini oladi."""
    full = {"top": W, "bottom": W, "left": H, "right": H}
    gone = [s for s in _SIDES if full[s] > 0 and cov[s] >= FULL_SIDE * full[s]]
    if gone:
        with_edge = [s for s in gone if s in edges]
        return (with_edge[0], "side") if with_edge else (None, "side")
    touched = [s for s in _SIDES if cov[s] > ON_SIDE_TOL * 2]
    if not touched:
        return None, "inner"
    # Bitta tomon ichidagi o'yiq (U-o'yiq, kabel / quvur kesigi): korxonada kromkalanmaydi (foydalanuvchi, 2026-11-22)
    if len(touched) == 1:
        return None, "notch"
    # Eski Bazis eksporti (≤ 1.99) figurali element kromkasini tutash tomonga «!СмЧт <material>» bilan yozadi —
    # bu aynan shu kesim kromkali ekanining belgisi
    smcht = [s for s in touched if s in edges and str(edges[s].get("name") or "").startswith(SMCHT)]
    if smcht:
        return smcht[0], "smcht"
    refs = {edges[s]["op_id"] if s in edges else None for s in touched}
    if None in refs or len(refs) != 1:
        return None, "corner"
    return touched[0], "corner"


def _split_runs(ring, W: float, H: float, kinds: list[str]) -> list[tuple[list, list[str]]]:
    """Yopiq tashqi kontur → detal ichidan o'tgan bo'laklari (to'rtburchak tomonlari ustidagi qismlari tashlanadi).
    `kinds[k]` — ring[k] → ring[k+1] kesmasi turi (L — to'g'ri, A — yoy); natija: (nuqtalar, kesma turlari)."""
    n = len(ring)
    on = [_side_of(p, W, H) is not None for p in ring]
    if all(not v for v in on):
        return [(list(ring) + [ring[0]], list(kinds))]
    k0 = next(i for i in range(n) if on[i])
    runs, cur, ck = [], [ring[k0]], []
    for t in range(1, n + 1):
        p = ring[(k0 + t) % n]
        q_on = on[(k0 + t) % n]
        kd = kinds[(k0 + t - 1) % n]
        prev = cur[-1]
        mid = ((prev[0] + p[0]) / 2, (prev[1] + p[1]) / 2)
        if q_on and _side_of(mid, W, H) is not None:
            if len(cur) >= 2:
                runs.append((cur, ck))
            cur, ck = [p], []
        else:
            cur.append(p)
            ck.append(kd)
            if q_on:
                runs.append((cur, ck))
                cur, ck = [p], []
    return [(r, k) for r, k in runs if len(r) >= 2 and _plen(r) >= MIN_CUT_LEN]


def _piece_for_run(run, W: float, H: float):
    """Tashqi konturning ichki bo'lagi (ikki uchi tomonlarda) ajratadigan KICHIK bo'lak."""
    from . import xnc as X
    a, b = run[0], run[-1]
    # uchlarni biroz tashqariga cho'zamiz — `_cutoff_polygon` yo'l detaldan kirib-chiqishini kutadi
    def ext(p, q):
        dx, dy = p[0] - q[0], p[1] - q[1]
        ln = math.hypot(dx, dy) or 1.0
        return (p[0] + dx / ln * 2, p[1] + dy / ln * 2)
    pts = [ext(a, run[1])] + list(run) + [ext(b, run[-2])]
    return X._cutoff_polygon(pts[0], [dict(type="line", x=x, y=y) for x, y in pts[1:]], W, H, 0)


def compute(project: Project, part: Part) -> Optional[dict]:
    """Detal figurasi yoki None (teshib o'tuvchi freza yo'q — oddiy to'rtburchak)."""
    xops = [o for o in _xops(project, part) if _has_through_mill(o)]
    if not xops:
        return None
    from .render import part_edges
    edges = {s: dict(e) for s, e in part_edges(part, project).items()}
    for s in edges:
        edges[s]["op_id"] = getattr(part, f"edge_{s}").op_id
    key = hashlib.sha1(json.dumps([[o.xnc.model_dump(mode="json") for o in xops], sorted((s, e["op_id"]) for s, e in edges.items()),
                                   [getattr(part, "figure_edges", None)]], sort_keys=True, default=str).encode()).hexdigest()
    hit = _CACHE.get(key)
    if hit is not None:
        return json.loads(json.dumps(hit))
    from . import xnc as X
    removed: list[list[list[float]]] = []
    cuts: list[dict] = []
    W = H = 0.0
    for op in xops:
        try:
            conts, W, H = _contours(project, op)
        except Exception:  # noqa: BLE001 — buzuq dastur: figura yo'q (XNC tekshiruvi xatoni o'zi ko'rsatadi)
            continue
        for c in conts:
            pts, kinds = _sample_k(c["start"], c["segs"])
            if len(pts) < 2:
                continue
            if len(pts) == 2:                     # bitta to'g'ri kesma (qiya burchak) — `_cutoff_polygon` dagi kabi o'rta nuqta
                pts = [pts[0], ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2), pts[1]]
                kinds = ["L", "L"]
            # faqat yo'l boshi / oxiri detal ICHIDA qolsa (ochiq kesim sifatida hisoblab bo'lmaydi)
            loop = _tail_loop(pts, kinds) if X._inside_rect(pts[0], W, H) or X._inside_rect(pts[-1], W, H) else None
            if loop:
                pts, kinds = loop
            snap = _snap_skims(pts, kinds, edges, W, H)
            segs = c["segs"] if snap == [tuple(p) for p in pts] and not loop else                 [dict(type="line", x=x, y=y) for x, y in snap[1:]]
            start = c["start"] if segs is c["segs"] else snap[0]
            pts = snap
            closed = math.dist(pts[0], pts[-1]) < 0.05
            inside = [X._inside_rect(p, W, H) for p in pts]
            if closed and all(inside) or closed and all(_side_of(p, W, H) is not None or ins for p, ins in zip(pts, inside)):
                ring = pts[:-1]
                xs, ys = [p[0] for p in ring], [p[1] for p in ring]
                outline = _is_outline(ring, W, H)
                if outline:
                    removed.append(_ring([(0, 0), (W, 0), (W, H), (0, H)]))
                    removed.append(_ring(ring))
                    for run, rk in _split_runs(ring, W, H, kinds):
                        piece = _piece_for_run(run, W, H)
                        cov = _side_cover(piece, W, H) if piece else {s: 0.0 for s in _SIDES}
                        side, rule = _auto_edge(cov, W, H, edges)
                        cuts.append(_cut(run, side, rule, edges, rk))
                else:
                    removed.append(_ring(ring))
                    cuts.append(_cut(list(ring) + [ring[0]], None, "inner", edges, kinds))
                continue
            split = X._split_cutoffs(pts, W, H, c["C"])
            if split:                             # bitta yo'l bir necha bo'lak kesadi (har biri — alohida shtrix va qirra)
                for run, idx, poly in split:
                    if _covered(poly, removed) >= DUP_COVER:
                        continue
                    removed.append(_ring(poly))
                    side, rule = _auto_edge(_side_cover(poly, W, H), W, H, edges)
                    cuts.append(_cut(run, side, rule, edges, [kinds[k] for k in idx]))
                continue
            poly = X._cutoff_polygon(start, segs, W, H, c["C"])
            if not poly or not any(inside):
                continue
            if c["C"] in (1, 2) and X._poly_area(poly) > KEEP_MIN * W * H:
                # korreksiya tomoni zagotovkaning katta qismini «kesadi» — Bazis yo'nalishni teskari yozgan (egri planka,
                # 1050 Kubo «01_008 planka», 2026-11-24): 114 loyihadagi 597 kesimdan faqat shu; detal — katta bo'lak
                poly = X._cutoff_polygon(start, segs, W, H, 0) or poly
            if _covered(poly, removed) >= DUP_COVER:
                continue
            removed.append(_ring(poly))
            i = inside.index(True)
            j = len(inside) - 1 - inside[::-1].index(True)
            run = [poly[0], *pts[i:j + 1], poly[len(pts[i:j + 1]) + 1]]
            rk = [kinds[max(i - 1, 0)]] + kinds[i:j] + [kinds[min(j, len(kinds) - 1)]]
            cov = _side_cover(poly, W, H)
            side, rule = _auto_edge(cov, W, H, edges)
            cuts.append(_cut(run, side, rule, edges, rk))
    cuts = [c for c in cuts if c["length"] >= MIN_CUT_LEN]
    if not removed:
        return None
    el_ops = {o.id: o for o in project.operations if o.type == OpType.EL}
    cuts = _shape_split(_apply_bazis(part, cuts, edges, el_ops))
    res = dict(size=[_r(W), _r(H)], removed=removed, cuts=cuts,
               edge_mm=round(sum(c["length"] for c in cuts if c.get("edge")), 1))
    if len(_CACHE) > _CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = res
    return json.loads(json.dumps(res))


def _sample_k(start, segs: list[dict]) -> tuple[list[tuple[float, float]], list[str]]:
    """Kontur → siniq chiziq va har kesma turi: L — to'g'ri chiziq, A — yoy bo'lagi (`xnc._sample` bilan bir xil nuqtalar)."""
    from . import xnc as X
    pts = [tuple(start)]
    kinds: list[str] = []
    for sg in segs:
        if sg["type"] == "arc":
            n = max(2, int(abs(sg["sweep"]) / math.radians(3)) + 1)
            p0 = pts[-1]
            pts.extend(X._seg_at(p0, sg, k / n) for k in range(1, n + 1))
            kinds += ["A"] * n
        else:
            pts.append((sg["x"], sg["y"]))
            kinds.append("L")
    return pts, kinds


STRAIGHT_TURN_DEG = 1.0     # to'g'ri qirra ichida yo'nalish shundan ko'p o'zgarsa — burchak: alohida to'g'ri qirra


def _shape_split(cuts: list[dict]) -> list[dict]:
    """Yangi qirralar shakl bo'yicha: `shape = line` — bitta to'g'ri chiziq (oddiy KROMKA posti), `curve` — yoy / egri
    (OVAL posti; korxona qoidasi 2026-11-22: figurali kromka har doim OVAL, faqat to'g'ri chiziqli qirra — oddiy KROMKA)."""
    out: list[dict] = []
    for c in cuts:
        p = c["path"]
        k = c.pop("segk", None) or (["L"] if len(p) == 2 else ["A"] * (len(p) - 1))
        groups: list[tuple[str, list]] = []
        for idx in range(len(p) - 1):
            kd = k[idx] if idx < len(k) else k[-1]
            a, b = p[idx], p[idx + 1]
            if groups and groups[-1][0] == kd:
                if kd == "L":
                    pa = groups[-1][1][-2]
                    t1 = math.atan2(a[1] - pa[1], a[0] - pa[0])
                    t2 = math.atan2(b[1] - a[1], b[0] - a[0])
                    turn = abs((t2 - t1 + math.pi) % (2 * math.pi) - math.pi)
                    if math.degrees(turn) > STRAIGHT_TURN_DEG:
                        groups.append((kd, [a, b]))
                        continue
                groups[-1][1].append(b)
            else:
                groups.append((kd, [a, b]))
        for kd, pts in groups:
            ln = round(_plen(pts), 1)
            if ln < 0.05:
                continue
            out.append(dict(c, path=[list(q) for q in pts], length=ln, shape="line" if kd == "L" else "curve"))
    return out


def _cut(run, side: Optional[str], rule: str, edges: dict, kinds: Optional[list[str]] = None) -> dict:
    e = edges.get(side) if side else None
    return dict(path=_ring(run), length=round(_plen(run), 1), rule=rule, source="auto", segk=list(kinds or []),
                edge=(dict(op_id=e["op_id"], side=side, symbol=e["symbol"], name=e["name"], color=e["color"]) if e else None))


BAZIS_MATCH_MM = 2.0        # yangi qirra bo'lagi Bazis kesmasidan shu masofada bo'lsa — o'sha kesma kromkasi


def _bazis_edge(s: dict, project_edges: dict, el_ops: Optional[dict] = None) -> Optional[dict]:
    op_id = s.get("op_id")
    if op_id and op_id in project_edges:
        sd, e = project_edges[op_id]
        return dict(op_id=op_id, side=sd, symbol=e["symbol"], name=e["name"], color=e["color"])
    op = (el_ops or {}).get(op_id) if op_id else None
    if op is not None:
        # EL operatsiyasi bor, lekin detalning to'g'ri tomonlarida ishlatilmagan (faqat figurali qirrada) — o'z belgisi bilan
        el = op.el
        return dict(op_id=op_id, side=None, symbol=((el.symbol if el else "") or "?"), name=op.name,
                    color=((el.color if el else "") or "#000"))
    if op_id or s.get("name") or s.get("symbol"):
        # kromka bor, EL operatsiyasi detal tomonlarida yo'q — belgisi/nomi bilan; op_id bo'lsa metraji hisobga kiradi
        return dict(op_id=op_id, side=None, symbol=s.get("symbol") or "?", name=s.get("name") or "", color="#000")
    return None


def _edge_key(e: Optional[dict]):
    return None if not e else (e.get("op_id"), e.get("symbol"), e.get("name"))


def _apply_bazis(part: Part, cuts: list[dict], edges: dict, el_ops: Optional[dict] = None) -> list[dict]:
    """Bazis yozgan kontur kromkalari (`Part.figure_edges`: [{x1, y1, x2, y2, op_id|None, name, symbol}]) — yangi qirralarga
    geometrik moslash. Har yangi qirra kesmalarga bo'linadi: har kesma o'rtasiga eng yaqin (≤ BAZIS_MATCH_MM) Bazis kesmasi
    uning kromkasini beradi; bir xil kromkali ketma-ket bo'laklar bitta qirraga birlashadi (bitta kesimda kromkali va
    kromkasiz qism bo'lishi mumkin — masalan U-o'yiqning tubi). Mos kelmagan bo'lak — avtomatik qoida natijasi qoladi."""
    src = getattr(part, "figure_edges", None) or []
    if not src:
        return cuts
    project_edges = {e["op_id"]: (s, e) for s, e in edges.items()}
    out: list[dict] = []
    for c in cuts:
        p = c["path"]
        ck = c.get("segk") or []
        pieces: list[tuple[list, Optional[dict], bool, list]] = []    # (nuqtalar, kromka, bazis-mos, kesma turlari)
        for si, (a, b) in enumerate(zip(p, p[1:])):
            kd = ck[si] if si < len(ck) else "L"
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            best, bd = None, BAZIS_MATCH_MM
            for s in src:
                d = _dist_seg(mid, (s["x1"], s["y1"]), (s["x2"], s["y2"]))
                if d <= bd:
                    best, bd = s, d
            if best is None:
                e, hit = c.get("edge"), False
            else:
                e, hit = _bazis_edge(best, project_edges, el_ops), True
            if pieces and pieces[-1][2] == hit and _edge_key(pieces[-1][1]) == _edge_key(e):
                pieces[-1][0].append(b)
                pieces[-1][3].append(kd)
            else:
                pieces.append(([a, b], e, hit, [kd]))
        for pts, e, hit, kk in pieces:
            ln = round(_plen(pts), 1)
            if ln < 0.05:
                continue
            nc = dict(c, path=[list(q) for q in pts], length=ln, edge=e, segk=kk)
            if hit:
                nc["source"], nc["rule"] = "bazis", "bazis"
            out.append(nc)
    return out


def _arc_pts(p1, p2, c, mid=None, ccw: Optional[bool] = None, sag: float = 0.1) -> list[tuple[float, float]]:
    """Yoy nuqtalari: markaz `c`, uchlar p1→p2; yo'nalish o'rta nuqtadan (`mid`) yoki `ccw` (burchak o'sadi) dan.
    Qadam — vatar egilishi ≤ `sag` mm."""
    r = math.dist(p1, c)
    if r <= 1e-9:
        return [tuple(p1), tuple(p2)]
    a0 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    a1 = math.atan2(p2[1] - c[1], p2[0] - c[0])
    up = (a1 - a0) % (2 * math.pi) or 2 * math.pi          # burchak o'sib boradigan yo'l
    dn = -((a0 - a1) % (2 * math.pi) or 2 * math.pi)
    if mid is not None:
        am = math.atan2(mid[1] - c[1], mid[0] - c[0])
        sw = up if (am - a0) % (2 * math.pi) < up else dn
    else:
        sw = up if (ccw is None or ccw) else dn
    step = 2 * math.acos(max(-1.0, min(1.0, 1 - sag / r))) if r > sag else math.pi / 2
    n = max(2, int(abs(sw) / max(step, 1e-3)) + 1)
    return [(c[0] + r * math.cos(a0 + sw * i / n), c[1] + r * math.sin(a0 + sw * i / n)) for i in range(n + 1)]


def bazis_edges(raw: str, L: float, W: float, side_ops: dict[str, Optional[str]], el_ops: list[Operation],
                ref_ops: Optional[dict[str, Operation]] = None) -> list[dict]:
    """Bazis `<part mxFigure="…">` atributi → `Part.figure_edges`. Ikki manba:

    v2 (`"frame": "xnc"`) — Bazis eksport skriptining o'zi (GibLabExport 2.00 MX): kontur elementlari XNC dasturi
    koordinatalarida (x o'ngga, y pastga, zagotovkaning chap-yuqori burchagidan) — figura hisobi bilan bir xil, o'zgartirilmaydi;
    `el` — `.project` dagi EL operatsiya havolasi (`@operation#N`, `ref_ops` orqali), `mat` / `sign` — kromka nomi / belgisi;
    yoyda `cx, cy` va o'rta nuqta `mx, my` (yoki `dir`: true — burchak o'sadi).

    v1 — alohida skript (`tools/bazis/mx_figura_kromka.js`): Bazis panelining o'z koordinatalarida; o'qlar mosligi
    noma'lum — 8 ta yo'nalishdan (almashtirish × X/Y ko'zgu) 4 tomon kromkasiga (elt/elb/ell/elr) eng mosi tanlanadi.
    Xato / bo'sh — []."""
    try:
        d = json.loads(raw, strict=False)               # material nomidagi boshqaruv belgilari (Bazis: nom + CR + kod)
        segs = d.get("segs") or []
    except (ValueError, AttributeError):
        return []
    if not segs or L <= 0 or W <= 0:
        return []
    if d.get("frame") == "xnc":
        return _bazis_edges_xnc(segs, el_ops, ref_ops or {})
    by_name = {(o.name or "").strip().lower(): o.id for o in el_ops if o.name}
    by_sym = {(o.el.symbol or "").strip(): o.id for o in el_ops if o.el and o.el.symbol}
    lines: list[tuple[float, float, float, float, Optional[str], str, str]] = []
    for s in segs:
        try:
            x1, y1, x2, y2 = (float(s[k]) for k in ("x1", "y1", "x2", "y2"))
        except (KeyError, TypeError, ValueError):
            continue
        mat = str(s.get("mat") or "").strip()
        sign = str(s.get("sign") or "").strip()
        op_id = (by_name.get(mat.lower()) or by_sym.get(sign)) if (mat or sign) else None
        has = bool(mat or sign)
        tag = ("E" if has else "")
        if "cx" in s and "cy" in s:
            cx, cy = float(s["cx"]), float(s["cy"])
            r = math.dist((x1, y1), (cx, cy))
            a0, a1 = math.atan2(y1 - cy, x1 - cx), math.atan2(y2 - cy, x2 - cx)
            sw = (a1 - a0) % (2 * math.pi) if s.get("ccw", True) else -((a0 - a1) % (2 * math.pi))
            n = max(2, int(abs(sw) / math.radians(5)) + 1)
            pts = [(cx + r * math.cos(a0 + sw * i / n), cy + r * math.sin(a0 + sw * i / n)) for i in range(n + 1)]
            for a, b in zip(pts, pts[1:]):
                lines.append((a[0], a[1], b[0], b[1], op_id, mat, sign + tag))
        else:
            lines.append((x1, y1, x2, y2, op_id, mat, sign + tag))
    if not lines:
        return []
    xs = [v for ln in lines for v in (ln[0], ln[2])]
    ys = [v for ln in lines for v in (ln[1], ln[3])]
    x0, y0, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    best, best_score = None, -1e9
    for swap in (False, True):
        sw_, sh_ = (bh, bw) if swap else (bw, bh)
        if abs(sw_ - L) > max(2.0, 0.02 * L) or abs(sh_ - W) > max(2.0, 0.02 * W):
            continue
        for fx in (False, True):
            for fy in (False, True):
                def tr(x, y, swap=swap, fx=fx, fy=fy):
                    u, v = x - x0, y - y0
                    if swap:
                        u, v = v, u
                    return (L - u if fx else u), (W - v if fy else v)
                cand = []
                for x1, y1, x2, y2, op_id, mat, sg in lines:
                    a, b = tr(x1, y1), tr(x2, y2)
                    cand.append(dict(x1=round(a[0], 2), y1=round(a[1], 2), x2=round(b[0], 2), y2=round(b[1], 2),
                                     op_id=op_id, name=mat, symbol=sg.rstrip("E"), edge=sg.endswith("E")))
                score = 0.0
                for c in cand:
                    m = ((c["x1"] + c["x2"]) / 2, (c["y1"] + c["y2"]) / 2)
                    sa, sb = _side_of((c["x1"], c["y1"]), L, W, 2.5), _side_of((c["x2"], c["y2"]), L, W, 2.5)
                    side = _side_of(m, L, W, 2.5) if sa is not None and sa == sb else None
                    if side is None:
                        continue
                    ln = math.dist((c["x1"], c["y1"]), (c["x2"], c["y2"]))
                    score += ln if bool(side_ops.get(side)) == c["edge"] else -ln
                if score > best_score:
                    best, best_score = cand, score
    if best is None:
        return []
    return [dict(x1=c["x1"], y1=c["y1"], x2=c["x2"], y2=c["y2"], op_id=c["op_id"] if c["edge"] else None,
                 name=c["name"], symbol=c["symbol"]) for c in best]


def _bazis_edges_xnc(segs: list, el_ops: list[Operation], ref_ops: dict[str, Operation]) -> list[dict]:
    """mxFigure v2: XNC koordinatalaridagi kontur elementlari → kesmalar (yoylar ≤ 0.1 mm vatar bilan)."""
    by_name = {(o.name or "").strip().lower(): o for o in el_ops if o.name}
    out: list[dict] = []
    for s in segs:
        try:
            p1 = (float(s["x1"]), float(s["y1"]))
            p2 = (float(s["x2"]), float(s["y2"]))
        except (KeyError, TypeError, ValueError):
            continue
        mat = str(s.get("mat") or "").strip()
        sign = str(s.get("sign") or "").strip()
        ref = str(s.get("el") or "").strip()
        op = ref_ops.get(ref) if ref else None
        if mat:
            # boshqa dasturdan o'tgan faylda EL raqamlari o'zgaradi (Bazis #1 → #11) — nom ustun; Bazis nomi «nom\rkod»
            named = by_name.get(mat.lower()) or by_name.get(mat.splitlines()[0].strip().lower())
            if named is not None and (op is None or (op.name or "").strip().lower() != (named.name or "").strip().lower()):
                op = named
        has = bool(ref or mat)
        sym = sign or ((op.el.symbol if op is not None and op.el else "") or "")
        name = (op.name if op is not None else "") or mat
        if op is None and not mat:
            has = False
        if "cx" in s and "cy" in s:
            try:
                c = (float(s["cx"]), float(s["cy"]))
                mid = (float(s["mx"]), float(s["my"])) if "mx" in s and "my" in s else None
            except (TypeError, ValueError):
                continue
            pts = _arc_pts(p1, p2, c, mid=mid, ccw=bool(s.get("dir", True)))
        else:
            pts = [p1, p2]
        for a, b in zip(pts, pts[1:]):
            out.append(dict(x1=round(a[0], 3), y1=round(a[1], 3), x2=round(b[0], 3), y2=round(b[1], 3),
                            op_id=(op.id if op is not None else None) if has else None,
                            name=name if has else "", symbol=sym if has else "", **({"arc": True} if len(pts) > 2 else {})))
    return out


def side_segment(src: list[dict], side: str, W: float, H: float) -> Optional[dict]:
    """Bazis konturining shu TO'G'RI tomon ustidagi eng uzun kromkali kesmasi (yo'q — None)."""
    f = {"top": lambda x, y: y, "bottom": lambda x, y: H - y, "left": lambda x, y: x, "right": lambda x, y: W - x}[side]
    best, bl = None, 20.0
    for s in src:
        if not s.get("arc") and abs(f(s["x1"], s["y1"])) <= SKIM_MM and abs(f(s["x2"], s["y2"])) <= SKIM_MM and (s.get("op_id") or s.get("edge")):
            ln = math.dist((s["x1"], s["y1"]), (s["x2"], s["y2"]))
            if ln > bl:
                best, bl = s, ln
    return best


NOTE_MARK = "[mx2|"


def note_to_attr(comment: str) -> Optional[str]:
    """XNC dasturi izohidagi ixcham kontur (`… [mx2|L|W|nom^belgi;…|x1,y1,x2,y2,m[,cx,cy,mx,my | ,cx,cy,d0/d1]~…]`) → `mxFigure` JSON.
    Bazis skripti (2026-11-30) shu izohni ham yozadi: boshqa kroy dasturlari noma'lum `mxFigure` atributini tashlab yuborishi mumkin,
    XNC dasturi izohlarini esa saqlaydi. m — kromka raqami (1 dan), 0 — kromkasiz."""
    i = (comment or "").find(NOTE_MARK)
    j = comment.rfind("]") if i >= 0 else -1
    if i < 0 or j < i:
        return None
    try:
        L, W, mats, body = comment[i + len(NOTE_MARK):j].split("|", 3)
        names = [m.split("^") for m in mats.split(";")] if mats else []
        segs = []
        for t in body.split("~"):
            f = t.split(",")
            s: dict = {k: float(v) for k, v in zip(("x1", "y1", "x2", "y2"), f[:4], strict=True)}
            m = int(f[4])
            s["el"] = ""
            if m > 0:
                s["mat"], s["sign"] = names[m - 1][0], (names[m - 1][1] if len(names[m - 1]) > 1 else "")
            if len(f) >= 8:
                s["cx"], s["cy"] = float(f[5]), float(f[6])
                if f[7].startswith("d"):
                    s["dir"] = f[7] == "d1"
                else:
                    s["mx"], s["my"] = float(f[7]), float(f[8])
            segs.append(s)
        return json.dumps(dict(v=2, frame="xnc", l=float(L), w=float(W), segs=segs), ensure_ascii=False)
    except (ValueError, IndexError):
        return None


def to_attr(part: Part, refs: dict[str, str], names: dict[str, str], symbols: dict[str, str]) -> Optional[str]:
    """`Part.figure_edges` → `<part mxFigure>` (v2, XNC koordinatalari) — `.project` eksportida figurali kromka yo'qolmasin
    (2026-11-30: eksport yozmasdi, qayta import qilingan detal cheki taxminiy qoida bilan chiqardi)."""
    src = getattr(part, "figure_edges", None) or []
    if not src:
        return None
    segs = []
    for s in src:
        d = {k: round(float(s[k]), 3) for k in ("x1", "y1", "x2", "y2")}
        oid = s.get("op_id")
        d["el"] = refs.get(oid, "") if oid else ""
        mat = names.get(oid, "") if oid else ""
        mat = mat or s.get("name") or ""
        if d["el"] or mat:
            d["mat"], d["sign"] = mat, (symbols.get(oid, "") if oid else "") or s.get("symbol") or ""
        segs.append(d)
    return json.dumps(dict(v=2, frame="xnc", l=part.length, w=part.width, segs=segs), ensure_ascii=False, separators=(",", ":"))


def _dist_seg(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def edge_mm_by_op(project: Project, part: Part) -> dict[str, float]:
    """Figuradagi kromkali yangi qirralar uzunligi (mm, 1 dona detal uchun) — EL operatsiyasi bo'yicha."""
    f = compute(project, part)
    out: dict[str, float] = {}
    for c in (f or {}).get("cuts", []):
        e = c.get("edge")
        if e and e.get("op_id"):
            out[e["op_id"]] = out.get(e["op_id"], 0.0) + c["length"]
    return out
