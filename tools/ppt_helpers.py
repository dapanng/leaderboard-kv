#!/usr/bin/env python3
"""PPT 构建工具：16:9 深色科技风，所有配图仅使用真实截图。"""
import os

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

W, H = Inches(13.333), Inches(7.5)
BG = RGBColor(0x0B, 0x12, 0x20)
PANEL = RGBColor(0x11, 0x1A, 0x2E)
PANEL2 = RGBColor(0x0D, 0x15, 0x26)
LINE = RGBColor(0x23, 0x32, 0x4D)
TEXT = RGBColor(0xE7, 0xF0, 0xFF)
MUTED = RGBColor(0x8F, 0xA3, 0xC4)
ACCENT = RGBColor(0x38, 0xBD, 0xF8)
GREEN = RGBColor(0x34, 0xD3, 0x99)
AMBER = RGBColor(0xFB, 0xBF, 0x24)
RED = RGBColor(0xF8, 0x71, 0x71)
PURPLE = RGBColor(0xA7, 0x8B, 0xFA)
MONO = "Consolas"
FONT = "微软雅黑"


def new_prs():
    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H
    return prs


def slide(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    r.fill.solid()
    r.fill.fore_color.rgb = BG
    r.line.fill.background()
    return s


def rect(s, x, y, w, h, fill=PANEL, line=LINE, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08):
    sh = s.shapes.add_shape(shape, x, y, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            sh.adjustments[0] = radius
        except Exception:
            pass
    return sh


def text(s, x, y, w, h, content, size=16, color=TEXT, bold=False, font=FONT,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.1, margins=(0, 0, 0, 0)):
    box = s.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = margins
    tf.vertical_anchor = anchor
    lines = content.split("\n") if isinstance(content, str) else content
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(0)
        for run in p.runs:
            run.font.name = font
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = color
    return box


def header(s, page, kicker, title, subtitle=None):
    rect(s, Inches(0.55), Inches(0.30), Inches(0.06), Inches(0.62),
         fill=ACCENT, line=None, shape=MSO_SHAPE.RECTANGLE)
    text(s, Inches(0.75), Inches(0.26), Inches(9.6), Inches(0.3), kicker,
         size=10.5, color=MUTED, spacing=1.0)
    text(s, Inches(0.75), Inches(0.47), Inches(11.9), Inches(0.55), title,
         size=25, color=TEXT, bold=True, spacing=1.0)
    if subtitle:
        text(s, Inches(0.78), Inches(1.02), Inches(11.8), Inches(0.3), subtitle,
             size=11.5, color=MUTED)
    line = rect(s, Inches(0.55), Inches(1.28), Inches(12.2), Emu(9525),
                fill=LINE, line=None, shape=MSO_SHAPE.RECTANGLE)
    text(s, Inches(11.6), Inches(7.10), Inches(1.2), Inches(0.25), "%d / 17" % page,
         size=9.5, color=MUTED, align=PP_ALIGN.RIGHT)
    text(s, Inches(0.55), Inches(7.10), Inches(8.5), Inches(0.25),
         "Leaderboard-KV · 分布式系统课程实验 · 选题 3（游戏排行榜）",
         size=9, color=MUTED)


def bullet_list(s, x, y, w, h, items, size=13, color=TEXT, bullet_color=ACCENT,
                gap=7, line_spacing=1.18):
    box = s.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = line_spacing
        p.space_after = Pt(gap)
        r1 = p.add_run()
        r1.text = "● "
        r1.font.size = Pt(size - 3)
        r1.font.color.rgb = bullet_color
        r1.font.name = FONT
        r2 = p.add_run()
        r2.text = item
        r2.font.size = Pt(size)
        r2.font.color.rgb = color
        r2.font.name = FONT
    return box


def image(s, path, x, y, max_w, max_h, border=LINE, caption=None):
    im = Image.open(path)
    ratio = im.width / im.height
    w, h = max_w, int(max_w / ratio)
    if h > max_h:
        h, w = max_h, int(max_h * ratio)
    x = int(x + (max_w - w) / 2)
    y = int(y + (max_h - h) / 2)
    pic = s.shapes.add_picture(path, x, y, width=w, height=h)
    try:
        pic.line.color.rgb = border
        pic.line.width = Pt(0.75)
    except Exception:
        pass
    if caption:
        text(s, x, y + h + Inches(0.05), w, Inches(0.25), caption,
             size=9.5, color=MUTED, align=PP_ALIGN.CENTER)
    return pic


def table(s, data, x, y, w, col_ratios, row_h=Inches(0.34), font_size=10.5,
          header_size=10.5, header_fill=RGBColor(0x17, 0x26, 0x40)):
    rows, cols = len(data), len(data[0])
    shp = s.shapes.add_table(rows, cols, x, y, w, int(row_h * rows))
    tbl = shp.table
    total = sum(col_ratios)
    for j, cr in enumerate(col_ratios):
        tbl.columns[j].width = int(w * cr / total)
    for i in range(rows):
        tbl.rows[i].height = row_h
        for j in range(cols):
            cell = tbl.cell(i, j)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.05)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if i == 0:
                cell.fill.fore_color.rgb = header_fill
            else:
                cell.fill.fore_color.rgb = PANEL2 if i % 2 else RGBColor(0x0A, 0x13, 0x24)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = str(data[i][j])
            p.alignment = PP_ALIGN.LEFT
            for run in p.runs:
                run.font.name = FONT
                run.font.size = Pt(header_size if i == 0 else font_size)
                run.font.bold = i == 0
                run.font.color.rgb = MUTED if i == 0 else TEXT
    return tbl


def codebox(s, x, y, w, h, code, title=None, size=10):
    rect(s, x, y, w, h, fill=RGBColor(0x06, 0x0B, 0x14), line=LINE, radius=0.04)
    if title:
        text(s, x + Inches(0.18), y + Inches(0.10), w - Inches(0.3), Inches(0.25),
             title, size=9.5, color=MUTED, font=MONO)
    text(s, x + Inches(0.18), y + Inches(0.38), w - Inches(0.3), h - Inches(0.45),
         code, size=size, color=RGBColor(0xB6, 0xC8, 0xE6), font=MONO,
         spacing=1.18)


def tag(s, x, y, w, h, label, color=GREEN, fill=None):
    box = rect(s, x, y, w, h, fill=fill or RGBColor(0x0A, 0x13, 0x24), line=color, radius=0.2)
    text(s, x, y, w, h, label, size=10, color=color, bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return box


def notes(s, content):
    s.notes_slide.notes_text_frame.text = content


SHOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "screenshots", "crops")
