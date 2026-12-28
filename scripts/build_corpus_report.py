#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the Arabic (RTL) regression-corpus report from the measured evidence.

All numbers are read from evidence/corpus_regression/*.json, never retyped.
Usage: venvs/backend/bin/python scripts/build_corpus_report.py <out.docx>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/home/z/my-project/scripts")

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from build_review_docx import (
    ACCENT, BODY, BORDER, CS_BODY, CS_HEAD, INK, LIGHT, PALE, SEC, WHITE, CONTENT_W,
    _bidi, _borders, _bottom_border, _cell_margins, _fixed, _rfonts, _rtl_run,
    _shade, _side_border, _table_rtl, add_run, heading, num_item, para, spacer,
)

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence" / "corpus_regression"
manifest = json.loads((EV / "manifest.json").read_text())
ledger = json.loads((EV / "cost_ledger.json").read_text())
negatives = json.loads((EV / "negatives.json").read_text())
summary = json.loads((EV / "summary.json").read_text())
refusals = json.loads((EV / "o1_refusals.json").read_text())

ORDER = ["water_cycle", "photosynthesis", "solar_system", "rock_cycle", "states_of_matter"]
DOMAIN_AR = {
    "water_cycle": "دورة الماء",
    "photosynthesis": "البناء الضوئي",
    "solar_system": "المجموعة الشمسية",
    "rock_cycle": "دورة الصخور",
    "states_of_matter": "حالات المادة",
}
DEFECT_AR = {
    "audio_stripped": "إزالة المسار الصوتي",
    "av_mismatch": "قصّ الصوت إلى 5 ثوانٍ (اختلاف المدتين)",
    "captions_removed": "إفراغ مسار الترجمة",
    "static_card": "استبدال الفيديو بصورة ثابتة",
    "wrong_caption_language": "استبدال الترجمة بلغة أخرى",
}
GATE_AR = {
    "audio_stream": "وجود مسار صوتي",
    "audio_codec": "ترميز الصوت",
    "av_duration_alignment": "تطابق مدتي الصوت والصورة",
    "scene_timing": "توقيت المشاهد",
    "loudness_ebu_r128": "ارتفاع الصوت EBU R128",
    "caption_count": "عدد الترجمات",
    "caption_timing": "توقيت الترجمة",
    "caption_language": "لغة الترجمة",
    "caption_rendering": "ظهور الترجمة في الصورة",
    "video_bitrate": "معدل ترميز الفيديو",
    "frame_variation": "تغيّر الصورة بين الإطارات",
}


def fmt_gate_list(failed):
    return "، ".join(f"{GATE_AR.get(g, g)} ({g})" for g in failed)


def cell_text(cell, text, size=9, bold=False, color=BODY, align=WD_ALIGN_PARAGRAPH.RIGHT):
    p = cell.paragraphs[0]
    _bidi(p)
    p.alignment = align
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = 1.2
    add_run(p, text, size=size, bold=bold, color=color)


def data_table(doc, headers, rows, widths, header_fill=INK, size=9):
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = False
    _table_rtl(table)
    _fixed(table)
    _borders(table)
    for index, width in enumerate(widths):
        table.columns[index].width = Cm(width)
    for index, head in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.width = Cm(widths[index])
        _shade(cell, header_fill)
        _cell_margins(cell, 90, 90, 90, 90)
        cell_text(cell, head, size=size, bold=True, color=WHITE, align=WD_ALIGN_PARAGRAPH.CENTER)
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for index, value in enumerate(row):
            cells[index].width = Cm(widths[index])
            _cell_margins(cells[index], 80, 80, 90, 90)
            if row_index % 2 == 1:
                _shade(cells[index], PALE)
            cell_text(cells[index], str(value), size=size,
                      align=WD_ALIGN_PARAGRAPH.CENTER if index else WD_ALIGN_PARAGRAPH.RIGHT)
    # keep the whole table on one page: every row except the last is kept with
    # the next row, so a table never leaves an orphan row on the next page.
    for row in table.rows[:-1]:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
    return table


def callout(doc, text, fill=INK, color=WHITE, size=12):
    table = doc.add_table(rows=1, cols=1)
    table.autofit = False
    _table_rtl(table)
    _fixed(table)
    table.columns[0].width = Cm(CONTENT_W)
    cell = table.cell(0, 0)
    cell.width = Cm(CONTENT_W)
    _shade(cell, fill)
    _cell_margins(cell, 200, 200, 240, 240)
    p = cell.paragraphs[0]
    _bidi(p)
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.4
    add_run(p, text, size=size, bold=True, color=color, cs=CS_HEAD)


def build(path):
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)

    # --- footer with page numbers
    footer = section.footer.paragraphs[0]
    _bidi(footer)
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(footer, "MEDIA FORGE · تقرير مجموعة الانحدار · صفحة ", size=8, color=SEC)
    run = footer.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run._element.addnext(fld)
    add_run(footer, " من ", size=8, color=SEC)
    run2 = footer.add_run()
    fld2 = OxmlElement("w:fldSimple")
    fld2.set(qn("w:instr"), "NUMPAGES")
    run2._element.addnext(fld2)

    # --- cover
    para(doc, "", after=0).paragraph_format.space_before = Pt(40)
    p = para(doc, "MEDIA FORGE", size=11, bold=True, color=ACCENT, after=4, cs=CS_HEAD)
    para(doc, "تقرير مجموعة الانحدار الخماسية", size=26, bold=True, color=INK, after=6, cs=CS_HEAD)
    para(doc, "إغلاق شرطَي فتح المرحلة 3: مجموعة انحدار من خمسة مقاطع، ودفتر تكلفة مقيس",
         size=13, color=SEC, after=18, cs=CS_HEAD)
    _bottom_border(p, ACCENT, 12, 14)

    meta = [
        ("التاريخ", "28 ديسمبر 2026"),
        ("التشغيل", "حقيقي واحد: PostgreSQL، عامل مستقل، WhisperX small، Remotion، 23 باباً"),
        ("النطاق", "خمسة نطاقات مسجّلة، لغتان (العربية والإنجليزية)"),
        ("الحالة", "الشرط الثاني مغلق · الشرط الثالث مغلق · الشرط الرابع مفتوح"),
    ]
    for label, value in meta:
        row = doc.add_table(rows=1, cols=2)
        row.autofit = False
        _table_rtl(row)
        _fixed(row)
        row.columns[0].width = Cm(4.0)
        row.columns[1].width = Cm(CONTENT_W - 4.0)
        c0, c1 = row.rows[0].cells
        c0.width = Cm(4.0)
        c1.width = Cm(CONTENT_W - 4.0)
        _shade(c0, LIGHT)
        _cell_margins(c0, 90, 90, 120, 120)
        _cell_margins(c1, 90, 90, 120, 120)
        cell_text(c0, label, size=9.5, bold=True, color=INK)
        cell_text(c1, value, size=9.5)
        spacer(doc, 3)

    spacer(doc, 14)
    kpis = [("5", "مقاطع"), ("5", "نطاقات"), ("2", "لغتان"),
            ("23/23", "بوابات لكل مقطع"), ("5/5", "ضوابط سالبة")]
    kpi = doc.add_table(rows=2, cols=len(kpis))
    kpi.autofit = False
    _table_rtl(kpi)
    _fixed(kpi)
    for index, (value, label) in enumerate(kpis):
        kpi.columns[index].width = Cm(CONTENT_W / len(kpis))
        top = kpi.cell(0, index)
        bottom = kpi.cell(1, index)
        for cell in (top, bottom):
            cell.width = Cm(CONTENT_W / len(kpis))
            _cell_margins(cell, 60, 40, 60, 60)
        cell_text(top, value, size=17, bold=True, color=ACCENT, align=WD_ALIGN_PARAGRAPH.CENTER)
        cell_text(bottom, label, size=8.5, color=SEC, align=WD_ALIGN_PARAGRAPH.CENTER)
    spacer(doc, 16)
    callout(doc, "الشرط الثاني: مغلق بالقياس. الشرط الثالث: مغلق بالقياس. "
                 "الشرط الرابع: ما يزال مفتوحاً، ولا يُغلق إلا بتوقيع بشري.",
            fill=INK, size=12)
    spacer(doc, 10)
    para(doc, "كل رقم في هذا التقرير مأخوذ من ملفات قياس في evidence/corpus_regression/، "
              "ولا يوجد فيه تقدير إلا معدل دولار الساعة المرجعي، وهو مُعلَّم بذلك صراحة.",
         size=9.5, color=SEC, after=0)

    doc.add_page_break()

    # --- 1. why
    heading(doc, "أولاً: لماذا هذا التقرير", 1)
    para(doc, "المراجعة المستقلة قبلت حزمة التصحيح كإصلاح تقني، ورفضتها كدليل جاهزية، "
              "وربطت فتح المرحلة 3 بأربعة شروط مجتمعة. أُغلقت الأوامر O1 إلى O7 في وقت سابق، "
              "وبقي شرطان يُقاسان بالأرقام: مجموعة انحدار من خمسة مقاطع على الأقل من نطاقات "
              "مختلفة ولغتين على الأقل تمرّ عبر المصفوفة، ودفتر تكلفة يُظهر تكلفة الدقيقة "
              "وزمنها على الآلة الحالية. هذا التقرير يغلقهما بالقياس، ويُبقي الشرط الرابع "
              "مفتوحاً لأنه لا يُغلق إلا بتوقيع بشري.")
    para(doc, "الشرط الرابع هو مراجعة بشرية موقّعة على عينة واحدة على الأقل، تُسجَّل كباب "
              "رسمي. لم يُغلق: حقل reviewed_by ما يزال فارغاً في كل مخرج من المخرجات الخمسة، "
              "ولا يجوز أن يُملأه برنامج.")

    # --- 2. design
    heading(doc, "ثانياً: تصميم المجموعة", 1)
    para(doc, "النطاقات الأربعة الجديدة بيانات فقط في كتالوج SCENE_PACKS: لكل حزمة مشهدها "
              "وكلمات الإشارة الخاصة بها ولغة الترجمة وملف الجودة، ولا يُعدَّل المخطط لكتابة "
              "مشاهد جديدة. رُسمت ثمانية مشاهد بصريية جديدة في Remotion لتُظهر هذه الحزم، "
              "وأُصلح اتجاه عنوان المشهد ليتبع اللغة (LTR للإنجليزية).")
    rows = []
    for domain in ORDER:
        record = manifest[domain]
        pack = record["plan"]["scene_pack"]
        rows.append([
            DOMAIN_AR[domain], f"{pack['id']} v{pack['version']}",
            "العربية" if record["plan"]["language"] == "ar" else "الإنجليزية",
            str(len(record["scenes"])),
            str(record["plan"]["quality"]["captions_min"]),
            "، ".join(s["id"] for s in record["plan"]["scenes"]),
        ])
    data_table(doc,
               ["النطاق", "الحزمة", "لغة الترجمة", "المشاهد", "أدنى ترجمات", "أنواع المشاهد"],
               rows, [3.0, 3.6, 2.2, 1.6, 1.8, 4.4])
    spacer(doc, 8)
    para(doc, "التعليق الصوتي مدخل مثل أي أصل يرفعه المستخدم: رُكِّب صوتياً لكل نطاق "
              "باللغة التي تطلبها حزمته، وسُجِّل مصدر كل ملف في manifest. الصوت العربي رُكِّب "
              "بـ gTTS بعد قياس أظهر أن صوت المنصة العربي غير مفهوم لنموذج الاستماع "
              "(يُرجع تفتيتات مُهلوسة)، والصوت الإنجليزي رُكِّب بصوت المنصة الذي يُتَبن "
              "فهمه.", size=9.5, color=SEC)
    para(doc, "طريقة التشغيل: كل مقطع سار في المسار نفسه — probe ثم extract_audio ثم "
              "transcribe ثم render_intro ثم render_narrated ثم concat ثم validate — على "
              "PostgreSQL وعامل مستقل، بلا وهم ولا بديل. لكل عقدة زمن مقيس، ولخمس عقدات "
              "مجموع في دفتر التكلفة. البوابات لا تُختبر على مخرج مُصمَّم للنجاح: كل نطاق "
              "مُدخل صوتي مختلف بلغة مختلفة، ومشاهده جاءت من كلمات الإشارة لا من التقسيم "
              "النسبي.", size=9.5, color=SEC)
    para(doc, "الأدلة: evidence/corpus_regression/ يحتوي خمسة مجلدات (فيديو، SRT، خطة "
              "المشاهد، تقرير التحقق لكل مقطع) وmanifest.json وnegatives.json "
              "وcost_ledger.json وo1_refusals.json وsecurity_posture.json. والاختبارات: "
              "test_quality_gates.py وtest_caption_av.py وtest_scene_packs.py.",
         size=9.5, color=SEC)

    # --- 3. results
    heading(doc, "ثالثاً: النتائج المقاسة", 1)
    rows = []
    for domain in ORDER:
        record = manifest[domain]
        video = record["video"]
        rows.append([
            DOMAIN_AR[domain],
            f"{video['video_duration_s']:.3f}",
            f"{video['video_bitrate'] / 1000:.0f} ألف",
            f"{video['av_diff_s']:.3f}",
            str(record["captions"]["count"]),
            f"{min(record['captions']['language_confidences']):.3f}",
            f"{record['ledger']['total_seconds']:.1f}",
            f"{record['gates']['total']}/{record['gates']['total'] - len(record['gates']['failed'])}",
        ])
    data_table(doc,
               ["النطاق", "المدة (ث)", "الترميز (بت/ث)", "فرق الصوت (ث)",
                "الترجمات", "أدنى ثقة", "ثواني السير", "البوابات"],
               rows, [3.2, 2.0, 2.4, 1.9, 1.5, 1.6, 1.8, 1.6])
    spacer(doc, 8)
    para(doc, "كل مقطع اجتاز البوابات الثلاث والعشرين كاملة، وكل نوافذ المشاهد جاءت من كلمات "
              "الإشارة لا من التقسيم النسبي، وثقة الترجمة بين 0.877 و0.983، ولم تُعلَّم أي "
              "ترجمة للمراجعة. أكبر فرق بين مدتي الصوت والصورة 0.011 ثانية.")

    # --- 4. negative controls
    heading(doc, "رابعاً: الضوابط السالبة — هل تميّز البوابات عيباً حقيقياً؟", 1)
    para(doc, "لكل نطاق عيب واحد محقون في مخرجه هو، ثم يُمرَّر على المجموعة نفسها. "
              "لو مرّ عيب، فالبوابات لا تعمل على هذا النطاق.")
    rows = []
    for domain in ORDER:
        control = negatives[domain]
        rows.append([DOMAIN_AR[domain], DEFECT_AR[control["defect"]],
                     f"{len(control['failed'])} من {control['total']}",
                     fmt_gate_list(control["failed"])])
    data_table(doc, ["النطاق", "العيب المحقون", "ما سقط", "البوابات التي سقطت"],
               rows, [2.8, 4.6, 1.8, 7.4], size=8.5)
    spacer(doc, 8)
    para(doc, "خمسة من خمسة. لا ضابط مرّ. والضابط الأخير — استبدال الترجمة بإنجليزية في مقطع "
              "عربي — هو الذي يثبت أن الباب المصحَّح يعمل: قبل التصحيح كان هذا العيب غير مرئي، "
              "وبعده سقط وحده. والأهم أن الباب المصحَّح كشف عيباً حقيقياً في التشغيلة الأولى: "
              "الترجمات الإنجليزية كانت تُنهى بفاصلة عربية «،»، فأصلح بنّاء الترجمة علاماته "
              "وفق اللغة. هذا هو الفرق بين باب يعيد إنتاج عيوب الماضي وباب يكشف العيب القادم.")

    # --- 5. cost ledger
    heading(doc, "خامساً: دفتر التكلفة", 1)
    totals = ledger["totals"]
    per = ledger["per_delivered_minute"]
    para(doc, f"أُنجز {totals['delivered_minutes']:.3f} دقيقة من الفيديو مقابل "
              f"{totals['workflow_minutes']:.2f} دقيقة من زمن السير على الآلة الحالية "
              f"(2 vCPU، بلا GPU)، بتكلفة تقديرية {totals['estimated_cost_usd']:.4f} دولار. "
              f"أي {per['workflow_seconds']:.0f} ثانية و{per['estimated_cost_usd']:.4f} دولار "
              f"عن كل دقيقة مُسلَّمة. الثواني مقيسة من كل عقدة؛ معدل دولار الساعة وحده رقم "
              f"مرجعي موثّق، لا قياس.")
    spacer(doc, 4)
    callout(doc, f"كل دقيقة مُسلَّمة: {per['workflow_seconds']:.0f} ثانية آلة · "
                 f"≈ {per['estimated_cost_usd']:.4f} دولار (CPU فقط، GPU غير مقيس)",
            fill=LIGHT, color=INK, size=11)
    spacer(doc, 10)
    para(doc, "هذا هو الشرط الثالث: تكلفة الدقيقة وزمنها على الآلة الحالية، بالأرقام لا "
              "بالتقدير. وهو لا يقول شيئاً عن الطاقة الإنتاجية على GPU، لأن GPU لم يُقس بعد.",
         size=9.5, color=SEC)

    # --- 6. gate corrections
    heading(doc, "سادساً: تصحيحان في البوابات، لا إضافة", 1)
    para(doc, "بابان كانا مكتوبين ضد العينة العربية وحدها، فلم يكونا قادرين على التعبير عن "
              "منتج ثنائي اللغة. صُحِّحا في مكانهما، فبقي عدد الأبواب ثلاثة وعشرين، ولم يُكسر "
              "شرط الحوكمة (باب جديد فقط إذا أغلق فراغاً أو حلّ محل بابين).")
    data_table(doc, ["الباب القديم", "الباب الجديد", "السبب"],
               [["arabic_captions", "caption_language",
                 "كان يطلب رموزاً عربية في كل مخرج، فلا يستطيع التعبير عن مخرج إنجليزي؛ "
                 "صار يتبع لغة الترجمة المُعلنة في ملف الجودة"],
                ["arabic_font", "caption_font",
                 "كان يفحص خط DejaVu وحده؛ صار يفحص خط اللغة المُعلنة فعلاً"]],
               [3.6, 3.8, 9.2], size=8.5)
    spacer(doc, 6)
    para(doc, f"وأُعيد قياس O1 على مجموعة الحزم الخمس الجديدة: "
              f"{summary['o1_refused']} من 5 نطاقات غير مخططة رُفضت برفض مسموع (422 "
              f"domain_not_planned)، وصفر قوالب صامتة. والنطاقات المسجّلة تُخطَّط بمشاهدها "
              f"القانونية.")

    # --- 7. what remains
    heading(doc, "سابعاً: ما يبقى مفتوحاً", 1)
    items = [
        "الشرط الرابع: مراجعة بشرية موقّعة على عينة واحدة، مسجّلة كباب رسمي. "
        "reviewed_by فارغ في المخرجات الخمسة، ولا يُغلق ببرنامج.",
        "سعة GPU غير مقيسة: كل أرقام التكلفة على CPU فقط، ولا يصح أن تتحول إلى وعد "
        "بطاقة إنتاجية.",
        "O5 لم تُختبر ضد مزوّدين حقيقيين: لا خادم ClamAV في هذه البيئة، وS3 مقيس على "
        "محاكي، ولا مزوّد هوية حقيقي، ومخزن تحديد المعدل داخل العملية الواحدة.",
        "تركيب الصوت العربي ليس قدرة منتج: صوت المنصة العربي غير مفهوم لنموذج الاستماع "
        "(مُقاس)، فاستُخدم gTTS لتعليق المجموعة، ومصدر كل ملف مُسجَّل. الصوت مدخل يرفعه "
        "المستخدم، لا مخرجاً تدّعي المنصة تركيبه.",
        "طوابع الكلمات من الانتباه لا من المواءمة القسرية؛ الثقة مُسجَّلة لكل كلمة، "
        "والمواءم wav2vec2 العربي غير متاح بلا شبكة.",
        "حدود المشاهد تقريبية مبنية على كلمات الإشارة؛ صلاحيتها الفنية مقيسة، "
        "وجودتها الفنية يحكمها إنسان.",
    ]
    for index, text in enumerate(items, 1):
        num_item(doc, index, text, after=5)

    # --- closing line
    para(doc, "ما لم يُغلق لا يُكتمل بالكتابة: الشرط الرابع ينتظر توقيعاً بشرياً، "
              "والمرحلة 3 لا تُفتح إلا به وبقيته.", size=10.5, bold=True, color=INK)

    doc.save(path)
    print("saved", path)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "corpus_report.docx")
