"""KDT — korxonada stanokda HOZIR ishlayotgan fayllar (2026-10-26): arra `kdt_presize_xml` (v2) va prisadka `kdt_panel`
(`KDTPanelFormat`). Qoidalar korxonaning 10 buyurtmasidagi real fayllardan olingan (solishtiruv vositasi —
`tools/bench/pp_kdt_real.py`, korxona fayllari repoga kirmaydi); bu yerda — sun'iy ish bilan."""
from __future__ import annotations

import io
import re
import zipfile

from app.models import EdgeRef, ELParams, Operation, OpType, Part, Product, Project, XNCParams, XncCommand
from app.services import ppfmt
from test_ppfmt_saw_giben import _job, _map, _run, _strip_doc, _unzip


def c(kind, **p):
    return XncCommand(cmd=kind, params=p)


# ---------------------------------------------------------------- arra (v2)

def test_kdt_xml_v2_layout_and_print_codes():
    job = _job([_map([_strip_doc()])])
    job.project_name = "9001 Акрил"
    name, data = _run("kdt_presize_xml", job)
    inner = dict(_unzip(data))
    xml_name = next(n for n in inner if n.endswith(".xml"))
    folder = xml_name.split("/")[0]
    assert xml_name == f"{folder}/{folder}.xml" and folder.startswith("9001 Akril ")      # lotin, probellar saqlanadi
    txt = inner[xml_name].decode("utf-8")
    assert "\n" not in txt and txt.startswith('<?xml version="1.0" encoding="UTF-8"?><project><panel1 code=')
    # atributlar alifbo tartibida, bo'sh tugun — `/>`
    for tag in re.findall(r"<(?:panel\d+|no\.\d+|part) [^>]*>", txt):
        keys = re.findall(r' (\w+)="', tag)
        assert keys == sorted(keys), tag
    assert re.search(r'<no\.\d+ [^>]*/>', txt)
    # print_code: detalning operatsiyadagi tartib raqami, qoldiq — O1
    assert re.search(r'code="2" cut="600" id="\d+" print_code="2" type="1"', txt)
    assert 'print_code="O1" type="3"' in txt
    # 3-qatlam konteyneri: siljish = (torsovka + propil) / 2, bola shuncha suriladi
    m = re.search(r'<no\.\d+ id="\d+" l="(\d+)" layer="3" trim="2.5" w="400" x="1011" y="5">', txt)
    assert m and re.search(r'layer="4" trim="0" w="600" x="1011" y="7.5"', txt)
    # etiketkalar: har detal va qoldiq — 640×480 PNG
    for n in (f"{folder}/1.emf", f"{folder}/2.emf", f"{folder}/O1.emf"):
        png = inner[n]
        assert png[:4] == b"\x89PNG" and png[16:24] == (640).to_bytes(4, "big") + (480).to_bytes(4, "big")


def test_kdt_xml_v2_texture_attr_only_on_grain_parts():
    """Teksturali detalda `<part ... texture="1">` — KDT uni o'qib (`TargetBoard.texture`) kesish xaritasida detal ustiga
    punktir chizadi; teksturasiz detal va qoldiq o'zgarmaydi. `kdt_texture=0` — atribut umuman yozilmaydi."""
    job = _job([_map([_strip_doc()])])
    for p in job.parts:
        p.grain = p.uid == 2
    txt = next(d for n, d in _unzip(_run("kdt_presize_xml", job)[1]) if n.endswith(".xml")).decode()
    tagged = re.findall(r'<part [^>]*texture="1"[^>]*/>', txt)
    assert tagged and all('code="2"' in t and 'type="1"' in t for t in tagged)
    assert not re.search(r'<part [^>]*code="1"[^>]*texture=', txt)
    keys = re.findall(r' (\w+)="', tagged[0])
    assert keys == sorted(keys)                                    # alifbo tartibi saqlanadi
    job.params["kdt_texture"] = "0"
    txt0 = next(d for n, d in _unzip(_run("kdt_presize_xml", job)[1]) if n.endswith(".xml")).decode()
    assert "texture=" not in txt0

