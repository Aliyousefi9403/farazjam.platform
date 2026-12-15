"""Quick sheet estimate for a cutting batch.

This is NOT a replacement for the optimizer on the cutting machine (Opty-Way).
It is a fast guillotine "shelf" packing (first-fit decreasing height) so the
office can see roughly how many jumbo sheets a batch needs and the expected
yield before the batch reaches the machine. Every cut is edge-to-edge, which is
what glass needs (score and snap), so the layouts are physically cuttable.
"""
from __future__ import annotations


def estimate_sheets(pieces, sheet_w: int, sheet_h: int, trim: int = 10, kerf: int = 0,
                    allow_rotate: bool = True) -> dict:
    """pieces: iterable of dicts with keys id, code, w, h (mm)."""
    usable_w = sheet_w - 2 * trim
    usable_h = sheet_h - 2 * trim
    items = []
    oversize = []
    for p in pieces:
        w, h = int(p["w"]), int(p["h"])
        options = [(w, h), (h, w)] if allow_rotate and w != h else [(w, h)]
        fitting = [o for o in options if o[0] <= usable_w and o[1] <= usable_h]
        if not fitting:
            oversize.append(p)
            continue
        # Lower shelves pack tighter: prefer the orientation with the smaller height.
        ow, oh = min(fitting, key=lambda o: (o[1], -o[0]))
        items.append((ow, oh, p))
    items.sort(key=lambda t: (t[1], t[0]), reverse=True)

    sheets = []
    for w, h, p in items:
        placed = False
        for sheet in sheets:
            # Best-fitting existing shelf (least wasted height).
            best = None
            for shelf in sheet["shelves"]:
                if h <= shelf["h"] and shelf["x"] + w <= usable_w:
                    waste = shelf["h"] - h
                    if best is None or waste < best[0]:
                        best = (waste, shelf)
            if best is not None:
                shelf = best[1]
                sheet["placements"].append(_place(shelf["x"], shelf["y"], w, h, p, trim))
                shelf["x"] += w + kerf
                placed = True
                break
            if sheet["y"] + h <= usable_h:
                shelf = {"y": sheet["y"], "h": h, "x": w + kerf}
                sheet["shelves"].append(shelf)
                sheet["placements"].append(_place(0, sheet["y"], w, h, p, trim))
                sheet["y"] += h + kerf
                placed = True
                break
        if not placed:
            sheet = {"shelves": [{"y": 0, "h": h, "x": w + kerf}], "y": h + kerf,
                     "placements": [_place(0, 0, w, h, p, trim)]}
            sheets.append(sheet)

    sheet_area = float(sheet_w * sheet_h)
    used = sum(w * h for w, h, _ in items)
    count = len(sheets)
    return {
        "sheet_w": sheet_w,
        "sheet_h": sheet_h,
        "count": count,
        "yield_pct": round(100.0 * used / (count * sheet_area), 1) if count else 0.0,
        "used_m2": round(used / 1e6, 2),
        "sheets": [
            {
                "placements": s["placements"],
                "yield_pct": round(100.0 * sum(pl["w"] * pl["h"] for pl in s["placements"]) / sheet_area, 1),
                "leftovers": _leftovers(s, usable_w, usable_h, trim),
            }
            for s in sheets
        ],
        "oversize": [{"id": p.get("id"), "code": p.get("code"), "w": p["w"], "h": p["h"]} for p in oversize],
    }


MIN_OFFCUT_MM = 300  # smaller leftovers are not worth keeping


def _leftovers(sheet, usable_w, usable_h, trim):
    """Empty rectangles left on a sheet (right of each shelf + below the last shelf)."""
    out = []
    for shelf in sheet["shelves"]:
        w = usable_w - shelf["x"]
        if w >= MIN_OFFCUT_MM and shelf["h"] >= MIN_OFFCUT_MM:
            out.append({"x": shelf["x"] + trim, "y": shelf["y"] + trim, "w": w, "h": shelf["h"]})
    h = usable_h - sheet["y"]
    if h >= MIN_OFFCUT_MM:
        out.append({"x": trim, "y": sheet["y"] + trim, "w": usable_w, "h": h})
    return out


def _place(x, y, w, h, p, trim):
    return {"x": x + trim, "y": y + trim, "w": w, "h": h, "id": p.get("id"), "code": p.get("code")}


def fits(piece_w: int, piece_h: int, stock_w: int, stock_h: int) -> bool:
    return (piece_w <= stock_w and piece_h <= stock_h) or (piece_h <= stock_w and piece_w <= stock_h)
