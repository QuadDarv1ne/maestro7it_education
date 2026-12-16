# build_textbook.py
# Генерация учебного пособия в Word (версия 3):
# - Times New Roman для всего текста, заголовков и таблиц
# - Выравнивание основного текста по ширине (Justify)
# - Автоматические графики, таблицы расчёта и практикум
#
# Версия 3 — новые разделы:
# - Титульный лист, оглавление (TOC), номера страниц
# - Модуль «Налоги, амортизация и денежный поток» (налоговый щит)
# - Модуль «Анализ безубыточности» + график BEP
# - Модуль «Риск и неопределённость» + дерево решений
# - Сравнительная таблица критериев (NPV/IRR/MIRR/PI/DPP) + EAA
# - Расширенный практикум (9 заданий) с пошаговыми решениями
# - Тест самопроверки, сводная таблица формул, глоссарий, литература
# - Все числа считаются программно и согласованы с расчётами

import os
import tempfile
import numpy as np
import matplotlib.pyplot as plt
from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# =========================================================
# 0. Расчётные функции
# =========================================================
def npv_at(d, cfs):
    return sum(cf / ((1.0 + d) ** idx) for idx, cf in enumerate(cfs))

def find_irr(cfs, low=-0.99, high=10.0, tol=1e-8, max_iter=2000):
    f_low, f_high = npv_at(low, cfs), npv_at(high, cfs)
    if f_low * f_high > 0:
        raise ValueError("IRR не локализован")
    for _ in range(max_iter):
        mid = (low + high) / 2.0
        f_mid = npv_at(mid, cfs)
        if abs(f_mid) < tol:
            return mid
        if f_low * f_mid < 0:
            high = mid
        else:
            low = mid
            f_low = f_mid
    return (low + high) / 2.0

def find_payback(cfs, rate=None):
    """Срок окупаемости: rate=None — простой (PP), иначе дисконтированный (DPP)."""
    cum = 0.0
    for i, cf in enumerate(cfs, start=1):
        prev = cum
        flow = cf if rate is None else cf / ((1.0 + rate) ** (i - 1))
        cum += flow
        if cum >= 0:
            if i == 1:
                return 0.0
            return (i - 1) + (-prev) / (cum - prev)
    return None

def find_mirr(cfs, r):
    """MIRR при ставке реинвестирования r.

    Положительные потоки компаундируются к последнему шагу (степень
    n - 1 - idx), отрицательные дисконтируются к нулевому шагу.
    """
    fv_pos = sum(cf * ((1.0 + r) ** (len(cfs) - 1 - idx))
                 for idx, cf in enumerate(cfs) if cf > 0)
    pv_neg = sum(cf / ((1.0 + r) ** idx)
                 for idx, cf in enumerate(cfs) if cf < 0)
    if pv_neg == 0:
        raise ZeroDivisionError("Нет отрицательных потоков")
    return (fv_pos / (-pv_neg)) ** (1.0 / (len(cfs) - 1)) - 1.0

def find_pi(cfs, d):
    """Индекс доходности: PV(притоки) / PV(оттоки)."""
    pv_in = sum(cf / ((1.0 + d) ** idx) for idx, cf in enumerate(cfs) if cf > 0)
    pv_out = sum(-cf / ((1.0 + d) ** idx) for idx, cf in enumerate(cfs) if cf < 0)
    return pv_in / pv_out if pv_out else float("inf")

def fmt_rub(x, digits=2):
    """Русский формат: 25 398,60 (неразрывный пробел) и типографский минус (−)."""
    s = f"{x:,.{digits}f}"
    s = s.replace(",", "\u00a0").replace(".", ",").replace("-", "\u2212")
    return s

# Данные комплексного примера
D = [0.0, 50000.0, 60000.0, 70000.0]
K = [100000.0, 10000.0, 10000.0, 0.0]
d_rate = 0.12
CF = [di - ki for di, ki in zip(D, K)]

# Все ключевые показатели считаем один раз и используем в тексте
NPV_val = npv_at(d_rate, CF)
IRR_val = find_irr(CF)
MIRR_val = find_mirr(CF, d_rate)
PI_val = find_pi(CF, d_rate)
PP_val = find_payback(CF)
DPP_val = find_payback(CF, rate=d_rate)

# Пример налогового щита (модуль 3)
TAX = 0.20
EBITDA_ex = 100000.0
DEP_ex = 20000.0
OCF_ex = EBITDA_ex * (1 - TAX) + DEP_ex * TAX  # 84 000

# Пример точки безубыточности (модуль 8)
PRICE = 100.0        # руб./шт.
VAR_COST = 60.0      # руб./шт.
FIXED = 1_200_000.0  # руб./год
PLANNED_Q = 40_000   # шт./год
BEP_units = FIXED / (PRICE - VAR_COST)
MOS_pct = (PLANNED_Q - BEP_units) / PLANNED_Q

# Дерево решений (модуль 9)
TREE_P_UP, TREE_NPV_UP = 0.7, 40000.0
TREE_P_DOWN, TREE_NPV_DOWN = 0.3, -15000.0
TREE_EXP = TREE_P_UP * TREE_NPV_UP + TREE_P_DOWN * TREE_NPV_DOWN

# Монте-Карло (модуль 9): случайные выручка и CAPEX в пределах ±20%
rng = np.random.default_rng(42)
N_SIM = 20_000
MC_INCOME = rng.uniform(0.80, 1.20, N_SIM)
MC_CAPEX = rng.uniform(0.80, 1.20, N_SIM)
MC_NPV = np.array([
    npv_at(d_rate, [di * im - ki * cm for di, ki in zip(D, K)])
    for im, cm in zip(MC_INCOME, MC_CAPEX)
])
MC_P_POS = float((MC_NPV > 0).mean())
MC_P05, MC_P95 = np.percentile(MC_NPV, [5, 95])

# Сценарии анализа чувствительности
def scenario_npv(rate=None, capex_mult=1.0, income_mult=1.0):
    r = d_rate if rate is None else rate
    cf = [(di * income_mult) - ki * capex_mult
          for di, ki in zip(D, K)]
    return npv_at(r, cf)

scenarios = [
    ("Базовый (d = 12%)", scenario_npv()),
    ("d = 8%", scenario_npv(rate=0.08)),
    ("d = 16%", scenario_npv(rate=0.16)),
    ("d = 20%", scenario_npv(rate=0.20)),
    ("d = 25%", scenario_npv(rate=0.25)),
    ("CAPEX +10%", scenario_npv(capex_mult=1.10)),
    ("CAPEX +20%", scenario_npv(capex_mult=1.20)),
    ("Выручка −10%", scenario_npv(income_mult=0.90)),
    ("Выручка −20%", scenario_npv(income_mult=0.80)),
]