def test_kdt_xml_v2_children_in_map_order_and_inner_remnant():
    """Bo'laklar — kartadagi joylashuv tartibida (real fayllardan tiklangan 32 kroyning hammasida); polosa oxiridagi деловой
    qoldiq ham `type="3"` bilan yoziladi va etiketkasi chiqadi."""
    from app.services.ppfmt import SawNode
    strip = SawNode(x=5, y=5, l=377, w=1820, kind="C", axis="y", children=[
        SawNode(x=5, y=5, l=377, w=686, kind="P", uid=1),
        SawNode(x=5, y=694, l=377, w=80, kind="C", axis="x", children=[SawNode(x=5, y=694, l=348, w=80, kind="P", uid=2)]),
        SawNode(x=5, y=777, l=377, w=450, kind="C", axis="x", children=[SawNode(x=5, y=777, l=347, w=450, kind="P", uid=2)]),
        SawNode(x=5, y=1230, l=377, w=595, kind="W", rem=1)])
    inner = dict(_unzip(_run("kdt_presize_xml", _job([_map([strip], rem=False)]))[1]))
    xml = next(d for n, d in inner.items() if n.endswith(".xml")).decode()
    no2 = re.search(r'<no\.\d+ [^>]*layer="2"[^>]*>(.*?)</no', xml).group(1)
    assert [int(x) for x in re.findall(r'cut="(\d+)"', no2)] == [686, 80, 450, 595]
    assert 'cut="595" id="' in no2 and 'print_code="O1" type="3"' in no2
    assert '<part code="O1" l="377" ' in xml and any(n.endswith("/O1.emf") for n in inner)


# ---------------------------------------------------------------- arra (v2): `mebelix_*` atributlari

def _cs(name, parts, **sheet):
    from app.models import CSCutParams, CSMaterialParams, StockSheet
    return Operation(type=OpType.CS, name=name, code=name[:4], cs_material=CSMaterialParams(thickness=16),
                     cs_cut=CSCutParams(kerf=3, trim_length=2, trim_width=2, pack_height=40),
                     sheets=[StockSheet(length=2750, width=1830, qty=10000, **sheet)], parts=parts)


def _mx_project():
    """Ikki CS operatsiya (MES `label_num` 2-operatsiyada siljiydi), MES buyurtma raqami, nostandart («#») detal."""
    from app.services.calc import run_cutting
    prod = Product(name="Shkaf", code="01")
    p1 = [Part(uid=i, name=f"01_{i:03d}", code=f"01_{i:03d}", length=700, width=300 + 10 * i, qty=2, product_id=prod.id)
          for i in range(1, 4)]
    p2 = [Part(uid=11, name="02_001 eshik", code="02_001", length=900, width=400, qty=1, product_id=prod.id),
          Part(uid=12, name="02_002 polka #", code="02_002", length=500, width=350, qty=2, product_id=prod.id)]
    op1, op2 = _cs("LDSP OQ", p1), _cs("MDF KUL", p2)
    pr = Project(name="9002 sinov", products=[prod], operations=[op1, op2], mes_order_ref="B-2026-047")
    for o in (op1, op2):
        run_cutting(pr, o, quality="fast")
        assert o.result and o.result.maps
    return pr, op1, op2


def _xml(pr, op, **params):
    from app.services.ppfmt.saw_kdt_xml import xml_text
    job = ppfmt.saw_job(pr, op)
    job.params.update(params)
    return xml_text(job, v2=True)


def _mes_label_nums(pr) -> dict[int, int]:
    """MES parseri (`giblab/parser.py` — fayl bo'ylab bitta hisoblagich, faqat `typeId="CS"` operatsiyalardagi har `<part>`
    stubi, detal qatoriga oxirgi raqam) eksport qilingan `.project` dan beradigan `label_num`: fayl detal id → raqam."""
    import xml.etree.ElementTree as ET
    from app.services.project_export import export_project
    root = ET.fromstring(export_project(pr, validate=False).xml)
    out, n = {}, 0
    for op in root.findall("operation"):
        if op.get("typeId") != "CS":
            continue
        for st in op.findall("part"):
            n += 1
            out[int(st.get("id"))] = n
    return out


def _sorted_attrs(txt):
    for tag in re.findall(r"<(?:panel\d+|no\.\d+|part) [^>]*>", txt):
        keys = re.findall(r' (\w+)="', tag)
        assert keys == sorted(keys), tag


