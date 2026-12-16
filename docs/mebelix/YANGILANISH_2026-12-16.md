# MX Kroy yangilanishi — 2026-12-16 (server dasturchilari uchun)

**Nima o'zgardi:** faqat backend va frontend kodi. `Dockerfile`, `requirements.txt`, baza va migratsiyalar o'zgarmagan — baza qayta
tiklanmaydi. Yangi CS maydoni (`deep_trim`) eski loyihalarda standart qiymat (yoqiq) bilan o'qiladi.

| | |
| --- | --- |
| Kod | `MebeliX_Kroy` `master` va `mebelix-mx-kroy-eko` `eko-integratsiya` — shu fayl qo'shilgan commit |
| Yangilash | kodni olish → konteynerlarni qayta yig'ish (`docker compose build api web`) → qayta ishga tushirish |
| Docker bo'lmasa | `git pull`, frontend `npm ci && npm run build`, backend qayta ishga tushirish (yangi paket yo'q) |
| Xodimlarga | **F5 kerak** (CS parametrlarida yangi katakcha) |

## 1. KDT pilniy markaz: 3–4-darajali polosada detal kalta chiqardi (asosiy tuzatish)

Muammo (stanokdan, 7 zakaz): KDT pilniy markazi ichida yana kesiladigan (3+ darajali) polosani kesishdan oldin chetidan
(torsovka + propil) / 2 ga tekislaydi (`trim` 2.5 / 2.65 / 2.75). MX kroyi bunday polosani oxirigacha detal bilan to'ldirardi —
oxirgi detal shuncha kalta chiqardi (masalan 80 + 568 + 568 + 2 × 4.3 = 1224.6 polosada ikkinchi 568 → 565.35).
Stanok fayllarini qaysi postprotsessor yozishidan qat'i nazar (onlayn tizim «KDT-PreSize» yoki MX), sabab — kroyning o'zi.

* `CSCutParams.deep_trim` (standart **yoqiq**) — CS «Параметры» → «Торцовка полос 3-го уровня и глубже». Optimizator har chuqur
  polosada bo'laklarni tekislashdan keyin boshlaydi (`optimizer.deep_trim`, `_deep_ok`); boshqa qidiruv yo'llari ham tekshiriladi.
* KDT XML yozuvchi (`ppfmt/saw_kdt_xml.py`): tekislash polosadagi bor joydan oshmaydi; stanok sharti
  `trim + Σcut + propil·(n−1) ≤ l` buzilsa fayl chiqmaydi (`KdtSigmaydi`).
* Narxi: 397 kroylik korpusda kalta polosa 253 → 0, listlar 1186 → 1193 (5 kroyda +1 list), tekshiruv xatosi 0.
  Korxona qarori: standart yoqiq. KDT bo'lmagan stanok uchun katakchani o'chirish mumkin.
* **Allaqachon kesilgan zakazlar o'zgarmaydi** — stanokka hali berilmaganlarini qayta «Раскроить» qilib, faylni qayta chiqarish kerak.

## 2. KDT XML: tekstura va KDT plagini uchun atributlar (PR #1)

* Teksturali detalga `texture="1"` (KDT kartada teksturani chizadi) va etiketkada «TEKSTURA»; `kdt_texture=0` — o'chirish.
* `mebelix_*` atributlari (KDT o'zi e'tiborsiz qoldiradi, bizning KDT plagini o'qiydi): `<panelN mebelix_order …>`,
  detalda `mebelix_label`, `mebelix_nostandart`, qoldiqda `mebelix_remnant_no`, `mebelix_qoldiq`; `kdt_mebelix=0` — o'chirish.
  Batafsil — `docs/mebelix/postprocessors/kdt-xml.md`.

## Tekshirish

* `cd backend && pytest -q tests/test_cs_deep_trim.py tests/test_ppfmt_kdt_current.py` — o'tishi kerak.
* Yangilangach: `GET /openapi.json` da `deep_trim` maydoni bor; CS «Параметры» da yangi katakcha ko'rinadi.
