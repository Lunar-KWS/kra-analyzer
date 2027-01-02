import io, base64
from PIL import Image, ImageDraw, ImageFont
from openpyxl.styles import PatternFill, Alignment, Font, Border, Side

def _place_horses_on_band(horses, meet, stage, is_top_band):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    top3_nos = {h["no"] for h in ranked[:3]}
    dark_nos = {h["no"] for h in ranked[3:] if h.get("upset_score", 0) >= 15}

    def get_metric(h):
        hist = h.get("hist", [])
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        g3 = h["avg_g3f"] if h.get("avg_g3f", 99) < 99 else (51.0 if meet == "2" else 38.8)
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        c3s = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
        c3_avg = (sum(c3s) / len(c3s)) if c3s else (3.5 if h.get("is_front") else 7.5)
        return (c3_avg * 0.6 + s1 * 0.4) if stage == "3c" else (c3_avg * 0.35 + g3 * 0.45 + g1 * 0.2)

    sorted_h = sorted(horses, key=lambda x: (get_metric(x), x["no"]))
    n = len(sorted_h)
    is_jeju = (str(meet) == "2")
    go_right = is_jeju if is_top_band else (not is_jeju)

    col_assign = {}
    for idx, h in enumerate(sorted_h):
        rc = 4 if idx == 0 else (3 if idx < max(2, n * 0.35) else (2 if idx < max(4, n * 0.7) else (1 if idx < n - 1 else 0)))
        col_assign[h["no"]] = rc if go_right else (4 - rc)

    grid = [["" for _ in range(5)] for _ in range(4)]
    col_order = range(4, -1, -1) if go_right else range(5)
    for h in sorted(horses, key=lambda x: (x.get("lane_num", 1), x["no"])):
        no, c = h["no"], col_assign[h["no"]]
        ln = h.get("lane_num", 1)
        if is_top_band:
            pref = [3, 2, 1, 0] if ln == 1 else ([2, 1, 3, 0] if ln == 2 else ([1, 0, 2, 3] if ln == 3 else [0, 1, 2, 3]))
        else:
            pref = [0, 1, 2, 3] if no <= 3 else ([1, 2, 0, 3] if no <= 6 else ([2, 3, 1, 0] if no <= 9 else [3, 2, 1, 0]))

        placed = False
        for r in pref:
            if grid[r][c] == "":
                grid[r][c], placed = no, True; break
        if not placed:
            for r in pref:
                for cc in col_order:
                    if grid[r][cc] == "":
                        grid[r][cc], placed = no, True; break
                if placed: break
    return grid, top3_nos, dark_nos