def test_kdt_xml_v2_mebelix_order_label_custom():
    pr, op1, op2 = _mx_project()
    mes = _mes_label_nums(pr)
    for op in (op1, op2):
        txt = _xml(pr, op)
        _sorted_attrs(txt)
        panels = re.findall(r"<panel\d+ [^>]*>", txt)
        assert panels and all('mebelix_order="B-2026-047"' in t for t in panels)
        assert "mebelix_qoldiq_list" not in txt
        parts = re.findall(r'<part code="(\d+)" cut="[^"]*" id="\d+" ([^>]*)type="1"/>', txt)
        assert {int(c) for c, _ in parts} == {p.uid for p in op.parts}
        for code, rest in parts:
            lab = re.search(r'mebelix_label="(\d+)"', rest)
            assert lab and int(lab.group(1)) == mes[int(code)], (code, rest)      # MES parseri bilan aynan bir xil
            assert ('mebelix_nostandart="1"' in rest) == (code == "12")
        # `<parts>` ro'yxati o'zgarmaydi (qoldiq etiketkalari `rests_of` regexi shunga tayanadi)
        assert "mebelix" not in txt[txt.index("<parts>"):]
    # 2-operatsiyada raqam print_code dan 1-operatsiya stublari (detallar + list + qoldiq qatorlari) qadar siljigan
    txt2 = _xml(pr, op2)
    m = re.search(r'code="11" cut="[^"]*" id="\d+" mebelix_label="(\d+)" print_code="1" type="1"', txt2)
    assert m and int(m.group(1)) > len(op1.parts) + len(op1.sheets)


def test_kdt_xml_v2_mebelix_off_is_byte_identical():
    """`kdt_mebelix=0` — hech qanday `mebelix_` yozilmaydi; yoqilganda faqat atributlar qo'shiladi (qolgani bayt-ma-bayt)."""
    pr, op1, op2 = _mx_project()
    op2.sheets[0].is_remnant = True
    op2.sheets[0].source_remnant_id = 7
    for op in (op1, op2):
        on, off = _xml(pr, op), _xml(pr, op, kdt_mebelix="0")
        assert "mebelix" in on and "mebelix" not in off
        assert re.sub(r' mebelix_\w+="[^"]*"', "", on) == off
    # zip ham (etiketkalar va `rests_of`)
    job = ppfmt.saw_job(pr, op1)
    job.params["kdt_mebelix"] = "0"
    names = [n for n, _ in _unzip(_run("kdt_presize_xml", job)[1])]
    job.params["kdt_mebelix"] = "1"
    assert [n for n, _ in _unzip(_run("kdt_presize_xml", job)[1])] == names


def test_kdt_xml_v2_mebelix_remnant_sheet_and_pieces():
    from app.services.warehouse import rem_key
    pr, op1, op2 = _mx_project()
    pr.mes_order_ref = None
    op2.sheets[0].is_remnant = True
    op2.sheets[0].source_remnant_id = 7
    txt = _xml(pr, op2)
    assert "mebelix_order" not in txt
    assert all('mebelix_qoldiq_list="1"' in t for t in re.findall(r"<panel\d+ [^>]*>", txt))
    # qoldiq: деловой (qoida yo'q) — omborga; raqam — kartadagi Д№
    rests = re.findall(r'<part code="O\d+" [^>]*type="3"/>', txt1 := _xml(pr, op1))
    assert rests
    big = [(m, o) for m in op1.result.maps for o in m.offcuts if o.kind == "remnant" and o.business]
    assert big
    for t in rests:
        no = int(re.search(r'mebelix_remnant_no="(\d+)"', t).group(1))
        of = next(o for m, o in big if o.number == no)
        assert 'mebelix_qoldiq="ombor"' in t, t
    _sorted_attrs(txt1)
    # «Исп. кол-во»: shu bo'lakning hamma nusxasini mijoz oladi — `mijoz`
    m, of = next((m, o) for m, o in big if f'mebelix_remnant_no="{o.number}"' in txt1)
    op1.result.taken_remnants = {rem_key(True, of.length, of.width): sum(
        mm.copies for mm in op1.result.maps for o in mm.offcuts if o.kind == "remnant" and o.business
        and rem_key(True, o.length, o.width) == rem_key(True, of.length, of.width))}
    t = re.search(rf'<part [^>]*mebelix_remnant_no="{of.number}"[^>]*/>', _xml(pr, op1)).group(0)
    assert 'mebelix_qoldiq="mijoz"' in t