# Расчёты для практикума (ответы считаются, а не хардкодятся)
EX_CF = [-50000.0, 20000.0, 25000.0, 20000.0]
EX_NPV = npv_at(0.10, EX_CF)
EX_IRR = find_irr(EX_CF)
EX_NPV_15 = npv_at(0.15, EX_CF)
EX_PI = find_pi(EX_CF, 0.10)
EX_DPP = find_payback(EX_CF, rate=0.10)
EX_MIRR = find_mirr(EX_CF, 0.10)
# Задание 9: своя точка безубыточности
BE9_PRICE, BE9_VAR, BE9_FIX, BE9_PLAN = 150.0, 90.0, 900_000.0, 20_000.0
BE9_units = BE9_FIX / (BE9_PRICE - BE9_VAR)
BE9_MOS = (BE9_PLAN - BE9_units) / BE9_PLAN
# Запас прочности комплексного примера: на сколько руб. может снизиться доход 4-го шага
margin_rub = NPV_val * ((1 + d_rate) ** 3)
margin_pct = margin_rub / D[3]

# =========================================================
# 1. Графики
# =========================================================
tmp = tempfile.gettempdir()
img_bep = os.path.join(tmp, "bep.png")
img_tree = os.path.join(tmp, "decision_tree.png")
img_mc = os.path.join(tmp, "monte_carlo.png")
img_profile = os.path.join(tmp, "profile.png")
img_cum = os.path.join(tmp, "cumulative.png")
img_sens = os.path.join(tmp, "sensitivity.png")

# --- График точки безубыточности ---
q = np.linspace(0, 60000, 300)
revenue = PRICE * q
total_cost = FIXED + VAR_COST * q

plt.figure(figsize=(7, 4))
plt.plot(q / 1000, revenue / 1000, label="Выручка", color="#2e7d32", linewidth=2)
plt.plot(q / 1000, total_cost / 1000, label="Полные затраты", color="#c62828", linewidth=2)
plt.fill_between(q / 1000, total_cost / 1000, revenue / 1000,
                 where=revenue >= total_cost, alpha=0.15, color="green")
plt.fill_between(q / 1000, total_cost / 1000, revenue / 1000,
                 where=revenue < total_cost, alpha=0.15, color="red")
plt.axvline(BEP_units / 1000, color="blue", linestyle="--",
            label=f"BEP = {BEP_units:,.0f} шт.".replace(",", " "))
plt.axhline(0, color="black", linewidth=1)
plt.xlabel("Объём выпуска, тыс. шт.")
plt.ylabel("Тыс. руб.")
plt.title("Точка безубыточности проекта")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(img_bep, dpi=150)
plt.close()

# --- Дерево решений ---
fig, ax = plt.subplots(figsize=(7, 4.2))
nodes = [
    (0.0, 0.0, "Решение:\nинвестировать", "#4a3f7a"),
    (1.0, 0.9, f"Успех (p = {TREE_P_UP:.1f})\nЧДД = +{TREE_NPV_UP:,.0f}".replace(",", " "), "#2e7d32"),
    (1.0, -0.9, f"Неудача (p = {TREE_P_DOWN:.1f})\nЧДД = {TREE_NPV_DOWN:,.0f}".replace(",", " "), "#c62828"),
]
for x, y, label, color in nodes:
    ax.scatter([x], [y], s=3200, color=color, zorder=3)
    ax.text(x, y, label, ha="center", va="center", color="white",
            fontsize=8.5, zorder=4)
ax.annotate("", xy=(0.82, 0.62), xytext=(0.18, 0.20),
            arrowprops=dict(arrowstyle="->", color="gray"))
ax.annotate("", xy=(0.82, -0.62), xytext=(0.18, -0.20),
            arrowprops=dict(arrowstyle="->", color="gray"))
ax.text(0.45, 0.55, f"p = {TREE_P_UP:.1f}", fontsize=9, color="dimgray")
ax.text(0.45, -0.68, f"p = {TREE_P_DOWN:.1f}", fontsize=9, color="dimgray")
ax.set_title(f"Дерево решений: ожидаемый ЧДД = {TREE_EXP:,.0f} руб.".replace(",", " "))
ax.set_xlim(-0.35, 1.45)
ax.set_ylim(-1.6, 1.7)
ax.axis("off")
plt.tight_layout()
plt.savefig(img_tree, dpi=150)
plt.close(fig)

# --- Гистограмма Монте-Карло ---
plt.figure(figsize=(7, 4))
plt.hist(MC_NPV / 1000, bins=60, color="#7986cb", alpha=0.8, edgecolor="white")
plt.axvline(0, color="black", linewidth=1.2)
plt.axvline(NPV_val / 1000, color="green", linestyle="--", linewidth=2,
            label=f"Базовый ЧДД = {NPV_val/1000:,.1f} тыс. руб.".replace(",", " "))
plt.xlabel("ЧДД, тыс. руб.")
plt.ylabel("Число симуляций")
plt.title(f"Монте-Карло: {N_SIM:,} симуляций".replace(",", " ")
          + f", P(ЧДД>0) = {MC_P_POS:.0%}")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(img_mc, dpi=150)
plt.close()

# --- Профиль ЧДД ---
rates = np.linspace(0.0, 0.40, 200)
npvs = [npv_at(r, CF) for r in rates]

plt.figure(figsize=(7, 4))
plt.plot(rates * 100, npvs, linewidth=2, label="ЧДД(d)")
plt.axhline(0, color="black", linewidth=1)
plt.axvline(IRR_val * 100, color="red", linestyle="--",
            label=f"IRR ≈ {IRR_val*100:.1f}%")
plt.scatter([d_rate * 100], [NPV_val], color="green", zorder=5,
            label=f"d={d_rate*100:.0f}%, ЧДД={NPV_val:,.0f}")
plt.xlabel("Ставка дисконтирования d, %")
plt.ylabel("ЧДД (NPV), руб.")
plt.title("Профиль ЧДД и точка ЧДД(d)=0 (IRR)")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(img_profile, dpi=150)
plt.close()

# --- Накопленный ЧДД ---
disc = [cf / ((1 + d_rate) ** idx) for idx, cf in enumerate(CF)]
cum = np.cumsum(disc)
steps = list(range(1, len(CF) + 1))

plt.figure(figsize=(7, 4))
plt.bar(steps, disc, alpha=0.5, label="Дисконтированный поток")
plt.plot(steps, cum, marker="o", color="darkblue", linewidth=2,
         label="Накопленный ЧДД")
