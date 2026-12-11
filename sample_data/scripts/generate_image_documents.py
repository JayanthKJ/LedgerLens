"""Generate high-resolution A4 document images grounded strictly in LL-SYNTH-002."""

from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import random
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DATA_DIR = REPO_ROOT / "sample_data"
EXPECTED_DIR = SAMPLE_DATA_DIR / "expected_outputs"
OUT_ROOT = SAMPLE_DATA_DIR / "image_documents"

FONTS_DIR = Path(r"C:\Windows\Fonts")
A4_W, A4_H = 1654, 2339  # 200 DPI A4 portrait (8.27in x 11.69in)


def _font(name: str, size: int) -> ImageFont.ImageFont:
    candidates = [
        FONTS_DIR / name,
        FONTS_DIR / "arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


F = {
    "sans": lambda s: _font("calibri.ttf", s),
    "sans_b": lambda s: _font("calibrib.ttf", s),
    "sans_i": lambda s: _font("calibrii.ttf", s),
    "corp": lambda s: _font("arial.ttf", s),
    "corp_b": lambda s: _font("arialbd.ttf", s),
    "serif": lambda s: _font("georgia.ttf", s),
    "serif_b": lambda s: _font("georgiab.ttf", s),
    "serif_i": lambda s: _font("georgiai.ttf", s),
    "mono": lambda s: _font("consola.ttf", s),
    "mono_b": lambda s: _font("consolab.ttf", s),
    "script": lambda s: _font("segoesc.ttf", s),
}


def fmt_money(val: str | Decimal, currency: str, *, include_symbol: bool = True) -> str:
    d = Decimal(str(val)).quantize(Decimal("0.01"))
    formatted = f"{d:,.2f}"
    if not include_symbol:
        return f"{currency} {formatted}"
    sym = "₹"
    return f"INR {formatted} ({sym}{formatted})"


def fmt_money_compact(val: str | Decimal, currency: str) -> str:
    d = Decimal(str(val)).quantize(Decimal("0.01"))
    return f"INR {d:,.2f}"


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    xy: tuple[int, int],
    max_width: int,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    line_gap: int = 8,
) -> int:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    x, y = xy
    line_h = font.size + line_gap
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill)
        y += line_h
    return y


def draw_right(
    draw: ImageDraw.ImageDraw,
    text: str,
    right_x: int,
    y: int,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
) -> None:
    w = draw.textlength(text, font=font)
    draw.text((right_x - w, y), text, font=font, fill=fill)


def draw_company_mark(draw: ImageDraw.ImageDraw, x: int, y: int, accent: tuple[int, int, int], code: str) -> None:
    # Geometric corporate emblem
    draw.rounded_rectangle([x, y, x + 76, y + 76], radius=12, fill=accent)
    if code == "CA02":
        # Stylized triple-chevron industrial emblem in white
        draw.polygon([(x + 38, y + 14), (x + 62, y + 56), (x + 14, y + 56)], outline=(255, 255, 255), width=4)
        draw.line([(x + 38, y + 26), (x + 38, y + 62)], fill=(255, 255, 255), width=4)
    else:
        # Compass/star emblem for Northstar US
        draw.polygon([(x + 38, y + 12), (x + 48, y + 32), (x + 66, y + 38), (x + 48, y + 46), (x + 38, y + 66), (x + 28, y + 46), (x + 10, y + 38), (x + 28, y + 32)], fill=(255, 255, 255))


