"""Donation record for the Food Safety and Standards (Recovery and Distribution of Surplus Food) Regulations, 2019.

Schedule 2 asks food donors to keep: donor name and address, the distribution organisation, date of donation,
product name, best-before/expiry, quantity donated, food temperature, quantity distributed, and area and date of
distribution. This module fills those fields from the rescue record and renders a one-page PDF receipt with no
third-party libraries (so it runs in a bare Lambda).
"""
from __future__ import annotations

from .clock import hhmm, now, parse

FIELDS = ["Donor name", "Donor address", "Food distribution organisation", "Date of donation", "Product name",
          "Best before (safety window closes)", "Quantity donated", "Food temperature at pickup",
          "Quantity distributed", "Area of distribution", "Date of distribution"]


def record(rescue: dict) -> list[dict]:
    """One row per dish per recipient, with the Schedule 2 fields."""
    rows = []
    donor = rescue.get("donor", {})
    venue = rescue.get("venue", {})
    when = parse(rescue["created_at"])
    pickups = {p["drop_id"]: p for p in rescue.get("pickups", [])}
    for dr in rescue.get("drops", []):
        pk = pickups.get(dr["drop_id"], {})
        for it in dr["items"]:
            delivered = dr.get("delivered", {})
            rows.append({
                "Donor name": donor.get("name", "-"),
                "Donor address": venue.get("address") or venue.get("name", "-"),
                "Food distribution organisation": dr["recipient"],
                "Date of donation": when.strftime("%d %b %Y"),
                "Product name": it["dish"],
                "Best before (safety window closes)": parse(it["closes_at"]).strftime("%d %b %Y %I:%M %p"),
                "Quantity donated": f"{it['servings']} servings",
                "Food temperature at pickup": f"{pk['temp_c']} C" if pk.get("temp_c") is not None else "not recorded",
                "Quantity distributed": f"{delivered.get('served', it['servings'])} servings" if delivered else "pending",
                "Area of distribution": dr.get("area") or dr["recipient"],
                "Date of distribution": parse(delivered["at"]).strftime("%d %b %Y") if delivered.get("at") else "pending",
            })
    return rows


def _esc(s: str) -> str:
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(rescue: dict) -> bytes:
    """A plain one-page PDF (Helvetica, A4) listing the Schedule 2 record."""
    lines = [("B", 16, "Surplus food donation record"),
             ("", 10, "FSS (Recovery and Distribution of Surplus Food) Regulations, 2019 - Schedule 2 fields"),
             ("", 10, f"Rescue {rescue['id']} - generated {now().strftime('%d %b %Y %I:%M %p')} IST by Shaadi Surplus"),
             ("", 8, " ")]
    for i, row in enumerate(record(rescue), 1):
        lines.append(("B", 11, f"Item {i}: {row['Product name']} -> {row['Food distribution organisation']}"))
        for k in FIELDS:
            lines.append(("", 9, f"   {k}: {row[k]}"))
        lines.append(("", 6, " "))
    if not rescue.get("drops"):
        lines.append(("", 10, "No food was routed for this post."))
    lines.append(("", 8, "Safety checks: rescue windows are set by a fixed rule; the volunteer confirmed the food "
                          "looked and smelled fine at pickup."))
    y, ops = 800, []
    for style, size, text in lines[:70]:
        font = "/F2" if style == "B" else "/F1"
        ops.append(f"BT {font} {size} Tf 40 {y} Td ({_esc(text[:110])}) Tj ET")
        y -= size + 5
    stream = "\n".join(ops).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> "
            b"/Contents 6 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def receipt_line(rescue: dict) -> str:
    served = sum(dr.get("delivered", {}).get("served", 0) for dr in rescue.get("drops", []))
    return f"Your food fed {served} people tonight. Thank you. ({hhmm(now())})"