plt.axhline(0, color="black", linewidth=1)
plt.xlabel("Шаг i")
plt.ylabel("Руб.")
plt.title("Дисконтированные потоки и накопленный ЧДД")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(img_cum, dpi=150)
plt.close()

# --- Анализ чувствительности (торнадо-бар) ---
names = [s[0] for s in scenarios]
vals = [s[1] for s in scenarios]
colors = ["#2e7d32" if v >= 0 else "#c62828" for v in vals]

plt.figure(figsize=(7, 4.5))
bars = plt.barh(range(len(names)), vals, color=colors, alpha=0.85)
plt.yticks(range(len(names)), names)
plt.axvline(0, color="black", linewidth=1)
plt.xlabel("ЧДД, руб.")
plt.title("Анализ чувствительности: ЧДД при изменении параметров")
plt.grid(True, axis="x", alpha=0.3)
plt.gca().invert_yaxis()
for b, v in zip(bars, vals):
    offset = max(abs(v) for v in vals) * 0.02
    plt.text(v + (offset if v >= 0 else -offset), b.get_y() + b.get_height() / 2,
             f"{v:,.0f}", va="center",
             ha="left" if v >= 0 else "right", fontsize=8)
plt.tight_layout()
plt.savefig(img_sens, dpi=150)
plt.close()

# =========================================================
# 2. Word: настройка Times New Roman и выравнивания
# =========================================================
doc = Document()

def force_tnr(style_or_run):
    """Принудительно задаёт Times New Roman для всех алфавитов (вкл. кириллицу)."""
    try:
        rpr = style_or_run.element.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()
    except AttributeError:
        # Для Run
        rpr = style_or_run._element.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()

    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), "Times New Roman")

    # Убираем тематические шрифты, которые могут перебивать явный выбор
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        key = qn(attr)
        if key in rfonts.attrib:
            del rfonts.attrib[key]

# Базовый стиль Normal
normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(12)  # при необходимости поставьте Pt(14) — ГОСТ-стандарт
force_tnr(normal)
normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
normal.paragraph_format.line_spacing = 1.15
normal.paragraph_format.space_after = Pt(6)

# Заголовки — тоже Times New Roman
for style_name, size in [("Title", 18), ("Heading 1", 14),
                         ("Heading 2", 13), ("Heading 3", 12)]:
    st = doc.styles[style_name]
    st.font.name = "Times New Roman"
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor(0, 0, 0)
    force_tnr(st)
    st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    st.paragraph_format.space_before = Pt(10)
    st.paragraph_format.space_after = Pt(6)

# Стиль списков — Times New Roman + по ширине
list_st = doc.styles["List Bullet"]
list_st.font.name = "Times New Roman"
list_st.font.size = Pt(12)
force_tnr(list_st)
list_st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
list_st.paragraph_format.line_spacing = 1.15

# ---------- Вспомогательные функции ----------
def h(text, level=1):
    return doc.add_heading(text, level=level)

def para(text, bold=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         first_indent=True, size=12):
    p = doc.add_paragraph()
    p.alignment = align
    if first_indent:
        p.paragraph_format.first_line_indent = Cm(1.0)
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.bold = bold
    force_tnr(r)
    return p

def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(12)
    force_tnr(r)
    return p