def test_kdt_xml_v2_inner_remnant_numbers_follow_merged_strips():
    """Bir xil ikki polosa (bitta yozuvga birlashadi), har birining oxirida o'z raqamli qoldig'i — raqamlar tartib bilan."""
    from app.services.ppfmt import SawNode

    def strip(x, rem):
        return SawNode(x=x, y=5, l=377, w=1820, kind="C", axis="y", children=[
            SawNode(x=x, y=5, l=377, w=686, kind="P", uid=1),
            SawNode(x=x, y=694, l=377, w=1131, kind="W", rem=rem)])
    job = _job([_map([strip(5, 3), strip(385, 7)], rem=False)])
    xml = next(d for n, d in _unzip(_run("kdt_presize_xml", job)[1]) if n.endswith(".xml")).decode()
    # O1 — 1-polosa qoldig'i (Д3), O2 — 2-polosaniki (Д7); faylda stek tartibida (O2 oldin) keladi
    assert sorted(re.findall(r'mebelix_remnant_no="(\d+)" print_code="(O\d+)"', xml)) == [("3", "O1"), ("7", "O2")]
    assert "mebelix_qoldiq=" not in xml                    # kroy natijasi yo'q — taqdiri noma'lum, yozilmaydi


def test_kdt_xml_v1_kept():
    name, data = _run("kdt_presize_xml_v1", _job())
    assert name.endswith(".zip") and _unzip(data)[0][0].endswith(".xml")


# ---------------------------------------------------------------- prisadka (KDTPanelFormat)

FACE = [c("DrillFront", X=100, Y=50, D=5, DP=9, T="Bore5"),
        c("DrillFront", X=8, Y=200, D=8, DP="dz+3", T="BoreTh8"),
        c("DrillLeft", Y=40, Z=8, M="true", D=8, DP=30, T="Bore8"),
        c("DrillLeft", Y=300, Z=8, M="true", D=8, DP=30, T="Bore8"),
        c("DrillRight", Y=120, Z=8, M="true", D=8, DP=30, T="Bore8"),
        c("DrillRight", Y=320, Z=8, M="true", D=8, DP=30, T="Bore8"),
        c("MillStart", X=550, Y=410, DP=16, D=8, C=1, T="Mill8"), c("MillLine", X=550, Y=350),
        c("MillArcCenter", X=560, Y=340, CX=560, CY=350, DIR="true"), c("MillLine", X=610, Y=340)]
BACK_HOLES = [c("DrillFront", X=592, Y=70, D=8, DP=11, T="Bore8"), c("DrillFront", X=592, Y=330, D=8, DP=11, T="Bore8")]


def make_project(face_prog, back_prog, face_code="999901_01_001", back_code="999901_01_001_2"):
    el = Operation(type=OpType.EL, code="PVC", name="PVC 1x19", el=ELParams(width=19, thickness=1, symbol="B", color="#D2691E"))
    face = Operation(type=OpType.XNC, code=face_code, name="01_001 bok",
                     xnc=XNCParams(by_part_size=False, length=600, width=400, thickness=16, qty=1, program=face_prog))
    ops = [face]
    if back_prog is not None:
        ops.append(Operation(type=OpType.XNC, code=back_code, name="01_001 bok",
                             xnc=XNCParams(by_part_size=False, length=600, width=400, thickness=16, qty=1, face_side=False,
                                           program=back_prog)))
    prod = Product(name="Shkaf", code="01")
    part = Part(name="01_001 bok", code="01_001", length=600, width=400, qty=1, product_id=prod.id,
                edge_bottom=EdgeRef(op_id=el.id), xnc_op_ids=[o.id for o in ops])
    cs = Operation(type=OpType.CS, code="LDSP16", name="LDSP 16", parts=[part])
    return Project(name="9999 sinov", operations=[cs, el, *ops], products=[prod]), ops


def _files(p, ops):
    fmt = ppfmt.load_all()["kdt_panel"]
    return fmt.batch([ppfmt.drill_job(p, o) for o in ops], p)


def cads(txt: str) -> list[str]:
    return re.findall(r"<CAD>\r\n(.*?)</CAD>", txt, re.S)