def draw_track_diagram_excel(ws, horses, meet="1"):
    is_jeju = (str(meet) == "2")
    top_grid, top3_nos, dark_nos = _place_horses_on_band(horses, meet, "3c", True)
    bot_grid, _, _ = _place_horses_on_band(horses, meet, "200m", False)

    f_top = PatternFill("solid", fgColor="FFF2CC")
    f_dark = PatternFill("solid", fgColor="D9E1F2")
    f_track = PatternFill("solid", fgColor="C6E0B4")
    thin_b = Side(style="thin", color="548235")
    goal_b = Side(style="mediumDashDot", color="FF0000")

    sr = ws.max_row + 3
    top_col_off = 5 if is_jeju else 2
    for ri in range(4):
        for ci in range(5):
            val = top_grid[ri][ci]
            cell = ws.cell(row=sr + ri, column=top_col_off + ci)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if val != "":
                cell.value, cell.font = int(val), Font(bold=True, size=11)
                if val in top3_nos: cell.fill = f_top
                elif val in dark_nos: cell.fill = f_dark

    tr_start = sr + 4
    for ri in range(5):
        for ci in range(10):
            c = ws.cell(row=tr_start + ri, column=1 + ci)
            c.fill = f_track
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = Border(
                top=thin_b if ri == 0 else None,
                bottom=thin_b if ri == 4 else None,
                left=thin_b if ci == 0 else None,
                right=thin_b if ci == 9 else None
            )

    if is_jeju:
        ws.cell(row=tr_start, column=9, value="3코너").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 2, column=5, value="━━━━━━━➔ (시계방향)").font = Font(bold=True, size=11)
        ws.cell(row=tr_start + 4, column=6, value="G1F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 4, column=2, value="Goal").font = Font(bold=True, color="FF0000")
        goal_col, bot_col_off = 2, 4
    else:
        ws.cell(row=tr_start, column=2, value="3코너").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 2, column=5, value="◀━━━━━━━ (반시계방향)").font = Font(bold=True, size=11)
        ws.cell(row=tr_start + 4, column=5, value="G1F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 4, column=9, value="Goal").font = Font(bold=True, color="FF0000")
        goal_col, bot_col_off = 9, 3

    bot_start = tr_start + 5
    for ri in range(4):
        for ci in range(5):
            val = bot_grid[ri][ci]
            cell = ws.cell(row=bot_start + ri, column=bot_col_off + ci)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if val != "":
                cell.value, cell.font = int(val), Font(bold=True, size=11)
                if val in top3_nos: cell.fill = f_top
                elif val in dark_nos: cell.fill = f_dark
        ws.cell(row=bot_start + ri, column=goal_col).border = Border(right=goal_b)

def build_track_png(horses, meet="1"):
    is_jeju = (str(meet) == "2")
    top_grid, top3_nos, dark_nos = _place_horses_on_band(horses, meet, "3c", True)
    bot_grid, _, _ = _place_horses_on_band(horses, meet, "200m", False)

    S = 2
    img = Image.new("RGB", (680 * S, 350 * S), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    try:
        font_b = ImageFont.load_default(size=14 * S)
        font_s = ImageFont.load_default(size=12 * S)
    except Exception:
        font_b = ImageFont.load_default()
        font_s = ImageFont.load_default()

    draw.rounded_rectangle([30 * S, 118 * S, 650 * S, 222 * S], radius=52 * S, fill="#C6E0B4", outline="#548235", width=3 * S)

    if is_jeju:
        lbl_3c, lbl_g1f, goal_x = 515, 365, 115
        draw.line([(160 * S, 155 * S), (510 * S, 155 * S), (510 * S, 195 * S), (185 * S, 195 * S)], fill="#111111", width=3 * S)
        draw.polygon([(185 * S, 188 * S), (168 * S, 195 * S), (185 * S, 202 * S)], fill="#111111")
    else:
        lbl_3c, lbl_g1f, goal_x = 135, 290, 565
        draw.line([(520 * S, 155 * S), (170 * S, 155 * S), (170 * S, 195 * S), (495 * S, 195 * S)], fill="#111111", width=3 * S)
        draw.polygon([(495 * S, 188 * S), (512 * S, 195 * S), (495 * S, 202 * S)], fill="#111111")

    draw.text((lbl_3c * S, 124 * S), "3C", fill="#E00000", font=font_b)
    draw.text((lbl_g1f * S, 200 * S), "G1F (-200m)", fill="#E00000", font=font_b)
    draw.text(((goal_x - 16) * S, 200 * S), "Goal", fill="#E00000", font=font_b)

    for y in range(224 * S, 338 * S, 12 * S):
        draw.line([(goal_x * S, y), (goal_x * S, y + 6 * S)], fill="#E00000", width=3 * S)

    extra_map = {h["no"]: h.get("extra_m", 0.0) for h in horses}

    def draw_badge(x, y, val, show_extra=False):
        ex_m = extra_map.get(val, 0.0) if show_extra else 0.0
        bg, bd = ("#FFF2CC", "#D6B656") if val in top3_nos else (("#D9E1F2", "#6C8EBF") if val in dark_nos else ("#F5F5F5", "#BBBBBB"))
        if ex_m >= 9.0:
            bd = "#D9534F"
        draw.rounded_rectangle([x * S, y * S, (x + 36) * S, (y + 21) * S], radius=4 * S, fill=bg, outline=bd, width=2 * S)
        txt = str(val)
        tx = (x + (13 if len(txt) == 1 else 9)) * S
        draw.text((tx, (y + 3) * S), txt, fill="#111111", font=font_s)
        if ex_m >= 9.0:
            draw.text(((x + 21) * S, (y - 6) * S), f"+{int(round(ex_m))}m", fill="#D9534F", font=font_s)

    top_start_x = 300 if is_jeju else 130
    for ri in range(4):
        for ci in range(5):
            if top_grid[ri][ci] != "":
                draw_badge(top_start_x + ci * 50, 16 + ri * 24, top_grid[ri][ci], show_extra=True)

    bot_start_x = 260 if is_jeju else 185
    for ri in range(4):
        for ci in range(5):
            if bot_grid[ri][ci] != "":
                draw_badge(bot_start_x + ci * 50, 234 + ri * 24, bot_grid[ri][ci])

    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return buf.getvalue()

def build_track_zoom_html(horses, meet="1"):
    png_b64 = base64.b64encode(build_track_png(horses, meet=meet)).decode("utf-8")
    return f'''<div style="width:100%;border:1px solid #e0e0e0;border-radius:10px;background:#fff;overflow:hidden;position:relative;cursor:pointer;" onclick="openFull()">
      <img src="data:image/png;base64,{png_b64}" style="width:100%;height:auto;display:block;"/>
      <div style="position:absolute;right:8px;bottom:8px;background:rgba(0,0,0,0.65);color:#fff;font-size:11px;padding:4px 8px;border-radius:6px;">🔍 터치하여 전체화면 확대</div>
    </div>
    <script>
      function openFull() {{
        const pDoc = window.parent.document;
        if (pDoc.getElementById("kra-modal")) return;
        const modal = pDoc.createElement("div");
        modal.id = "kra-modal";
        modal.style.cssText = "position:fixed;inset:0;z-index:999999;background:rgba(0,0,0,0.92);display:flex;flex-direction:column;justify-content:center;align-items:center;touch-action:none;";
        modal.innerHTML = `
          <button id="kra-close" style="position:fixed;top:16px;right:16px;z-index:1000000;background:#ff4b4b;color:#fff;border:none;border-radius:8px;padding:10px 16px;font-size:15px;font-weight:bold;cursor:pointer;">✕ 닫기</button>
          <div style="color:#ddd;font-size:12px;position:fixed;top:22px;left:16px;">두 손가락 확대/축소 · 드래그 이동</div>
          <img id="kra-fpic" src="data:image/png;base64,{png_b64}" style="width:96vw;max-width:1100px;height:auto;background:#fff;border-radius:8px;transform-origin:center center;"/>
        `;
        pDoc.body.appendChild(modal);
        const pic = pDoc.getElementById("kra-fpic");
        let sc=1, px=0, py=0, d0=0, x0=0, y0=0, drag=false;
        const dist=(t)=>Math.hypot(t[0].clientX-t[1].clientX, t[0].clientY-t[1].clientY);
        const upd=()=>{{ pic.style.transform=`translate(${{px}}px,${{py}}px) scale(${{sc}})`; }};
        modal.addEventListener("touchstart",e=>{{
          if(e.target.id==="kra-close") return;
          if(e.touches.length===2){{ d0=dist(e.touches); }}
          else if(e.touches.length===1 && sc>1){{ drag=true; x0=e.touches[0].clientX-px; y0=e.touches[0].clientY-py; }}
        }},{{passive:false}});
        modal.addEventListener("touchmove",e=>{{
          e.preventDefault();
          if(e.touches.length===2 && d0>0){{
            const d1=dist(e.touches); sc=Math.min(4,Math.max(1,sc*(d1/d0))); d0=d1;
            if(sc===1){{ px=0; py=0; }} upd();
          }} else if(e.touches.length===1 && drag && sc>1){{
            px=e.touches[0].clientX-x0; py=e.touches[0].clientY-y0; upd();
          }}
        }},{{passive:false}});
        modal.addEventListener("touchend",()=>{{ drag=false; }});
        pDoc.getElementById("kra-close").onclick = ()=> modal.remove();
      }}
    </script>'''