def code_block(text):
    """Код: моноширинный Consolas, левое выравнивание.
    Если нужен строго Times New Roman и здесь — замените 'Consolas' на 'Times New Roman'.
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.left_indent = Inches(0.2)
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(text)
    r.font.name = "Consolas"
    r.font.size = Pt(9)
    force_tnr(r)
    # Возвращаем Consolas только для ascii/hAnsi, оставляя кириллицу читаемой
    rpr = r._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:ascii"), "Consolas")
    rfonts.set(qn("w:hAnsi"), "Consolas")
    return p

def make_table(headers, rows, font_size=10):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER

    def style_cell(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER):
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1.0
        r = p.add_run(str(text))
        r.font.name = "Times New Roman"
        r.font.size = Pt(font_size)
        r.bold = bold
        force_tnr(r)

    for i, htxt in enumerate(headers):
        style_cell(t.rows[0].cells[i], htxt, bold=True,
                   align=WD_ALIGN_PARAGRAPH.CENTER)

    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            style_cell(cells[i], v, bold=False,
                       align=WD_ALIGN_PARAGRAPH.CENTER if i != 0
                       else WD_ALIGN_PARAGRAPH.CENTER)
    return t

def add_toc():
    """Поле оглавления: обновляется в Word клавишей F9 при открытии."""
    p = doc.add_paragraph()
    run = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = 'TOC \\o "1-2" \\h \\z \\u'
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    t = OxmlElement("w:t")
    t.text = "Оглавление: обновите поле в Word (Ctrl+A, F9) после открытия документа."
    fld_sep.append(t)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)

def add_page_numbers():
    """Номера страниц в нижнем колонтитуле по центру."""
    footer = doc.sections[0].footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)

def center_line(text, size=12, bold=False, italic=False, space_after=6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(space_after)
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    force_tnr(r)
    return p

# =========================================================
# 3. Титульный лист
# =========================================================
center_line("[Название образовательной организации]", size=12, space_after=90)
center_line("Учебное пособие", size=14, space_after=30)
center_line("ОЦЕНКА ЭФФЕКТИВНОСТИ\nИНВЕСТИЦИОННЫХ ПРОЕКТОВ", size=20, bold=True, space_after=20)
center_line("Теория, расчёты, Python-практикум", size=13, italic=True, space_after=120)
center_line("Автор-составитель: Дуплей Максим Игоревич - Dupley Maxim Igorevich (maestro7it, quadd4rv1n7)",
            size=12, space_after=10)
center_line("2026", size=12, space_after=0)
doc.add_page_break()

# =========================================================
# 4. Оглавление и аннотация
# =========================================================
add_toc()
add_page_numbers()
doc.add_page_break()

h("Аннотация и цели курса", 1)
para("Курс посвящён динамическим методам оценки инвестиционных проектов: чистому дисконтированному доходу (ЧДД / NPV), внутренней норме доходности (ВНД / IRR), модифицированной ВНД (MIRR), индексу доходности (PI) и срокам окупаемости (PP и DPP). Пособие включает теоретические основы, анализ безубыточности, оценку риска, пошаговый численный пример, анализ чувствительности, реализацию на языке Python и практические задания с расчётными ответами.")
para("После изучения материала слушатель сможет формировать релевантные денежные потоки с учётом налогов и амортизации, рассчитывать ставку дисконтирования, вычислять критерии эффективности, оценивать риск проекта, интерпретировать результаты и автоматизировать расчёты.")

# =========================================================
# 5. Теоретические модули
# =========================================================
h("Модуль 1. Временная стоимость денег", 1)
para("Деньги имеют разную ценность в разные моменты времени из-за инфляции, риска и упущенной выгоды. Для сопоставления разновременных платежей применяется дисконтирование.")
para("Коэффициент дисконтирования: k_d(t) = 1 / (1 + d)^t, где d — ставка дисконтирования, t — номер периода.", bold=True)
para("В российской практике шаг i = 1 часто соответствует начальному моменту (0-й год, момент вложений), поэтому используется степень (i − 1). В международной нотации периоды нумеруются с t = 0, и формула имеет вид суммы CF_t / (1 + d)^t. Математически обе записи эквивалентны.")

h("Модуль 2. Денежные потоки проекта", 1)
para("Чистый денежный поток определяется как CF_i = Д_i − К_i, где Д_i — притоки (доходы), К_i — оттоки (капитальные и операционные затраты) на шаге i.")
para("В состав притоков включаются: выручка от реализации, ликвидационная стоимость активов, высвобождение оборотного капитала, прочие внереализационные доходы.")
para("В состав оттоков включаются: капитальные вложения (CAPEX), операционные расходы (OPEX), налоги, прирост оборотного капитала, затраты на вывод проекта из эксплуатации.")
para("Правила учёта: рассматриваются только релевантные потоки; амортизация не является денежным оттоком, но влияет на налогооблагаемую базу; внутренние трансферты исключаются; инфляция учитывается согласованно со ставкой дисконтирования (эффект Фишера).")

h("Модуль 3. Налоги, амортизация и операционный денежный поток", 1)
para("Налог на прибыль начисляется на налоговую базу, которую уменьшает амортизация, поэтому амортизация создаёт так называемый налоговый щит (tax shield): экономия по налогу равна амортизация × ставка налога T.")
para("Операционный денежный поток (OCF) можно рассчитать двумя эквивалентными способами:", bold=True)
para("OCF = EBITDA × (1 − T) + Амортизация × T, либо OCF = (Выручка − Полные затраты, вкл. амортизацию) × (1 − T) + Амортизация, где EBITDA — прибыль до процентов, налогов и амортизации.")
para(f"Пример: EBITDA = {fmt_rub(EBITDA_ex, 0)} руб./год, амортизация = {fmt_rub(DEP_ex, 0)} руб./год, T = {TAX:.0%}. Тогда OCF = {fmt_rub(EBITDA_ex * (1 - TAX), 0)} + {fmt_rub(DEP_ex * TAX, 0)} = {fmt_rub(OCF_ex, 0)} руб. Налоговый щит амортизации составляет {fmt_rub(DEP_ex * TAX, 0)} руб. в год — это реальный денежный выигрыш проекта.")
para("Важно: в расчёте ЧДД используются именно денежные потоки, а не бухгалтерская прибыль. Капитальные вложения являются денежным оттоком в момент их осуществления; амортизация же не является оттоком, но возвращает часть налога и должна учитываться в OCF.")

h("Модуль 4. Ставка дисконтирования", 1)
para("Кумулятивный метод построения ставки: d = a + b + c, где a — безрисковая ставка, b — премия за риск (страновой, отраслевой, проектный), c — поправка на инфляцию или неликвидность.")
para("Средневзвешенная стоимость капитала: WACC = w_d · k_d · (1 − T) + w_e · k_e, где w_d и w_e — доли заёмного и собственного капитала, T — ставка налога на прибыль.")
para("Модель CAPM для собственного капитала: k_e = R_f + β · (R_m − R_f) + премии.")
para("Ставка дисконтирования должна соответствовать валюте, инфляции и уровню риска денежного потока.")

h("Модуль 5. Чистый дисконтированный доход (ЧДД / NPV)", 1)
para("Формула: ЧДД = Σ (Д_i − К_i) / (1 + d)^(i−1), i = 1..n.", bold=True)
para("Экономический смысл — абсолютный прирост стоимости бизнеса или инвестора от реализации проекта в текущих ценах.")
para("Правило принятия решения: если ЧДД > 0, проект эффективен; если ЧДД = 0, проект окупает капитал при требуемой норме d; если ЧДД < 0, проект убыточен.")
para("Свойства: аддитивность (NPV(A+B) = NPV(A) + NPV(B)); при классическом потоке функция ЧДД(d) убывает; критерий учитывает масштаб инвестиций и весь горизонт проекта.")

h("Модуль 6. Внутренняя норма доходности (ВНД / IRR)", 1)
para("ВНД — это ставка дисконтирования d*, при которой чистый дисконтированный доход равен нулю: Σ (Д_i − К_i) / (1 + d*)^(i−1) = 0.", bold=True)
para("Экономический смысл — максимальная стоимость капитала, которую проект способен выдержать без потери эффективности. Проект принимается, если IRR превышает требуемую норму доходности.")
para("Ограничения: при знакопеременных потоках возможны несколько значений IRR или их отсутствие; IRR игнорирует масштаб инвестиций; при взаимоисключающих проектах возможен конфликт с NPV, и тогда приоритет отдаётся NPV.")
para("Модифицированная внутренняя норма доходности (MIRR) устраняет допущение о реинвестировании промежуточных потоков по ставке IRR и рассчитывается по формуле MIRR = (FV(притоки) / (−PV(оттоки)))^(1/(n−1)) − 1.")

h("Модуль 7. Индекс доходности и сроки окупаемости", 1)
para("Индекс доходности: PI = PV(притоки) / PV(оттоки) = 1 + ЧДД / PV(оттоки). Правило: PI > 1 — проект принимается. Показатель полезен при ограниченном бюджете.")
para("Простой срок окупаемости (PP) — момент, когда накопленный недисконтированный поток становится неотрицательным. Дисконтированный срок окупаемости (DPP) — минимальный шаг t, при котором накопленный дисконтированный поток становится неотрицательным. Если смена знака происходит между шагами (t − 1) и t, то DPP ≈ (t − 1) + |Накопл. ЧДД_(t−1)| / Диск. поток_t. DPP всегда больше или равен PP: дисконтирование удлиняет окупаемость.")

h("Модуль 8. Анализ безубыточности", 1)
para("Точка безубыточности (BEP) — объём выпуска, при котором выручка равна полным затратам: BEP = F / (P − VC), где F — постоянные затраты за период, P — цена единицы, VC — переменные затраты на единицу. Разность P − VC называется маржинальным доходом на единицу.")
para(f"Пример: P = {PRICE:.0f} руб./шт., VC = {VAR_COST:.0f} руб./шт., F = {fmt_rub(FIXED, 0)} руб./год. Маржинальный доход = {PRICE - VAR_COST:.0f} руб./шт., BEP = {fmt_rub(BEP_units, 0)} шт./год. При плановом объёме {fmt_rub(PLANNED_Q, 0)} шт. запас прочности составляет {MOS_pct:.0%} — выручка может снизиться на эту величину, и проект останется безубыточным.")
para("Анализ безубыточности дополняет дисконтированные методы: он показывает операционную устойчивость проекта до момента выхода на плановую мощность и не требует ставки дисконтирования.")

h("Модуль 9. Риск и неопределённость", 1)
para("Основные приёмы учёта риска: (1) риск-скорректированная ставка дисконтирования — к безрисковой ставке добавляется премия за риск проекта; (2) метод достоверных эквивалентов — денежные потоки умножаются на коэффициенты достоверности (0…1) и дисконтируются по безрисковой ставке; (3) сценарный анализ и деревья решений; (4) имитационное моделирование (Монте-Карло).")
para("Дерево решений разбивает проект на ветви вероятных исходов с оценкой ЧДД каждой ветви. Ожидаемый ЧДД — взвешенная сумма ЧДД ветвей по вероятностям.")
para(f"Пример: инвестиция с вероятностью успеха {TREE_P_UP:.0%} даёт ЧДД +{fmt_rub(TREE_NPV_UP, 0)} руб., при неудаче (вероятность {TREE_P_DOWN:.0%}) — ЧДД {fmt_rub(TREE_NPV_DOWN, 0)} руб. Ожидаемый ЧДД = {TREE_P_UP:.1f} × {fmt_rub(TREE_NPV_UP, 0)} + {TREE_P_DOWN:.1f} × ({fmt_rub(TREE_NPV_DOWN, 0)}) = {fmt_rub(TREE_EXP, 0)} руб. > 0 — проект принимается.")
para("Метод Монте-Карло развивает сценарный подход: каждому неопределённому параметру (выручка, затраты, ставки) назначается закон распределения, затем компьютер разыгрывает тысячи случайных комбинаций и строит распределение ЧДД проекта. Результат — не одно число, а вероятность того, что ЧДД окажется положительным, и доверительный интервал эффекта.", bold=True)
para(f"Пример симуляции: выручка и капитальные затраты на каждом шаге варьируются равномерно в пределах ±20% от базовых значений; выполнено {fmt_rub(N_SIM, 0)} симуляций. Вероятность положительного ЧДД составила {MC_P_POS:.0%}; 5-й перцентиль распределения — {fmt_rub(MC_P05, 0)} руб., 95-й — {fmt_rub(MC_P95, 0)} руб. Такой интервал показывает диапазон возможных исходов проекта: если даже нижняя граница близка к нулю, запас прочности мал.")
para("Интерпретация: чем уже распределение ЧДД и чем выше P(ЧДД > 0), тем устойчивее проект. Вероятностная оценка дополняет детерминированный расчёт и позволяет сравнивать рискованность альтернативных проектов.")

h("Модуль 10. Сравнение критериев эффективности", 1)
crit_headers = ["Критерий", "Правило", "Сильные стороны", "Ограничения"]
crit_rows = [
    ["ЧДД (NPV)", "ЧДД > 0", "Абсолютный эффект, реинвестирование по d", "Не показывает отдачу на рубль; требует ставку d"],
    ["ВНД (IRR)", "IRR > d", "Наглядна, не требует ставку заранее", "Множественность значений, игнорирует масштаб"],
    ["MIRR", "MIRR > d", "Реалистичное реинвестирование", "Сложнее интерпретируется"],
    ["PI", "PI > 1", "Эффективность капитала, дефицит бюджета", "Сопоставим только при одинаковом масштабе"],
    ["PP / DPP", "PP (DPP) ≤ T", "Простота, ликвидность", "Игнорирует потоки после окупаемости"],
]
make_table(crit_headers, crit_rows, font_size=9)
para("При взаимоисключающих проектах с разным сроком жизни сравнивают эквивалентный годовой аннуитет: EAA = ЧДД × d / (1 − (1 + d)^(−n)), где n — срок жизни проекта. Проект с большим EAA предпочтительнее.")

h("Модуль 11. Комплексный численный пример", 1)
para(f"Исходные данные: ставка дисконтирования d = {d_rate:.0%}; доходы Д = {[fmt_rub(x) for x in D]}; затраты К = {[fmt_rub(x) for x in K]}; чистый поток CF = {[fmt_rub(x) for x in CF]}.")
headers = ["Шаг", "Д_i", "К_i", "CF_i", "(1+d)^(i−1)", "Диск. поток", "Накопл. ЧДД"]
rows = []
cumulative = 0.0
for i, (di, ki, cf) in enumerate(zip(D, K, CF), start=1):
    factor = (1 + d_rate) ** (i - 1)
    disc_flow = cf / factor
    cumulative += disc_flow
    rows.append([
        i,
        fmt_rub(di),
        fmt_rub(ki),
        fmt_rub(cf),
        f"{factor:.4f}",
        fmt_rub(disc_flow),
        fmt_rub(cumulative),
    ])
make_table(headers, rows, font_size=10)
para(f"Результаты расчёта: ЧДД ≈ {fmt_rub(NPV_val)} руб.; ВНД (IRR) ≈ {IRR_val:.2%}; MIRR ≈ {MIRR_val:.2%}; PI ≈ {PI_val:.2f}; PP ≈ {PP_val:.2f} шага; DPP ≈ {DPP_val:.2f} шага.")

h("Модуль 12. Графическая интерпретация", 1)
doc.add_picture(img_bep, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para("Рис. 1. Точка безубыточности: зона убытка (красным) и зона прибыли (зелёным).", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

doc.add_picture(img_tree, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para("Рис. 2. Дерево решений с вероятными исходами и ожидаемым ЧДД.", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

doc.add_picture(img_mc, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para(f"Рис. 3. Распределение ЧДД по методу Монте-Карло ({fmt_rub(N_SIM, 0)} симуляций, разброс параметров ±20%); вертикальные линии — ноль и базовый ЧДД.", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

doc.add_picture(img_profile, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para("Рис. 4. Профиль ЧДД(d). Пересечение кривой с осью абсцисс соответствует решению уравнения ЧДД = 0, то есть IRR.", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

doc.add_picture(img_cum, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para("Рис. 5. Дисконтированные потоки и накопленный чистый дисконтированный доход по шагам.", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

h("Модуль 13. Анализ чувствительности", 1)
para("Для оценки устойчивости проекта варьируются ключевые параметры: ставка дисконтирования (например, 8%, 12%, 16%, 20%, 25%), капитальные вложения (±10%, ±20%) и цены или выручка (±10%, ±20%).")
para("Проект считается устойчивым, если при умеренных отклонениях ЧДД остаётся положительным, а запас прочности по IRR составляет не менее 15–20% относительно требуемой ставки.")

sens_headers = ["Сценарий", "ЧДД, руб.", "Вывод"]
sens_rows = []
for name, v in scenarios:
    verdict = "эффективен" if v > 0 else ("нулевой" if abs(v) < 1e-6 else "убыточен")
    sens_rows.append([name, fmt_rub(v), verdict])
make_table(sens_headers, sens_rows, font_size=10)

doc.add_picture(img_sens, width=Inches(6.0))
doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
para("Рис. 6. ЧДД при изменении ставки дисконтирования, капитальных вложений и выручки.", first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER)

h("Модуль 14. Реализация на Python", 1)
para("Класс InvestmentProject реализует расчёт NPV, IRR, MIRR, PI, PP и DPP, а также формирование сводки показателей; отдельные функции считают точку безубыточности и ожидаемый ЧДД по дереву решений.")

code_block('''from dataclasses import dataclass
from typing import List, Optional
import math

@dataclass
class InvestmentProject:
    """Инвестиционный проект с денежными потоками по шагам.

    incomes/costs — массивы притоков и оттоков; шаг 1 соответствует
    начальному моменту (степень дисконтирования i - 1).
    """
    name: str
    incomes: List[float]
    costs: List[float]
    rate: float

    def __post_init__(self):
        if len(self.incomes) != len(self.costs):
            raise ValueError("Длины массивов не совпадают")
        if not self.incomes:
            raise ValueError("Массивы не могут быть пустыми")
        self.n = len(self.incomes)
        self.cash_flows = [d - k for d, k in zip(self.incomes, self.costs)]

    def discount_factor(self, step: int) -> float:
        return (1.0 + self.rate) ** (step - 1)

    def npv_at(self, d: float) -> float:
        return sum(cf / ((1.0 + d) ** idx)
                   for idx, cf in enumerate(self.cash_flows))

    def npv(self) -> float:
        return self.npv_at(self.rate)

    def irr(self, low=-0.99, high=10.0, tol=1e-8, max_iter=2000) -> float:
        """ВНД методом бисекции (для классического потока)."""
        f_low, f_high = self.npv_at(low), self.npv_at(high)
        if f_low * f_high > 0:
            raise ValueError("IRR не локализован")
        for _ in range(max_iter):
            mid = (low + high) / 2.0
            f_mid = self.npv_at(mid)
            if abs(f_mid) < tol:
                return mid
            if f_low * f_mid < 0:
                high = mid
            else:
                low = mid
                f_low = f_mid
        return (low + high) / 2.0

    def mirr(self, reinvest_rate: Optional[float] = None) -> float:
        """MIRR: реинвестирование по ставке r (по умолчанию — ставка проекта).

        Положительные потоки приводятся к последнему шагу (степень
        n - 1 - idx), отрицательные — к нулевому шагу.
        """
        r = self.rate if reinvest_rate is None else reinvest_rate
        fv_pos = sum(cf * ((1.0 + r) ** (self.n - 1 - idx))
                     for idx, cf in enumerate(self.cash_flows) if cf > 0)
        pv_neg = sum(cf / ((1.0 + r) ** idx)
                     for idx, cf in enumerate(self.cash_flows) if cf < 0)
        if pv_neg == 0:
            raise ZeroDivisionError("Нет отрицательных потоков")
        return (fv_pos / (-pv_neg)) ** (1.0 / (self.n - 1)) - 1.0

    def pi(self) -> float:
        pv_in = sum(x / self.discount_factor(i)
                    for i, x in enumerate(self.incomes, start=1))
        pv_out = sum(x / self.discount_factor(i)
                     for i, x in enumerate(self.costs, start=1))
        return pv_in / pv_out if pv_out else math.inf

    def _payback(self, discounted: bool) -> Optional[float]:
        """Общий расчёт срока окупаемости (PP или DPP)."""
        cum = 0.0
        for i, cf in enumerate(self.cash_flows, start=1):
            prev = cum
            flow = cf if not discounted else cf / self.discount_factor(i)
            cum += flow
            if cum >= 0:
                return 0.0 if i == 1 else (i - 1) + (-prev) / (cum - prev)
        return None

    def payback(self) -> Optional[float]:
        """Простой (недисконтированный) срок окупаемости PP."""
        return self._payback(discounted=False)

    def dpp(self) -> Optional[float]:
        """Дисконтированный срок окупаемости DPP."""
        return self._payback(discounted=True)

    def summary(self) -> dict:
        """Сводка ключевых показателей проекта."""
        return {
            "NPV": self.npv(),
            "IRR": self.irr(),
            "MIRR": self.mirr(),
            "PI": self.pi(),
            "PP": self.payback(),
            "DPP": self.dpp(),
        }


def breakeven_units(price: float, var_cost: float, fixed_costs: float) -> float:
    """Точка безубыточности, шт.: BEP = F / (P - VC)."""
    contribution = price - var_cost
    if contribution <= 0:
        raise ValueError("Цена должна превышать переменные затраты на единицу")
    return fixed_costs / contribution


def expected_npv(branches: list[tuple[float, float]]) -> float:
    """Ожидаемый ЧДД по дереву решений: [(вероятность, ЧДД), ...]."""
    total_p = sum(p for p, _ in branches)
    if abs(total_p - 1.0) > 1e-9:
        raise ValueError("Сумма вероятностей должна равняться 1")
    return sum(p * v for p, v in branches)


def monte_carlo_npv(base_incomes, base_costs, rate, n_sims=10_000,
                    spread=0.20, seed=42):
    """Имитационное моделирование Монте-Карло.

    Выручка и затраты на каждом шаге умножаются на случайный коэффициент
    из диапазона (1 - spread; 1 + spread). Возвращает массив ЧДД.
    """
    import random
    rng = random.Random(seed)
    results = []
    for _ in range(n_sims):
        cf = [di * rng.uniform(1 - spread, 1 + spread)
              - ki * rng.uniform(1 - spread, 1 + spread)
              for di, ki in zip(base_incomes, base_costs)]
        results.append(sum(c / ((1.0 + rate) ** i)
                           for i, c in enumerate(cf)))
    return results
''')

# =========================================================
# 6. Практикум
# =========================================================
h("Модуль 15. Практикум: задания для самопроверки", 1)
tasks = [
    "Для потока [-50 000; 20 000; 25 000; 20 000] при ставке d = 10% рассчитайте чистый дисконтированный доход.",
    "Найдите IRR для потока из задания 1 и сравните его с требуемой ставкой 10%.",
    "При a = 6%, b = 5%, c = 4% определите d = a + b + c. Оцените проект из задания 1 при полученной ставке.",
    "Проект A требует 1 млн руб. и имеет IRR 30%; проект B требует 5 млн руб. и имеет IRR 22%. Какой проект выбрать при d = 15% и отсутствии ограничений по капиталу?",
    f"На сколько процентов может снизиться доход на 4-м шаге комплексного примера (d = {d_rate:.0%}), чтобы ЧДД стал равен нулю?",
    f"Рассчитайте индекс доходности PI для потока из задания 1 при d = 10%.",
    f"Рассчитайте дисконтированный срок окупаемости DPP для потока из задания 1 при d = 10%.",
    f"Рассчитайте MIRR для потока из задания 1 при ставке реинвестирования 10%.",
    f"Определите точку безубыточности при цене {BE9_PRICE:.0f} руб./шт., переменных затратах {BE9_VAR:.0f} руб./шт. и постоянных затратах {fmt_rub(BE9_FIX, 0)} руб./год. Оцените запас прочности при плановом объёме {fmt_rub(BE9_PLAN, 0)} шт.",
]
for t in tasks:
    bullet(t)

h("Краткие ответы", 2)
para(f"1. ЧДД ≈ {fmt_rub(EX_NPV)} руб. ({'> 0' if EX_NPV > 0 else '≤ 0'}), проект {'эффективен' if EX_NPV > 0 else 'неэффективен'}.")
para(f"2. IRR ≈ {EX_IRR:.1%}, что {('превышает' if EX_IRR > 0.10 else 'ниже')} ставку 10%.")
para(f"3. d = 15%; ЧДД пересчитан при новой ставке и составил ≈ {fmt_rub(EX_NPV_15)} руб. — проект при требуемой ставке 15% уже неэффективен, хотя при 10% он имел положительный ЧДД.")
para("4. При отсутствии ограничений по капиталу ориентируются на абсолютный прирост стоимости (NPV); как правило, выбирается проект B.")
para(f"5. Допустимое снижение дохода на 4-м шаге составляет примерно {fmt_rub(margin_rub, 0)} руб., или около {margin_pct:.0%} от исходных {fmt_rub(D[3], 0)} руб.")
para(f"6. PI ≈ {EX_PI:.2f} > 1 — проект эффективен; на каждый рубль дисконтированных оттоков приходится {EX_PI:.2f} руб. дисконтированных притоков.")
para(f"7. DPP ≈ {EX_DPP:.2f} шага (против простого PP ≈ {find_payback(EX_CF):.2f} шага): дисконтирование удлинило окупаемость, как и ожидается.")
para(f"8. MIRR ≈ {EX_MIRR:.2%} — ставка реинвестирования 10% ниже IRR потока ({EX_IRR:.1%}), поэтому MIRR меньше IRR.")
para(f"9. BEP = {fmt_rub(BE9_units, 0)} шт./год; запас прочности при плане {fmt_rub(BE9_PLAN, 0)} шт. составляет {BE9_MOS:.0%}.")

h("Пошаговые решения", 2)
para("Задание 1. Дисконтируем потоки: −50 000 + 20 000/1,1 + 25 000/1,1² + 20 000/1,1³ = "
     f"−50 000 + {fmt_rub(20000/1.1)} + {fmt_rub(25000/1.21)} + {fmt_rub(20000/1.331)} = {fmt_rub(EX_NPV)} руб.")
para("Задание 2. IRR — корень уравнения ЧДД(d) = 0; методом бисекции получено IRR ≈ "
     f"{EX_IRR:.2%} > 10%, значит проект окупает капитал и при требуемой ставке 10%.")
para("Задание 3. d = 6% + 5% + 4% = 15%. ЧДД(15%) = −50 000 + 20 000/1,15 + 25 000/1,15² + 20 000/1,15³ = "
     f"{fmt_rub(EX_NPV_15)} руб. < 0 — при ставке 15% проект уже неэффективен.")
para("Задание 4. Точные ЧДД проектов неизвестны (нет детализации потоков), поэтому решение принимается по правилу NPV: "
     "при отсутствии ограничений по капиталу выбирается проект с большим абсолютным приростом стоимости. "
     "При сопоставимых профилях потоков более крупный проект B с IRR 22% при d = 15%, как правило, даёт больший NPV, чем проект A.")
para(f"Задание 5. ЧДД обнулится, если дисконтированный доход 4-го шага уменьшится на ЧДД, приведённый к моменту 4-го шага: "
     f"{fmt_rub(NPV_val)} × 1,12³ = {fmt_rub(margin_rub, 0)} руб., то есть на {margin_pct:.0%} от {fmt_rub(D[3], 0)} руб.")
para(f"Задание 6. PV(притоки) = 20 000/1,1 + 25 000/1,1² + 20 000/1,1³ = {fmt_rub(EX_PI * 50000)} руб.; "
     f"PV(оттоки) = 50 000 руб. PI = {fmt_rub(EX_PI * 50000)} / 50 000 = {EX_PI:.3f}.")
para(f"Задание 7. Накопленный дисконтированный поток: шаг 1: −50 000; шаг 2: {fmt_rub(-50000 + 20000/1.1)}; "
     f"шаг 3: {fmt_rub(-50000 + 20000/1.1 + 25000/1.21)}; шаг 4: {fmt_rub(EX_NPV)}. "
     f"Смена знака между шагами 3 и 4: DPP = 3 + {fmt_rub(abs(-50000 + 20000/1.1 + 25000/1.21))} / {fmt_rub(20000/1.331)} = {EX_DPP:.2f} шага.")
para(f"Задание 8. FV(притоков) = 20 000×1,1² + 25 000×1,1 + 20 000 = {fmt_rub(20000*1.21 + 25000*1.1 + 20000, 0)} руб.; "
     f"PV(оттоков) = 50 000 руб. MIRR = ({fmt_rub(20000*1.21 + 25000*1.1 + 20000, 0)} / 50 000)^(1/3) − 1 = {EX_MIRR:.2%}. "
     f"MIRR меньше IRR ({EX_IRR:.1%}), так как реинвестирование идёт по консервативной ставке 10%.")
para(f"Задание 9. Маржинальный доход = {BE9_PRICE:.0f} − {BE9_VAR:.0f} = {BE9_PRICE - BE9_VAR:.0f} руб./шт.; "
     f"BEP = {fmt_rub(BE9_FIX, 0)} / {BE9_PRICE - BE9_VAR:.0f} = {fmt_rub(BE9_units, 0)} шт./год. "
     f"Запас прочности = ({fmt_rub(BE9_PLAN, 0)} − {fmt_rub(BE9_units, 0)}) / {fmt_rub(BE9_PLAN, 0)} = {BE9_MOS:.0%}.")

h("Тест самопроверки", 2)
quiz = [
    ("1. Проект принимается, если:", ["а) ЧДД < 0", "б) ЧДД > 0", "в) ЧДД = 0"]),
    ("2. IRR — это ставка, при которой:", ["а) ЧДД максимален", "б) ЧДД равен нулю", "в) PI равен нулю"]),
    ("3. При конфликте NPV и IRR приоритет отдаётся:", ["а) IRR", "б) NPV", "в) обоим поровну"]),
    ("4. PI > 1 означает, что:", ["а) притоки превышают оттоки", "б) оттоки превышают притоки", "в) проект убыточен"]),
    ("5. DPP по сравнению с PP:", ["а) всегда больше или равен", "б) всегда меньше", "в) может быть любым"]),
]
for q, opts in quiz:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run(q)
    r.bold = True
    r.font.name = "Times New Roman"
    r.font.size = Pt(12)
    force_tnr(r)
    for opt in opts:
        bullet(opt)
para("Ответы: 1 — б; 2 — б; 3 — б; 4 — а; 5 — а.", bold=True)

# =========================================================
# 7. Справочные материалы
# =========================================================
h("Глоссарий", 1)
glossary = [
    ("Дисконтирование", "Приведение разновременных платежей к единому моменту времени по ставке d."),
    ("ЧДД (NPV)", "Чистый дисконтированный доход — сумма дисконтированных чистых потоков проекта."),
    ("ВНД (IRR)", "Внутренняя норма доходности — ставка, при которой ЧДД равен нулю."),
    ("MIRR", "Модифицированная ВНД — учитывает реинвестирование притоков по заданной ставке."),
    ("PI", "Индекс доходности — отношение дисконтированных притоков к дисконтированным оттокам."),
    ("PP", "Простой срок окупаемости — момент покрытия недисконтированных вложений."),
    ("DPP", "Дисконтированный срок окупаемости — момент покрытия вложений с учётом дисконтирования."),
    ("WACC", "Средневзвешенная стоимость капитала."),
    ("EBITDA", "Прибыль до процентов, налогов и амортизации."),
    ("Налоговый щит", "Экономия по налогу от вычета амортизации: Амортизация × T."),
    ("OCF", "Операционный денежный поток — денежный поток от текущей деятельности."),
    ("BEP", "Точка безубыточности — объём выпуска с нулевой прибылью."),
    ("EAA", "Эквивалентный годовой аннуитет — сравнение проектов с разным сроком жизни."),
    ("CAPEX / OPEX", "Капитальные / операционные затраты."),
]
for term, definition in glossary:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r1 = p.add_run(term + " — ")
    r1.bold = True
    r1.font.name = "Times New Roman"
    r1.font.size = Pt(12)
    force_tnr(r1)
    r2 = p.add_run(definition)
    r2.font.name = "Times New Roman"
    r2.font.size = Pt(12)
    force_tnr(r2)

h("Сводная таблица формул", 1)
formula_headers = ["Показатель", "Формула"]
formula_rows = [
    ["Коэффициент дисконтирования", "k_d = 1 / (1 + d)^t"],
    ["ЧДД (NPV)", "Σ CF_i / (1 + d)^(i−1)"],
    ["ВНД (IRR)", "ЧДД(d*) = 0"],
    ["MIRR", "(FV(притоки) / (−PV(оттоки)))^(1/(n−1)) − 1"],
    ["Индекс доходности (PI)", "PV(притоки) / PV(оттоки)"],
    ["Простой срок окупаемости (PP)", "min t: Σ CF_i ≥ 0"],
    ["Дисконтированный срок (DPP)", "min t: Σ CF_i/(1+d)^(i−1) ≥ 0"],
    ["WACC", "w_d·k_d·(1−T) + w_e·k_e"],
    ["CAPM", "k_e = R_f + β·(R_m − R_f)"],
    ["Операционный поток (OCF)", "EBITDA·(1−T) + Амортизация·T"],
    ["Точка безубыточности (BEP)", "F / (P − VC)"],
    ["Запас прочности", "(Q_план − BEP) / Q_план"],
    ["Эквивалентный аннуитет (EAA)", "ЧДД·d / (1 − (1+d)^(−n))"],
]
make_table(formula_headers, formula_rows, font_size=10)

h("Список литературы", 1)
literature = [
    "Брейли Р., Майерс С., Прентис В. Принципы корпоративных финансов. — М.: БИНОМ. Лаборатория знаний.",
    "Валиахметов Р.Г., Галиахметова Л.Р. Инвестиционные проекты: техника оценки и оптимизация структуры. — М.: Дело.",
    "Мазилкина И.М., Сычуева Е.В. Инвестиции и инвестиционный анализ. — М.: ИНФРА-М.",
]
for i, src in enumerate(literature, start=1):
    bullet(f"{i}. {src}")

h("Приложение. Чек-лист аналитика и типичные ошибки", 1)
para("Чек-лист: проверка релевантности потоков; учёт налогов, амортизации, оборотного капитала и ликвидационной стоимости; согласованность ставки по валюте, инфляции и риску; проверка знаков потоков на риск множественных IRR; анализ чувствительности и запаса прочности; приоритет NPV при конфликте критериев.")
para("Типичные ошибки: дисконтирование стартовых вложений как шага t = 1 вместо t = 0; смешение номинальных и реальных величин; включение невозвратных затрат; игнорирование прироста оборотного капитала; слепое доверие IRR при знакопеременных потоках; отсутствие анализа безубыточности и риска.")

# =========================================================
# 8. Сохранение
# =========================================================
out_dir = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(out_dir, "Оценка_инвестиционных_проектов_Учебное_пособие.docx")
doc.save(out)
print(f"Документ создан: {out}")
print(f"ЧДД = {fmt_rub(NPV_val)} руб., IRR = {IRR_val:.2%}, MIRR = {MIRR_val:.2%}, "
      f"PI = {PI_val:.2f}, PP = {PP_val:.2f}, DPP = {DPP_val:.2f}")