def test_kdt_panel_one_file_per_part_with_back_holes():
    p, ops = make_project(FACE, BACK_HOLES)
    files = _files(p, ops)
    assert [n for n, _ in files] == ["999901_01_001.xml"]                 # orqa dastur alohida fayl emas
    txt = files[0][1].decode()
    assert txt.startswith('<?xml version="1.0" encoding="UTF-8"?>\r\n<KDTPanelFormat>\r\n<PANEL>') and txt.endswith("</KDTPanelFormat>\r\n")
    # kontur: past tomon (dasturdagi y = en) kromkali — 1.5, «(B) 1mm», rang; qolganlari 0.3 / «-»
    v = re.findall(r"<Vertex>\r\n(.*?)</Vertex>", txt, re.S)
    assert "<Banding>1.5</Banding>" in v[0] and "<Description>(B) 1mm</Description>" in v[0] and "rgb(210,105,30)" in v[0]
    assert all("<Banding>0.3</Banding>" in x and "rgb(200, 200, 200)" in x for x in v[1:])
    cs = cads(txt)
    # yuza teshigi: X dasturdagidek, Y pastdan (400 − 50)
    assert any("<TypeNo>1</TypeNo>" in x and "<X1>100</X1>" in x and "<Y1>350</Y1>" in x for x in cs)
    # orqa teshiklar — 8, X o'zgarishsiz, Y pastdan
    back = [x for x in cs if "<TypeNo>8</TypeNo>" in x]
    assert len(back) == 2 and any("<X1>592</X1>" in x and "<Y1>330</Y1>" in x for x in back)
    # freza — Path: nuqtalar Y pastdan, korreksiya 1 → 2, yoy (soat strelkasiga qarshi) → Direction 0
    path = next(x for x in cs if "<TypeNo>7</TypeNo>" in x)
    assert "<Correction>2</Correction>" in path and "<X1>550</X1>\r\n<Y1>-10</Y1>" in path and "<Direction>0</Direction>" in path
    # qirra teshiklari oxirida: chap (Y o'sishi), keyin o'ng (Y kamayishi)
    edge = [x for x in cs if "<TypeNo>2</TypeNo>" in x]
    assert cs[-len(edge):] == edge
    q = [(re.search(r"<Quadrant>(\d)", x).group(1), float(re.search(r"<Y1>([\d.]+)", x).group(1))) for x in edge]
    assert q == [("1", 100.0), ("1", 360.0), ("2", 280.0), ("2", 80.0)]


def test_kdt_panel_nearest_first_route():
    prog = [c("DrillFront", X=500, Y=350, D=5, DP=9, T="Bore5"), c("DrillFront", X=20, Y=380, D=5, DP=9, T="Bore5"),
            c("DrillFront", X=300, Y=200, D=5, DP=9, T="Bore5")]
    p, ops = make_project(prog, None)
    xs = [float(x) for x in re.findall(r"<X1>([\d.]+)</X1>", "".join(cads(_files(p, ops)[0][1].decode())))]
    assert xs == [20, 300, 500]                                              # boshdan (0,0): (20,20) → (300,200) → (500,50)


def test_kdt_panel_flipped_when_back_has_groove():
    """Orqa dasturda paz (yuzda freza / paz yo'q) — detal ag'dariladi: orqa dastur asosiy, hamma X ko'zgu."""
    face = [c("DrillFront", X=8, Y=70, D=8, DP=11, T="Bore8"), c("DrillFront", X=86, Y=8, D=8, DP="dz+3", T="BoreTh8")]
    back = [c("DrillFront", X=592, Y=70, D=8, DP=11, T="Bore8"),
            c("Groove", X1=592, Y1=0, X2=0, Y2=0, DP=8, W=6, D=4, T="Cut4")]
    p, ops = make_project(face, back)
    cs = cads(_files(p, ops)[0][1].decode())
    groove = next(x for x in cs if "<TypeNo>3</TypeNo>" in x)
    assert "<BeginX>8</BeginX>" in groove and "<EndX>600</EndX>" in groove and "<BeginY>400</BeginY>" in groove
    t1 = [x for x in cs if "<TypeNo>1</TypeNo>" in x]
    assert any("<X1>8</X1>" in x and "<Y1>330</Y1>" in x for x in t1)       # orqa teshik: 600 − 592
    assert any("<X1>514</X1>" in x and "<Y1>392</Y1>" in x for x in t1)     # yuzdagi teshib o'tuvchi — asosiy tomonda
    t8 = [x for x in cs if "<TypeNo>8</TypeNo>" in x]
    assert len(t8) == 1 and "<X1>592</X1>" in t8[0]                          # yuzdagi ko'r teshik — 8 (600 − 8)


def test_kdt_panel_name_without_code_and_label_qr():
    p, ops = make_project(FACE, None, face_code="")
    assert [n for n, _ in _files(p, ops)] == ["01_001 bok_null_1.xml"]
    # arra etiketkasidagi QR — shu nom (stanok etiketkani skanerlab dasturni ochadi)
    cs = p.operations[0]
    from app.services.ppfmt import saw_job
    part = saw_job(p, cs).parts[0]
    assert part.xnc_file == "01_001 bok_null_1"
