"""Editable, 16:9 progress slides from the same evidence used by the reader."""
from __future__ import annotations

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt
from reporting import DATA_ROLES, palette_role

INK = "16313A"
TEAL = "116A64"


def text(slide, value, x, y, w, h, size, *, bold=False, color=INK):
    frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    frame.text = value
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.name = "Arial"
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = RGBColor.from_string(color)
            east = OxmlElement("a:ea")
            east.set("typeface", "Microsoft YaHei")
            run._r.get_or_add_rPr().append(east)


def plot(slide, section):
    spec, table = section["comparison"], section["table"]
    data = CategoryChartData()
    data.categories = [row[0] for row in table[1:]]
    for col, label in enumerate(table[0][1:], 1):
        data.add_series(label, [float(row[col]) for row in table[1:]])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(.88), Inches(2.00),
                                   Inches(11.6), Inches(4.07), data).chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(16)
    chart.value_axis.tick_labels.font.size = Pt(13)
    chart.category_axis.tick_labels.font.size = Pt(14)
    chart.value_axis.has_title = True
    chart.value_axis.axis_title.text_frame.text = spec["unit"]
    numbers = [float(v) for row in table[1:] for v in row[1:]]
    if min(numbers) >= 0:
        chart.value_axis.minimum_scale = 0
    elif max(numbers) <= 0:
        chart.value_axis.maximum_scale = 0
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.show_value = True
    plot.data_labels.font.size = Pt(14)
    for series, role in zip(chart.series, DATA_ROLES):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = RGBColor.from_string(palette_role(role).lstrip("#"))


def write_slides(directory, brief, period, sections, sources):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    deck.core_properties.title = brief["title"]

    def page(title):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        text(slide, period, .68, .32, 12, .44, 13, color=TEAL)
        text(slide, title, .64, .93, 12, .94, 32, bold=True)
        return slide

    overview = page(brief["title"])
    text(overview, brief["tldr"], .68, 2.05, 12, 2.0, 24)
    text(overview, "适用范围", .68, 4.28, 12, .36, 16, bold=True, color=TEAL)
    if brief.get("next_step"):
        text(overview, brief["limits"], .68, 4.75, 5.75, 2.14, 19)
        text(overview, "下一步", 6.9, 4.28, 5.7, .36, 16, bold=True, color=TEAL)
        text(overview, brief["next_step"], 6.9, 4.75, 5.72, 2.14, 19)
    else:
        text(overview, brief["limits"], .68, 4.75, 12, 1.85, 19)
    overview.notes_slide.notes_text_frame.text = "\n".join([brief["question"], brief["method"], *sources])
    for block in sections:
        slide = page(block["heading"])
        details = []
        if "image" in block:
            path = directory / block["image"]
            with Image.open(path) as img:
                w, h = img.size
            scale = min(11.4 / w, 4.03 / h)
            slide.shapes.add_picture(str(path), Inches((13.333-w*scale)/2), Inches(2.0),
                                     width=Inches(w*scale), height=Inches(h*scale))
            caption = block["figure"]["caption"]
        elif "table" in block:
            plot(slide, block)
            spec = block["comparison"]
            caption = spec["caption"]
            details = [block["source_location"], f"{spec['value_column']} ({spec['unit']})",
                       *(f"{s['label']}: {spec['series_column']}={s['key']}" for s in spec["series"]),
                       *(r["label"] + ": " + ", ".join(f"{k}={v}" for k, v in r["where"].items())
                         for r in spec["rows"])]
        else:
            text(slide, block["text"], .72, 2.13, 11.9, 4.25, 23)
            caption = ""
        if caption:
            text(slide, caption, .72, 6.10, 11.9, .65, 17)
        text(slide, block["citation"], .72, 6.94, 11.9, .31, 12, color=TEAL)
        slide.notes_slide.notes_text_frame.text = "\n".join(
            [block["text"], brief["limits"], *block["evidence_ids"], *details, *sources])
    deck.save(directory/"progress.pptx")
