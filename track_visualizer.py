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
    for h in sorted(horses, key=lambda x: -x["no"]):
        no, c = h["no"], col_assign[h["no"]]
        if is_top_band:
            pref = [3, 2, 1, 0] if no <= 3 else ([2, 1, 3, 0] if no <= 6 else ([1, 0, 2, 3] if no <= 9 else [0, 1, 2, 3]))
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

def build_track_svg(horses, meet="1"):
    is_jeju = (str(meet) == "2")
    top_grid, top3_nos, dark_nos = _place_horses_on_band(horses, meet, "3c", True)
    bot_grid, _, _ = _place_horses_on_band(horses, meet, "200m", False)

    def badge_color(no):
        if no in top3_nos: return "#FFF2CC", "#D6B656"
        if no in dark_nos: return "#D9E1F2", "#6C8EBF"
        return "#F5F5F5", "#CCCCCC"

    items = []
    # 상단 3코너 마번 배치 (코너 진입부 방향으로 이동)
    top_start_x = 300 if is_jeju else 130
    for ri in range(4):
        for ci in range(5):
            val = top_grid[ri][ci]
            if val != "":
                bg, bd = badge_color(val)
                x, y = top_start_x + ci * 50, 16 + ri * 24
                items.append(f'<rect x="{x}" y="{y}" width="34" height="20" rx="4" fill="{bg}" stroke="{bd}"/><text x="{x+17}" y="{y+14}" font-size="12" font-weight="bold" text-anchor="middle" fill="#111">{val}</text>')

    # 하단 G1F(결승선 200m 전) 마번 배치 (Goal 점선과 충분히 이격)
    bot_start_x = 260 if is_jeju else 185
    for ri in range(4):
        for ci in range(5):
            val = bot_grid[ri][ci]
            if val != "":
                bg, bd = badge_color(val)
                x, y = bot_start_x + ci * 50, 234 + ri * 24
                items.append(f'<rect x="{x}" y="{y}" width="34" height="20" rx="4" fill="{bg}" stroke="{bd}"/><text x="{x+17}" y="{y+14}" font-size="12" font-weight="bold" text-anchor="middle" fill="#111">{val}</text>')

    if is_jeju:
        lbl_3c, lbl_g1f, goal_x = 515, 365, 115
        arrow = '<path d="M 160 155 L 490 155 Q 535 155 535 175 Q 535 195 490 195 L 185 195" fill="none" stroke="#111" stroke-width="3"/><polygon points="185,189 170,195 185,201" fill="#111"/>'
    else:
        lbl_3c, lbl_g1f, goal_x = 135, 290, 565
        arrow = '<path d="M 520 155 L 190 155 Q 145 155 145 175 Q 145 195 190 195 L 495 195" fill="none" stroke="#111" stroke-width="3"/><polygon points="495,189 510,195 495,201" fill="#111"/>'

    svg = f'''<div style="border:1px solid #e0e0e0;border-radius:10px;background:#fff;padding:6px;font-family:sans-serif;">
      <div style="display:flex;justify-content:flex-end;gap:6px;margin-bottom:6px;">
        <button onclick="zoomTrack(1.3)" style="padding:4px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">🔍 확대 +</button>
        <button onclick="zoomTrack(0.77)" style="padding:4px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">축소 -</button>
        <button onclick="resetTrack()" style="padding:4px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">한화면 맞춤</button>
      </div>
      <div id="trackWrap" style="width:100%;overflow:auto;-webkit-overflow-scrolling:touch;">
        <svg id="trackSvg" viewBox="0 0 680 350" xmlns="http://w3.org" style="width:100%;height:auto;display:block;">
          <rect x="30" y="118" width="620" height="104" rx="52" fill="#C6E0B4" stroke="#548235" stroke-width="2.5"/>
          {arrow}
          <text x="{lbl_3c}" y="138" font-size="15" font-weight="bold" fill="#E00000">3코너</text>
          <text x="{lbl_g1f}" y="214" font-size="15" font-weight="bold" fill="#E00000">G1F (전방200m)</text>
          <text x="{goal_x}" y="214" font-size="15" font-weight="bold" fill="#E00000" text-anchor="middle">Goal</text>
          <line x1="{goal_x}" y1="222" x2="{goal_x}" y2="338" stroke="#E00000" stroke-width="3" stroke-dasharray="5,5"/>
          {''.join(items)}
        </svg>
      </div>
      <script>
        var curScale = 100;
        function zoomTrack(factor) {{
          curScale = Math.min(300, Math.max(100, Math.round(curScale * factor)));
          document.getElementById('trackSvg').style.width = curScale + '%';
        }}
        function resetTrack() {{
          curScale = 100;
          document.getElementById('trackSvg').style.width = '100%';
        }}
      </script>
    </div>'''
    return svg