def draw_rubber_stamp(
    img: Image.Image,
    label: str,
    sublabel: str,
    center: tuple[int, int],
    color: tuple[int, int, int],
    angle: float = -12.0,
) -> Image.Image:
    stamp_w, stamp_h = 430, 140
    overlay = Image.new("RGBA", (stamp_w, stamp_h), (255, 255, 255, 0))
    d = ImageDraw.Draw(overlay)
    rgba = (*color, 210)
    d.rounded_rectangle([6, 6, stamp_w - 6, stamp_h - 6], radius=14, outline=rgba, width=6)
    d.rounded_rectangle([14, 14, stamp_w - 14, stamp_h - 14], radius=10, outline=(*color, 150), width=2)

    lf = F["corp_b"](42 if len(label) <= 10 else 30)
    lw = d.textlength(label, font=lf)
    d.text(((stamp_w - lw) / 2, 24), label, font=lf, fill=rgba)

    sf = F["mono_b"](20)
    sw = d.textlength(sublabel, font=sf)
    d.text(((stamp_w - sw) / 2, 84), sublabel, font=sf, fill=rgba)

    rot = overlay.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    out = img.convert("RGBA")
    out.alpha_composite(rot, (center[0] - rot.width // 2, center[1] - rot.height // 2))
    return out.convert("RGB")


def draw_signature(draw: ImageDraw.ImageDraw, x: int, y: int, signer: str, role: str) -> None:
    draw.line([(x, y + 62), (x + 340, y + 62)], fill=(90, 100, 115), width=2)
    draw.text((x + 14, y + 10), signer, font=F["script"](32), fill=(26, 48, 102))
    draw.text((x, y + 74), f"Authorized Signatory — {role}", font=F["sans"](18), fill=(90, 100, 115))


def apply_scan_effect(img: Image.Image, seed: int, angle: float) -> Image.Image:
    rng = np.random.default_rng(seed)
    # Warm off-white archival paper background before rotation
    bg_color = (242, 238, 228)
    arr = np.array(img, dtype=np.float32)

    # Slight warm paper cast + subtle top-to-bottom illumination gradient
    grad = np.linspace(1.0, 0.96, A4_H, dtype=np.float32)[:, None, None]
    arr = arr * np.array([0.985, 0.975, 0.945], dtype=np.float32) * grad

    # Mild horizontal fold shadow across middle page
    fold_y = int(A4_H * 0.49)
    for dy in range(-5, 6):
        arr[fold_y + dy] *= 0.965 + abs(dy) * 0.006

    # Subtle paper grain
    noise = rng.normal(0.0, 4.2, size=(A4_H, A4_W, 1)).astype(np.float32)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    textured = Image.fromarray(arr, mode="RGB")

    # Mild scanner rotation + subtle outer edge shadow
    rotated = textured.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=bg_color)
    # Tiny unsharp/soften realism typical of 200 DPI flatbed scan
    rotated = rotated.filter(ImageFilter.GaussianBlur(radius=0.35))
    return rotated


def _palette(style: str) -> dict[str, tuple[int, int, int]]:
    if style == "corporate_navy":
        return {
            "primary": (17, 37, 68),
            "accent": (37, 99, 235),
            "tint": (241, 246, 253),
            "border": (200, 213, 230),
            "ink": (24, 32, 46),
            "muted": (92, 104, 122),
        }
    if style == "editorial_serif":
        return {
            "primary": (35, 35, 42),
            "accent": (124, 45, 18),
            "tint": (250, 247, 244),
            "border": (214, 206, 198),
            "ink": (28, 25, 23),
            "muted": (105, 96, 88),
        }
    if style == "canadian_emerald":
        return {
            "primary": (13, 62, 52),
            "accent": (16, 120, 96),
            "tint": (240, 249, 246),
            "border": (190, 222, 212),
            "ink": (18, 38, 34),
            "muted": (82, 108, 102),
        }
    # erp_ledger_box
    return {
        "primary": (30, 41, 59),
        "accent": (71, 85, 105),
        "tint": (245, 247, 250),
        "border": (160, 174, 192),
        "ink": (15, 23, 42),
        "muted": (78, 90, 108),
    }


def render_invoice_image(
    inv: dict[str, Any],
    seller: dict[str, str],
    customer: dict[str, str],
    *,
    style: str,
    scanned: bool,
    scan_angle: float,
    seed: int,
) -> Image.Image:
    pal = _palette(style)
    img = Image.new("RGB", (A4_W, A4_H), (255, 255, 255))
    d = ImageDraw.Draw(img)

    curr = inv["currency"]
    ml, mr = 96, A4_W - 96
    cw = mr - ml

    # --- Header styles ---
    if style == "corporate_navy":
        d.rectangle([0, 0, A4_W, 250], fill=pal["primary"])
        draw_company_mark(d, ml, 66, pal["accent"], inv["business_code"])
        d.text((ml + 98, 66), seller["name"], font=F["corp_b"](32), fill=(255, 255, 255))
        d.text((ml + 98, 112), seller["address"], font=F["sans"](21), fill=(208, 221, 240))
        d.text((ml + 98, 144), f"Tax ID: {seller['tax_id']}   |   Entity: {inv['business_code']}", font=F["mono"](19), fill=(180, 202, 232))
        draw_right(d, "COMMERCIAL INVOICE", mr, 68, F["corp_b"](40), (255, 255, 255))
        draw_right(d, f"INVOICE # {inv['invoice_number']}", mr, 126, F["mono_b"](26), (147, 197, 253))
        y = 295

    elif style == "editorial_serif":
        d.rectangle([0, 0, 26, A4_H], fill=pal["accent"])
        d.text((ml, 78), seller["name"], font=F["serif_b"](36), fill=pal["primary"])
        d.text((ml, 128), seller["address"], font=F["serif"](20), fill=pal["muted"])
        d.text((ml, 160), f"Tax Identifier: {seller['tax_id']}", font=F["mono"](19), fill=pal["muted"])
        draw_right(d, "TAX INVOICE", mr, 74, F["serif_b"](44), pal["accent"])
        draw_right(d, f"Ref: {inv['invoice_number']}", mr, 134, F["mono_b"](26), pal["primary"])
        d.line([(ml, 212), (mr, 212)], fill=pal["accent"], width=4)
        y = 248

    elif style == "canadian_emerald":
        d.rectangle([ml, 64, mr, 250], fill=pal["tint"], outline=pal["primary"], width=3)
        draw_company_mark(d, ml + 28, 92, pal["primary"], "CA02")
        d.text((ml + 124, 86), seller["name"], font=F["corp_b"](30), fill=pal["primary"])
        d.text((ml + 124, 128), seller["address"], font=F["sans"](20), fill=pal["ink"])
        d.text((ml + 124, 158), f"GST/HST BN: {seller['tax_id']}", font=F["mono"](19), fill=pal["muted"])
        draw_right(d, "INVOICE / FACTURE", mr - 28, 90, F["corp_b"](34), pal["primary"])
        draw_right(d, f"{inv['invoice_number']}  [{curr}]", mr - 28, 140, F["mono_b"](26), pal["accent"])
        y = 290

    else:  # erp_ledger_box
        d.rectangle([ml, 64, mr, 232], outline=pal["primary"], width=3)
        d.line([(ml + cw * 0.56, 64), (ml + cw * 0.56, 232)], fill=pal["primary"], width=2)
        d.text((ml + 24, 82), seller["name"].upper(), font=F["corp_b"](26), fill=pal["primary"])
        d.text((ml + 24, 122), seller["address"], font=F["sans"](19), fill=pal["ink"])
        d.text((ml + 24, 156), f"Reg: {seller['tax_id']} | Plant/Code: {inv['business_code']}", font=F["mono"](18), fill=pal["muted"])
        rx = int(ml + cw * 0.56) + 24
        d.text((rx, 80), "BILLING DOCUMENT (RV)", font=F["mono_b"](22), fill=pal["primary"])
        d.text((rx, 118), f"Invoice No: {inv['invoice_number']}", font=F["mono_b"](26), fill=pal["ink"])
        d.text((rx, 158), f"ERP Doc ID: {inv['doc_id']}   FY: {inv['business_year']}", font=F["mono"](19), fill=pal["muted"])
        y = 268

    # --- Bill To & Remit To side-by-side cards ---
    box_h = 205
    half_w = (cw - 32) // 2
    d.rounded_rectangle([ml, y, ml + half_w, y + box_h], radius=6, fill=pal["tint"], outline=pal["border"], width=2)
    d.rounded_rectangle([ml + half_w + 32, y, mr, y + box_h], radius=6, fill=(252, 253, 255), outline=pal["border"], width=2)

    d.text((ml + 22, y + 18), "BILL TO (CUSTOMER)", font=F["corp_b"](18), fill=pal["accent"])
    d.text((ml + 22, y + 50), customer["legal_name"], font=F["corp_b"](25), fill=pal["ink"])
    d.text((ml + 22, y + 86), f"Customer ID: {inv['customer_id']}", font=F["mono_b"](21), fill=pal["primary"])
    draw_wrapped(d, customer["address"], (ml + 22, y + 122), half_w - 44, F["sans"](20), pal["muted"])

    rx2 = ml + half_w + 54
    d.text((rx2, y + 18), "REMIT PAYMENT TO", font=F["corp_b"](18), fill=pal["accent"])
    d.text((rx2, y + 50), seller["name"], font=F["corp_b"](24), fill=pal["ink"])
    d.text((rx2, y + 86), seller["bank_name"], font=F["sans"](21), fill=pal["ink"])
    d.text((rx2, y + 122), seller["routing_label"], font=F["mono"](19), fill=pal["muted"])
    d.text((rx2, y + 154), f"Payable Currency: {curr}", font=F["mono_b"](19), fill=pal["primary"])
    y += box_h + 34

    # --- Metadata Strip ---
    meta_fields = [
        ("INVOICE NUMBER", inv["invoice_number"]),
        ("ERP DOC ID", inv["doc_id"]),
        ("ISSUE DATE", inv["issue_date"]),
        ("POSTING DATE", inv["posting_date"]),
        ("DUE DATE", inv["due_date"]),
        ("TERMS", inv["cust_payment_terms"]),
        ("CURRENCY", curr),
    ]
    col_w = cw // len(meta_fields)
    d.rectangle([ml, y, mr, y + 104], outline=pal["border"], width=2)
    d.rectangle([ml, y, mr, y + 42], fill=pal["tint"], outline=pal["border"], width=2)
    for idx, (lbl, val) in enumerate(meta_fields):
        cx = ml + idx * col_w
        if idx > 0:
            d.line([(cx, y), (cx, y + 104)], fill=pal["border"], width=2)
        d.text((cx + 12, y + 11), lbl, font=F["corp_b"](15), fill=pal["muted"])
        d.text((cx + 12, y + 58), str(val), font=F["mono_b"](21), fill=pal["ink"])
    y += 140

    # --- Line Items Table ---
    cols = [
        ("#", 70, "left"),
        ("DESCRIPTION OF GOODS / SERVICES", 660, "left"),
        ("QTY", 130, "right"),
        ("UNIT PRICE", 280, "right"),
        ("LINE TOTAL", cw - (70 + 660 + 130 + 280), "right"),
    ]
    hdr_h = 54
    d.rectangle([ml, y, mr, y + hdr_h], fill=pal["primary"])
    cx = ml
    for title, w, align in cols:
        if align == "right":
            draw_right(d, title, cx + w - 18, y + 16, F["corp_b"](18), (255, 255, 255))
        else:
            d.text((cx + 18, y + 16), title, font=F["corp_b"](18), fill=(255, 255, 255))
        cx += w
    y += hdr_h

    for row_idx, item in enumerate(inv["line_items"], start=1):
        row_h = 74
        bg = (255, 255, 255) if row_idx % 2 == 1 else pal["tint"]
        d.rectangle([ml, y, mr, y + row_h], fill=bg, outline=pal["border"], width=1)
        vals = [
            f"{row_idx:02d}",
            item["description"],
            str(item["quantity"]),
            fmt_money_compact(item["unit_price"], curr),
            fmt_money_compact(item["line_total"], curr),
        ]
        cx = ml
        for (_, w, align), val in zip(cols, vals):
            font_use = F["sans"](22) if align == "left" and len(val) > 8 else F["mono"](21)
            if align == "right":
                draw_right(d, val, cx + w - 18, y + 24, font_use, pal["ink"])
            else:
                d.text((cx + 18, y + 24), val, font=font_use, fill=pal["ink"])
            cx += w
        y += row_h

    y += 42

    # --- Totals Summary Box + Left Notes ---
    sum_w = 680
    sx = mr - sum_w
    totals_rows = [
        ("Subtotal", fmt_money_compact(inv["subtotal_amount"], curr)),
        (seller["tax_label"], fmt_money_compact(inv["tax_amount"], curr)),
    ]
    for lbl, val in totals_rows:
        d.rectangle([sx, y, mr, y + 58], fill=(250, 251, 253), outline=pal["border"], width=2)
        d.text((sx + 22, y + 16), lbl, font=F["sans_b"](22), fill=pal["muted"])
        draw_right(d, val, mr - 22, y + 16, F["mono_b"](23), pal["ink"])
        y += 58

    # Grand Total row
    d.rectangle([sx, y, mr, y + 76], fill=pal["primary"])
    d.text((sx + 22, y + 24), "TOTAL AMOUNT", font=F["corp_b"](21), fill=(255, 255, 255))
    draw_right(d, fmt_money(inv["original_amount"], curr), mr - 22, y + 23, F["mono_b"](23), (255, 255, 255))

    # Left side Payment Instructions parallel to Totals
    inst_w = sx - ml - 36
    inst_y = y - 116
    d.rounded_rectangle([ml, inst_y, ml + inst_w, y + 76], radius=8, fill=pal["tint"], outline=pal["border"], width=2)
    d.text((ml + 22, inst_y + 18), "PAYMENT & REMITTANCE INSTRUCTIONS", font=F["corp_b"](19), fill=pal["primary"])
    draw_wrapped(
        d,
        f"Please quote {inv['invoice_number']} on all ACH, EFT, or wire transfers. Remit {fmt_money_compact(inv['original_amount'], curr)} on or before due date {inv['due_date']} under terms {inv['cust_payment_terms']}.",
        (ml + 22, inst_y + 52),
        inst_w - 44,
        F["sans"](20),
        pal["ink"],
    )

    y += 140

    # --- Signature & Authorization Area ---
    sig_role = "Accounts Receivable, CA Operations" if curr == "INR" else "Accounts Receivable, US Operations"
    signer_name = "Claire Tremblay" if curr == "INR" else "David Holloway"
    draw_signature(d, ml, y, signer_name, sig_role)

    # Remittance Barcode-like Check Block (pure decorative vertical bars + ERP doc token)
    bx = mr - 360
    d.rectangle([bx, y, mr, y + 96], fill=(248, 250, 252), outline=pal["border"], width=2)
    d.text((bx + 16, y + 12), f"DOC REF: {inv['doc_id']} | {inv['customer_id']}", font=F["mono"](17), fill=pal["muted"])
    bar_x = bx + 16
    bar_rng = random.Random(seed)
    while bar_x < mr - 20:
        bw = bar_rng.choice([2, 4, 6])
        d.rectangle([bar_x, y + 42, bar_x + bw, y + 82], fill=pal["primary"])
        bar_x += bw + bar_rng.choice([3, 5, 7])

    # Footer
    d.line([(ml, A4_H - 130), (mr, A4_H - 130)], fill=pal["border"], width=2)
    d.text(
        (ml, A4_H - 108),
        f"{seller['name']}  •  Synthetic B2B Invoice (LL-SYNTH-002)  •  For LedgerLens OCR & Reconciliation Testing",
        font=F["sans"](18),
        fill=pal["muted"],
    )

    # No payment-state stamps: the application must infer account state from transaction evidence.

    if scanned:
        img = apply_scan_effect(img, seed=seed, angle=scan_angle)

    return img


def render_bank_statement_page(
    *,
    bank_name: str,
    account_holder: str,
    account_no: str,
    routing_info: str,
    period: str,
    currency: str,
    rows: list[dict[str, Any]],
    page_num: int,
    total_pages: int,
    brought_forward: Optional[Decimal] = None,
    carried_forward: Optional[Decimal] = None,
    page_subtotal: Decimal,
    statement_total: Optional[Decimal] = None,
) -> Image.Image:
    is_cad = currency == "INR"
    primary = (120, 22, 36) if is_cad else (15, 42, 78)
    accent = (165, 36, 52) if is_cad else (29, 78, 216)
    tint = (252, 246, 247) if is_cad else (243, 247, 253)
    border = (224, 196, 200) if is_cad else (196, 210, 230)
    ink = (22, 28, 38)
    muted = (88, 98, 114)

    img = Image.new("RGB", (A4_W, A4_H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    ml, mr = 84, A4_W - 84
    cw = mr - ml

    # Bank Statement Masthead
    d.rectangle([0, 0, A4_W, 230], fill=primary)
    d.rounded_rectangle([ml, 58, ml + 72, 130], radius=10, fill=(255, 255, 255))
    d.text((ml + 18, 72), "OB" if is_cad else "GL", font=F["corp_b"](34), fill=primary)
    d.text((ml + 94, 58), bank_name.upper(), font=F["corp_b"](30), fill=(255, 255, 255))
    d.text((ml + 94, 102), f"Commercial Receivables Account Statement  |  Currency: {currency}", font=F["sans"](22), fill=(230, 236, 244))
    d.text((ml + 94, 138), f"{routing_info}  •  Account Number: {account_no}", font=F["mono"](19), fill=(208, 220, 236))
    draw_right(d, f"Page {page_num} of {total_pages}", mr, 64, F["mono_b"](22), (255, 255, 255))
    draw_right(d, "STATEMENT COPY", mr, 102, F["corp_b"](20), (220, 230, 245))

    y = 266
    # Account Summary Card
    d.rounded_rectangle([ml, y, mr, y + 148], radius=8, fill=tint, outline=border, width=2)
    d.text((ml + 24, y + 20), "ACCOUNT HOLDER", font=F["corp_b"](17), fill=accent)
    d.text((ml + 24, y + 48), account_holder, font=F["corp_b"](25), fill=ink)
    d.text((ml + 24, y + 90), f"Account: {account_no}", font=F["mono"](20), fill=muted)

    d.text((ml + 700, y + 20), "STATEMENT PERIOD", font=F["corp_b"](17), fill=accent)
    d.text((ml + 700, y + 50), period, font=F["mono_b"](23), fill=ink)
    d.text((ml + 700, y + 90), "Perspective: Receivables Account (Incoming Credits)", font=F["sans"](19), fill=muted)

    draw_right(d, "CURRENCY", mr - 24, y + 20, F["corp_b"](17), accent)
    draw_right(d, currency, mr - 24, y + 50, F["mono_b"](30), primary)
    y += 184

    if brought_forward is not None:
        d.rectangle([ml, y, mr, y + 58], fill=(247, 249, 252), outline=border, width=2)
        d.text((ml + 20, y + 17), "Brought Forward Incoming Credits (From Page 1)", font=F["sans_b"](21), fill=ink)
        draw_right(d, fmt_money_compact(brought_forward, currency), mr - 20, y + 17, F["mono_b"](22), primary)
        y += 74

    # Table Columns (fits 1486px width cleanly!)
    cols = [
        ("ROW", 68, "left"),
        ("POST DATE", 152, "left"),
        ("BANK UTR / REF ID", 296, "left"),
        ("TYPE", 100, "left"),
        ("ORIGINATING SENDER", 288, "left"),
        ("PAYMENT NARRATION / REFERENCE TEXT", 348, "left"),
        ("CREDIT AMOUNT", cw - (68 + 152 + 296 + 100 + 288 + 348), "right"),
    ]
    d.rectangle([ml, y, mr, y + 56], fill=primary)
    cx = ml
    for title, w, align in cols:
        if align == "right":
            draw_right(d, title, cx + w - 14, y + 17, F["corp_b"](16), (255, 255, 255))
        else:
            d.text((cx + 12, y + 17), title, font=F["corp_b"](16), fill=(255, 255, 255))
        cx += w
    y += 56

    for idx, tx in enumerate(rows):
        row_h = 104
        bg = (255, 255, 255) if idx % 2 == 0 else tint
        d.rectangle([ml, y, mr, y + row_h], fill=bg, outline=border, width=1)
        cx = ml
        # ROW
        d.text((cx + 16, y + 36), f"{tx['source_row_number']:02d}", font=F["corp_b"](20), fill=muted)
        cx += cols[0][1]
        # DATE
        d.text((cx + 12, y + 36), tx["transaction_date"], font=F["corp"](20), fill=ink)
        cx += cols[1][1]
        # UTR
        d.text((cx + 12, y + 36), tx["external_reference"], font=F["corp_b"](19), fill=primary)
        cx += cols[2][1]
        # TYPE
        d.text((cx + 12, y + 36), tx["direction"].upper(), font=F["corp_b"](18), fill=(21, 128, 61))
        cx += cols[3][1]
        # SENDER
        draw_wrapped(d, tx["sender_name"], (cx + 12, y + 22), cols[4][1] - 24, F["sans_b"](19), ink, line_gap=6)
        cx += cols[4][1]
        # NARRATION
        draw_wrapped(d, tx["reference_text"], (cx + 12, y + 22), cols[5][1] - 24, F["corp"](19), ink, line_gap=6)
        cx += cols[5][1]
        # AMOUNT
        draw_right(d, fmt_money_compact(tx["amount"], currency), mr - 14, y + 35, F["corp_b"](20), ink)
        y += row_h

    y += 34
    d.rounded_rectangle([ml, y, mr, y + 76], radius=6, fill=tint, outline=primary, width=2)
    if carried_forward is not None:
        d.text((ml + 24, y + 24), f"Page {page_num} Subtotal Credits (Carried Forward to Page {page_num + 1})", font=F["sans_b"](22), fill=ink)
        draw_right(d, fmt_money_compact(carried_forward, currency), mr - 24, y + 23, F["mono_b"](25), primary)
    else:
        lbl = "Statement Ending Total Incoming Credits" if statement_total is not None else f"Page {page_num} Subtotal"
        val = statement_total if statement_total is not None else page_subtotal
        d.text((ml + 24, y + 24), lbl, font=F["corp_b"](23), fill=primary)
        draw_right(d, fmt_money(val, currency), mr - 24, y + 23, F["mono_b"](26), primary)

    # Footer
    d.line([(ml, A4_H - 130), (mr, A4_H - 130)], fill=border, width=2)
    d.text(
        (ml, A4_H - 104),
        f"{bank_name}  •  Synthetic Statement (LL-SYNTH-002)  •  Computer-generated statement image, Page {page_num}/{total_pages}",
        font=F["sans"](18),
        fill=muted,
    )
    return img


def render_payment_receipt_image(
    *,
    receipt_id: str,
    title: str,
    subtitle: str,
    tx: dict[str, Any],
    fields: list[tuple[str, str]],
    note_text: str,
    accent_color: tuple[int, int, int],
    stamp: Optional[tuple[str, str, tuple[int, int, int]]] = None,
    scanned: bool = False,
    seed: int = 1,
) -> Image.Image:
    img = Image.new("RGB", (A4_W, A4_H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    ml, mr = 104, A4_W - 104
    cw = mr - ml

    # Top Receipt Header Banner
    d.rectangle([0, 0, A4_W, 256], fill=accent_color)
    d.text((ml, 66), title.upper(), font=F["corp_b"](38), fill=(255, 255, 255))
    d.text((ml, 122), subtitle, font=F["sans"](23), fill=(224, 232, 244))
    draw_right(d, f"RECEIPT # {receipt_id}", mr, 72, F["mono_b"](26), (255, 255, 255))
    draw_right(d, f"DATE: {tx['transaction_date']}", mr, 120, F["mono"](22), (224, 232, 244))

    y = 310
    # Key Amount Highlight Card
    d.rounded_rectangle([ml, y, mr, y + 170], radius=10, fill=(244, 248, 254), outline=accent_color, width=3)
    d.text((ml + 32, y + 28), "PAYMENT / TRANSACTION AMOUNT", font=F["corp_b"](19), fill=(80, 95, 118))
    d.text((ml + 32, y + 66), fmt_money(tx["amount"], tx["currency"]), font=F["mono_b"](42), fill=accent_color)
    draw_right(d, f"BANK REF: {tx['external_reference']}", mr - 32, y + 36, F["mono_b"](22), (24, 34, 48))
    draw_right(d, f"DIRECTION: {tx['direction'].upper()}", mr - 32, y + 84, F["mono"](21), (21, 128, 61))
    y += 216

    # Key-Value Advice Table
    for idx, (lbl, val) in enumerate(fields):
        row_h = 84
        bg = (255, 255, 255) if idx % 2 == 0 else (248, 250, 252)
        d.rectangle([ml, y, mr, y + row_h], fill=bg, outline=(206, 214, 224), width=2)
        d.line([(ml + 460, y), (ml + 460, y + row_h)], fill=(206, 214, 224), width=2)
        d.text((ml + 24, y + 26), lbl, font=F["corp_b"](21), fill=(72, 84, 102))
        d.text((ml + 488, y + 26), val, font=F["mono_b"](21) if any(k in lbl.lower() for k in ("ref", "utr", "eft", "date", "amount", "invoice", "id")) else F["sans_b"](22), fill=(20, 28, 40))
        y += row_h

    y += 44
    # Callout Note Box
    d.rectangle([ml, y, mr, y + 150], fill=(244, 247, 251), outline=(206, 214, 224), width=2)
    d.rectangle([ml, y, ml + 12, y + 150], fill=accent_color)
    d.text((ml + 32, y + 18), "RECONCILIATION & REMITTANCE NOTE", font=F["corp_b"](18), fill=accent_color)
    draw_wrapped(d, note_text, (ml + 32, y + 52), cw - 64, F["sans"](21), (32, 42, 56))
    y += 208

    # Tear-off Perforation Line for realism
    px = ml
    while px < mr:
        d.line([(px, y), (min(px + 18, mr), y)], fill=(150, 160, 174), width=2)
        px += 30
    d.text((ml, y + 16), "DETACHABLE TREASURY ADVICE STUB  •  SYNTHETIC DEMO RECORD (LL-SYNTH-002)", font=F["mono"](17), fill=(110, 120, 134))
    y += 74

    draw_signature(d, ml, y, "Treasury Operations Desk", f"{tx['receiver_name']}")

    if stamp:
        img = draw_rubber_stamp(img, stamp[0], stamp[1], (mr - 250, y + 55), stamp[2], angle=-10)

    if scanned:
        img = apply_scan_effect(img, seed=seed, angle=0.95)
    return img


def render_credit_note_image(inv_17: dict[str, Any], tx_13: dict[str, Any], seller: dict[str, str], customer: dict[str, str]) -> Image.Image:
    img = Image.new("RGB", (A4_W, A4_H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    ml, mr = 100, A4_W - 100
    primary = (31, 78, 121)
    tint = (242, 247, 252)
    border = (205, 218, 232)
    ink = (28, 35, 45)
    muted = (90, 104, 120)
    d.rectangle([0, 0, A4_W, 252], fill=primary)
    d.text((ml, 66), "ACCOUNT TRANSACTION ADVICE", font=F["corp_b"](34), fill=(255, 255, 255))
    d.text((ml, 118), f"{seller['name']} | Synthetic Dataset LL-SYNTH-002-INR", font=F["sans"](22), fill=(235, 242, 250))
    draw_right(d, "NOTICE # CN-2026-017", mr, 72, F["mono_b"](26), (255, 255, 255))
    draw_right(d, "NOTICE DATE: 2026-12-08", mr, 118, F["mono"](21), (235, 242, 250))
    y = 310
    rows = [
        ("Customer", customer["legal_name"]),
        ("Customer Reference", inv_17["customer_id"]),
        ("Invoice Reference", inv_17["invoice_number"]),
        ("Invoice Amount", fmt_money(inv_17["original_amount"], "INR")),
        ("Bank Reference", tx_13["external_reference"]),
        ("Transaction Date", tx_13["transaction_date"]),
        ("Transaction Amount", fmt_money(tx_13["amount"], "INR")),
        ("Narration", tx_13.get("reference_text", "INV-2617")),
    ]
    for idx, (k, v) in enumerate(rows):
        rh = 90
        bg = (255, 255, 255) if idx % 2 == 0 else tint
        d.rectangle([ml, y, mr, y + rh], fill=bg, outline=border, width=2)
        d.line([(ml + 580, y), (ml + 580, y + rh)], fill=border, width=2)
        d.text((ml + 24, y + 28), k, font=F["corp_b"](21), fill=muted)
        d.text((ml + 606, y + 28), v, font=F["mono_b"](21), fill=ink)
        y += rh
    y += 60
    draw_signature(d, ml, y, "Treasury Operations Desk", "Account Records")
    return img


def main() -> None:
    invoices_data = json.loads((EXPECTED_DIR / "invoices.json").read_text(encoding="utf-8"))
    payments_data = json.loads((EXPECTED_DIR / "payments.json").read_text(encoding="utf-8"))

    sellers = invoices_data["seller_entities"]
    customers = invoices_data["customers"]
    invoices = invoices_data["invoices"]
    tx_by_id = {tx["payment_id"]: tx for tx in payments_data["bank_transactions"]}
    tx_list = payments_data["bank_transactions"]

    for sub in ("invoices", "bank_statements", "payment_receipts", "delivery_challans", "credit_notes", "purchase_orders"):
        (OUT_ROOT / sub).mkdir(parents=True, exist_ok=True)
    for empty_sub in ("delivery_challans", "purchase_orders"):
        (OUT_ROOT / empty_sub / ".gitkeep").write_text("", encoding="utf-8")

    # Assign varied templates + scanned JPEG variants deterministically across INV-2601..INV-2620
    scanned_config = {
        "INV-2603": ("corporate_navy", -0.85, 303),
        "INV-2607": ("editorial_serif", 0.90, 707),
        "INV-2610": ("erp_ledger_box", -0.75, 1010),
        "INV-2614": ("canadian_emerald", 0.85, 1414),
        "INV-2618": ("corporate_navy", -0.65, 1818),
    }
    digital_styles = {
        "INV-2601": "corporate_navy",
        "INV-2602": "corporate_navy",
        "INV-2604": "canadian_emerald",
        "INV-2605": "canadian_emerald",
        "INV-2606": "editorial_serif",
        "INV-2608": "editorial_serif",
        "INV-2609": "erp_ledger_box",
        "INV-2611": "erp_ledger_box",
        "INV-2612": "editorial_serif",
        "INV-2613": "canadian_emerald",
        "INV-2615": "canadian_emerald",
        "INV-2616": "erp_ledger_box",
        "INV-2617": "erp_ledger_box",
        "INV-2619": "editorial_serif",
        "INV-2620": "corporate_navy",
    }

    manifest_rows: list[dict[str, str]] = []

    def _record_file(
        *,
        rel_path: Path,
        doc_id: str,
        doc_type: str,
        rel_inv: str,
        cust_name: str,
        curr: str,
        source_rec: str,
        amount: str,
        date_str: str,
        template: str,
        is_scanned: bool,
    ) -> None:
        full_path = OUT_ROOT / rel_path
        sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
        manifest_rows.append(
            {
                "image_filename": rel_path.as_posix(),
                "document_id": doc_id,
                "document_type": doc_type,
                "related_invoice_id": rel_inv,
                "customer_name": cust_name,
                "currency": curr,
                "source_dataset_record": source_rec,
                "amount": amount,
                "document_date": date_str,
                "template_variant": template,
                "is_scanned_variant": str(is_scanned).lower(),
                "sha256_checksum": sha,
            }
        )

    # 1. Generate 20 Sales Invoices + 1 SHA-256 Duplicate Copy
    for idx, inv in enumerate(invoices, start=1):
        inv_num = inv["invoice_number"]
        seller = sellers[inv["business_code"]]
        cust = customers[inv["customer_id"]]
        if inv_num in scanned_config:
            style, angle, seed = scanned_config[inv_num]
            scanned = True
            ext = "jpg"
        else:
            style = digital_styles[inv_num]
            angle, seed = 0.0, idx * 97
            scanned = False
            ext = "png"

        img = render_invoice_image(
            inv,
            seller,
            cust,
            style=style,
            scanned=scanned,
            scan_angle=angle,
            seed=seed,
        )
        rel = Path(f"invoices/{inv_num}.{ext}")
        out_path = OUT_ROOT / rel
        if ext == "jpg":
            img.save(out_path, format="JPEG", quality=94, dpi=(200, 200))
        else:
            img.save(out_path, format="PNG", dpi=(200, 200))

        _record_file(
            rel_path=rel,
            doc_id=inv_num,
            doc_type="invoice",
            rel_inv=inv_num,
            cust_name=inv["buyer_name"],
            curr=inv["currency"],
            source_rec=f"invoices.json#{inv['synthetic_record_id']}",
            amount=inv["original_amount"],
            date_str=inv["issue_date"],
            template=f"{style}{'_scanned' if scanned else ''}",
            is_scanned=scanned,
        )

        if inv_num == "INV-2616":
            dup_rel = Path("invoices/INV-2616-DUPLICATE.png")
            (OUT_ROOT / dup_rel).write_bytes(out_path.read_bytes())
            _record_file(
                rel_path=dup_rel,
                doc_id="INV-2616-DUPLICATE",
                doc_type="invoice",
                rel_inv="INV-2616",
                cust_name=inv["buyer_name"],
                curr=inv["currency"],
                source_rec="manifest.csv#SYNTH-REC-016-DUP",
                amount=inv["original_amount"],
                date_str=inv["issue_date"],
                template=f"{style}_byte_identical_duplicate",
                is_scanned=False,
            )

    # 2. Generate Bank Statements (3 statements across 4 images; Nov-Dec statement is 2 pages)
    usd_aug_oct = [t for t in tx_list if t["source_file"].endswith("BANK-STATEMENT-INR-2026-08_10.pdf")]
    usd_aug_tot = sum((Decimal(t["amount"]) for t in usd_aug_oct), Decimal("0.00"))
    st1 = render_bank_statement_page(
        bank_name="National Mercantile Bank (Synthetic)",
        account_holder=sellers["U001"]["name"],
        account_no="SYNTH-IN-88410021",
        routing_info="IFSC: SYNTH0000410",
        period="2026-08-01 to 2026-10-31",
        currency="INR",
        rows=usd_aug_oct,
        page_num=1,
        total_pages=1,
        page_subtotal=usd_aug_tot,
        statement_total=usd_aug_tot,
    )
    rel_st1 = Path("bank_statements/BANK-STATEMENT-INR-2026-08_10.png")
    st1.save(OUT_ROOT / rel_st1, format="PNG", dpi=(200, 200))
    _record_file(
        rel_path=rel_st1,
        doc_id="BANK-STATEMENT-INR-2026-08_10",
        doc_type="bank_statement",
        rel_inv="INV-2601;INV-2602;INV-2603;INV-2606;INV-2607;INV-2616",
        cust_name="MULTI (Crestline Fabrication; Harborview Cold Logistics; Beacon Maritime)",
        curr="INR",
        source_rec="payments.json#PAY-SYNTH-001..006",
        amount=f"{usd_aug_tot:.2f}",
        date_str="2026-10-31",
        template="us_commercial_bank_single_page",
        is_scanned=False,
    )

    usd_nov_dec = [t for t in tx_list if t["source_file"].endswith("BANK-STATEMENT-INR-2026-11_12.pdf")]
    p1_rows, p2_rows = usd_nov_dec[:5], usd_nov_dec[5:]
    p1_tot = sum((Decimal(t["amount"]) for t in p1_rows), Decimal("0.00"))
    p2_tot = sum((Decimal(t["amount"]) for t in p2_rows), Decimal("0.00"))
    full_nov_tot = p1_tot + p2_tot

    st2_p1 = render_bank_statement_page(
        bank_name="National Mercantile Bank (Synthetic)",
        account_holder=sellers["U001"]["name"],
        account_no="SYNTH-IN-88410021",
        routing_info="IFSC: SYNTH0000410",
        period="2026-11-01 to 2026-12-10",
        currency="INR",
        rows=p1_rows,
        page_num=1,
        total_pages=2,
        carried_forward=p1_tot,
        page_subtotal=p1_tot,
    )
    rel_st2_p1 = Path("bank_statements/BANK-STATEMENT-INR-2026-11_12_page1.png")
    st2_p1.save(OUT_ROOT / rel_st2_p1, format="PNG", dpi=(200, 200))
    _record_file(
        rel_path=rel_st2_p1,
        doc_id="BANK-STATEMENT-INR-2026-11_12 (Page 1/2)",
        doc_type="bank_statement",
        rel_inv="INV-2609;INV-2610;INV-2617;INV-2620",
        cust_name="MULTI (Summit Precision Tooling; Crestline Fabrication; Beacon Maritime)",
        curr="INR",
        source_rec="payments.json#PAY-SYNTH-007..011",
        amount=f"{p1_tot:.2f}",
        date_str="2026-12-10",
        template="us_commercial_bank_multipage_p1",
        is_scanned=False,
    )

    st2_p2 = render_bank_statement_page(
        bank_name="National Mercantile Bank (Synthetic)",
        account_holder=sellers["U001"]["name"],
        account_no="SYNTH-IN-88410021",
        routing_info="IFSC: SYNTH0000410",
        period="2026-11-01 to 2026-12-10",
        currency="INR",
        rows=p2_rows,
        page_num=2,
        total_pages=2,
        brought_forward=p1_tot,
        page_subtotal=p2_tot,
        statement_total=full_nov_tot,
    )
    rel_st2_p2 = Path("bank_statements/BANK-STATEMENT-INR-2026-11_12_page2.png")
    st2_p2.save(OUT_ROOT / rel_st2_p2, format="PNG", dpi=(200, 200))
    _record_file(
        rel_path=rel_st2_p2,
        doc_id="BANK-STATEMENT-INR-2026-11_12 (Page 2/2)",
        doc_type="bank_statement",
        rel_inv="INV-2611;INV-2612;INV-2617;UNMATCHED",
        cust_name="MULTI (Summit Precision Tooling; Beacon Maritime; Vanguard Aerospace Partners)",
        curr="INR",
        source_rec="payments.json#PAY-SYNTH-012..014",
        amount=f"{full_nov_tot:.2f}",
        date_str="2026-12-10",
        template="us_commercial_bank_multipage_p2",
        is_scanned=False,
    )

    cad_stmt = [t for t in tx_list if t["source_file"].endswith("BANK-STATEMENT-INR-2026-07_12.pdf")]
    cad_tot = sum((Decimal(t["amount"]) for t in cad_stmt), Decimal("0.00"))
    st3 = render_bank_statement_page(
        bank_name="Western India Commercial Bank (Synthetic)",
        account_holder=sellers["CA02"]["name"],
        account_no="SYNTH-IN-7721904",
        routing_info="IFSC: SYNTH0000612",
        period="2026-07-01 to 2026-12-10",
        currency="INR",
        rows=cad_stmt,
        page_num=1,
        total_pages=1,
        page_subtotal=cad_tot,
        statement_total=cad_tot,
    )
    rel_st3 = Path("bank_statements/BANK-STATEMENT-INR-2026-07_12.png")
    st3.save(OUT_ROOT / rel_st3, format="PNG", dpi=(200, 200))
    _record_file(
        rel_path=rel_st3,
        doc_id="BANK-STATEMENT-INR-2026-07_12",
        doc_type="bank_statement",
        rel_inv="INV-2604;INV-2605;INV-2613;INV-2614;INV-2615",
        cust_name="MULTI (Prairie Grain & Feed Co.; Maplewood Timber & Millwork Ltd.)",
        curr="INR",
        source_rec="payments.json#PAY-SYNTH-015..019",
        amount=f"{cad_tot:.2f}",
        date_str="2026-12-10",
        template="cad_commercial_bank_single_page",
        is_scanned=False,
    )

    # 3. Generate Payment Receipts mapped strictly 1:1 to existing payments.json transactions
    receipt_specs = [
        {
            "filename": "payment_receipts/RCPT-2026-009.png",
            "doc_id": "RCPT-2026-009", "pay_id": "PAY-SYNTH-009", "rel_inv": "INV-2609",
            "title": "Bank Credit Advice", "subtitle": "Northstar Industrial Supply | Account Records",
            "accent": (17, 37, 68),
            "fields": [
                ("Receipt Number", "RCPT-2026-009"),
                ("Transaction Date", "2026-11-24"),
                ("Originating Customer", "Summit Precision Tooling Corp."),
                ("Bank Reference", "UTR-NS-261124-09"),
                ("Invoice Reference", "INV-2609"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-009']['amount']):,.2f}"),
            ],
            "note": "Transaction details reproduced from the bank advice and associated account reference.",
            "stamp": None, "scanned": False, "source_rec": "manifest.csv#SYNTH-RCPT-009;payments.json#PAY-SYNTH-009",
        },
        {
            "filename": "payment_receipts/RCPT-2026-011.png",
            "doc_id": "RCPT-2026-011", "pay_id": "PAY-SYNTH-012", "rel_inv": "INV-2611;INV-2612",
            "title": "Bank Transfer Advice", "subtitle": "Northstar Industrial Supply | Account Records",
            "accent": (30, 64, 135),
            "fields": [
                ("Advice Number", "RCPT-2026-011"),
                ("Transaction Date", "2026-12-04"),
                ("Originating Customer", "Summit Precision Tooling Corp."),
                ("Beneficiary", "Northstar Industrial Supply Corp."),
                ("Bank Reference", "UTR-NS-261204-SPLIT"),
                ("Transfer Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-012']['amount']):,.2f}"),
                ("Invoice INV-2611 Amount", "INR " + f"{Decimal("14000.00") * Decimal("84.00"):,.2f}"),
                ("Invoice INV-2612 Amount", "INR " + f"{Decimal("11000.00") * Decimal("84.00"):,.2f}"),
            ],
            "note": "The transfer advice lists two invoice references. Refer to the transaction amount and source records when reviewing the allocation.",
            "stamp": None, "scanned": False, "source_rec": "manifest.csv#SYNTH-RCPT-011;payments.json#PAY-SYNTH-012",
        },
        {
            "filename": "payment_receipts/RCPT-2026-015.jpg",
            "doc_id": "RCPT-2026-015", "pay_id": "PAY-SYNTH-019", "rel_inv": "INV-2615",
            "title": "Bank Credit Notification", "subtitle": "Western India Commercial Bank | Account Records",
            "accent": (120, 22, 36),
            "fields": [
                ("Notification ID", "RCPT-2026-015"),
                ("Transaction Date", "2026-12-06"),
                ("Originating Sender", "PRAIRIE GRAIN"),
                ("Beneficiary Account", "Northstar Industrial Supply"),
                ("Bank Reference", "EFT-CA-261206-AMBIG"),
                ("Printed Bank Memo", "BATCH EFT-9044 Q4"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-019']['amount']):,.2f}"),
            ],
            "note": "The printed bank memo is reproduced as supplied. The source record does not contain an invoice number in its narration.",
            "stamp": None, "scanned": True, "source_rec": "manifest.csv#SYNTH-RCPT-015;payments.json#PAY-SYNTH-019",
        },
        {
            "filename": "payment_receipts/RCPT-2026-010A.png",
            "doc_id": "RCPT-2026-010A", "pay_id": "PAY-SYNTH-007", "rel_inv": "INV-2610",
            "title": "Bank Credit Advice", "subtitle": "Northstar Industrial Supply | Account Records",
            "accent": (21, 94, 117),
            "fields": [
                ("Receipt Number", "RCPT-2026-010A"),
                ("Transaction Date", "2026-11-08"),
                ("Originating Customer", "Summit Precision Tooling Corp."),
                ("Bank Reference", "UTR-NS-261108-10A"),
                ("Invoice Reference", "INV-2610"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-007']['amount']):,.2f}"),
            ],
            "note": "Transaction details reproduced from the bank advice and associated account reference.",
            "stamp": None, "scanned": False, "source_rec": "payments.json#PAY-SYNTH-007",
        },
        {
            "filename": "payment_receipts/RCPT-2026-010B.png",
            "doc_id": "RCPT-2026-010B", "pay_id": "PAY-SYNTH-008", "rel_inv": "INV-2610",
            "title": "Bank Credit Advice", "subtitle": "Northstar Industrial Supply | Account Records",
            "accent": (21, 94, 117),
            "fields": [
                ("Receipt Number", "RCPT-2026-010B"),
                ("Transaction Date", "2026-11-18"),
                ("Originating Customer", "Summit Precision Tooling Corp."),
                ("Bank Reference", "UTR-NS-261118-10B"),
                ("Invoice Reference", "INV-2610"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-008']['amount']):,.2f}"),
            ],
            "note": "Transaction details reproduced from the bank advice and associated account reference.",
            "stamp": None, "scanned": False, "source_rec": "payments.json#PAY-SYNTH-008",
        },
        {
            "filename": "payment_receipts/RCPT-2026-017A.png",
            "doc_id": "RCPT-2026-017A", "pay_id": "PAY-SYNTH-011", "rel_inv": "INV-2617",
            "title": "Bank Credit Advice", "subtitle": "Northstar Industrial Supply | Account Records",
            "accent": (30, 41, 59),
            "fields": [
                ("Receipt Number", "RCPT-2026-017A"),
                ("Transaction Date", "2026-11-28"),
                ("Originating Customer", "Beacon Maritime Engineering Ltd."),
                ("Bank Reference", "UTR-NS-261128-17A"),
                ("Invoice Reference", "INV-2617"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-011']['amount']):,.2f}"),
            ],
            "note": "Transaction details reproduced from the bank advice and associated account reference.",
            "stamp": None, "scanned": False, "source_rec": "payments.json#PAY-SYNTH-011",
        },
        {
            "filename": "payment_receipts/RCPT-2026-004.png",
            "doc_id": "RCPT-2026-004", "pay_id": "PAY-SYNTH-016", "rel_inv": "INV-2604",
            "title": "Bank Credit Advice", "subtitle": "Western India Commercial Bank | Account Records",
            "accent": (13, 62, 52),
            "fields": [
                ("Receipt Number", "RCPT-2026-004"),
                ("Transaction Date", "2026-09-11"),
                ("Originating Customer", "Maplewood Timber & Millwork Ltd."),
                ("Bank Reference", "EFT-CA-260911-04"),
                ("Invoice Reference", "INV-2604"),
                ("Transaction Amount", "INR " + f"{Decimal(tx_by_id['PAY-SYNTH-016']['amount']):,.2f}"),
            ],
            "note": "Transaction details reproduced from the bank advice and associated account reference.",
            "stamp": None, "scanned": False, "source_rec": "payments.json#PAY-SYNTH-016",
        },
    ]
    for ridx, spec in enumerate(receipt_specs):
        tx = tx_by_id[spec["pay_id"]]
        r_img = render_payment_receipt_image(
            receipt_id=spec["doc_id"],
            title=spec["title"],
            subtitle=spec["subtitle"],
            tx=tx,
            fields=spec["fields"],
            note_text=spec["note"],
            accent_color=spec["accent"],
            stamp=spec["stamp"],
            scanned=spec["scanned"],
            seed=900 + ridx,
        )
        rel = Path(spec["filename"])
        out_path = OUT_ROOT / rel
        if rel.suffix.lower() == ".jpg":
            r_img.save(out_path, format="JPEG", quality=94, dpi=(200, 200))
        else:
            r_img.save(out_path, format="PNG", dpi=(200, 200))

        _record_file(
            rel_path=rel,
            doc_id=spec["doc_id"],
            doc_type="payment_receipt",
            rel_inv=spec["rel_inv"],
            cust_name=customers["CUST-40522"]["legal_name"] if spec["pay_id"] == "PAY-SYNTH-019" else tx["sender_name"],
            curr=tx["currency"],
            source_rec=spec["source_rec"],
            amount=tx["amount"],
            date_str=tx["transaction_date"],
            template=f"receipt{'_scanned' if spec['scanned'] else '_digital'}",
            is_scanned=spec["scanned"],
        )

    # 4. Generate Credit / Overpayment Adjustment Notice (CN-2026-017)
    inv_17 = next(i for i in invoices if i["invoice_number"] == "INV-2617")
    tx_13 = tx_by_id["PAY-SYNTH-013"]
    cn_img = render_credit_note_image(inv_17, tx_13, sellers["U001"], customers["CUST-40630"])
    rel_cn = Path("credit_notes/CN-2026-017.png")
    cn_img.save(OUT_ROOT / rel_cn, format="PNG", dpi=(200, 200))
    _record_file(
        rel_path=rel_cn,
        doc_id="CN-2026-017",
        doc_type="credit_note_adjustment",
        rel_inv="INV-2617",
        cust_name=inv_17["buyer_name"],
        curr="INR",
        source_rec="manifest.csv#SYNTH-ADJ-017;allocations.json#PAY-SYNTH-013",
        amount="2560.00",
        date_str="2026-12-08",
        template="overpayment_adjustment_notice",
        is_scanned=False,
    )

    # 5. Write image_manifest.csv
    manifest_path = OUT_ROOT / "image_manifest.csv"
    fieldnames = [
        "image_filename",
        "document_id",
        "document_type",
        "related_invoice_id",
        "customer_name",
        "currency",
        "source_dataset_record",
        "amount",
        "document_date",
        "template_variant",
        "is_scanned_variant",
        "sha256_checksum",
    ]
    with manifest_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(manifest_rows)

    print(f"GENERATED_IMAGES={len(manifest_rows)}")
    print(f"MANIFEST={manifest_path}")


if __name__ == "__main__":
    main()
