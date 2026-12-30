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
    # 상단(3F): 반시계(서울/부경)는 좌측(0)이 선두, 시계(제주)는 우측(4)이 선두
    # 하단(G1F): 반시계(서울/부경)는 우측(4)이 선두(Goal향함), 시계(제주)는 좌측(0)이 선두
    go_right = is_jeju if is_top_band else (not is_jeju)

    col_assign = {}
    for idx, h in enumerate(sorted_h):
        rc = 4 if idx == 0 else (3 if idx < max(2, n * 0.35) else (2 if idx < max(4, n * 0.7) else (1 if idx < n - 1 else 0)))
        col_assign[h["no"]] = rc if go_right else (4 - rc)

    grid = [["" for _ in range(5)] for _ in range(4)]
    col_order = range(4, -1, -1) if go_right else range(5)
    for h in sorted(horses, key=lambda x: -x["no"]):
        no, c = h["no"], col_assign[h["no"]]
        # 내측 펜스(트랙에 가장 가까운 줄): 상단 밴드는 3행(맨 아래), 하단 밴드는 0행(맨 위)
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
    # 1. 상단 3F 구간 (4행, B~F열)
    for ri in range(4):
        for ci in range(5):
            val = top_grid[ri][ci]
            cell = ws.cell(row=sr + ri, column=2 + ci)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if val != "":
                cell.value, cell.font = int(val), Font(bold=True, size=11)
                if val in top3_nos: cell.fill = f_top
                elif val in dark_nos: cell.fill = f_dark

    # 2. 중앙 연두색 경주로 타원 트랙 (5행, A~H열)
    tr_start = sr + 4
    for ri in range(5):
        for ci in range(8):
            c = ws.cell(row=tr_start + ri, column=1 + ci)
            c.fill = f_track
            c.alignment = Alignment(horizontal="center", vertical="center")
            top_s = thin_b if ri == 0 else None
            bot_s = thin_b if ri == 4 else None
            lft_s = thin_b if ci == 0 else None
            rgt_s = thin_b if ci == 7 else None
            c.border = Border(top=top_s, bottom=bot_s, left=lft_s, right=rgt_s)

    if is_jeju:
        ws.cell(row=tr_start, column=6, value="3F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 2, column=4, value="━━━━━➔ (시계방향)").font = Font(bold=True, size=11)
        ws.cell(row=tr_start + 4, column=4, value="G1F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 4, column=2, value="Goal").font = Font(bold=True, color="FF0000")
        goal_col = 2
    else:
        ws.cell(row=tr_start, column=2, value="3F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 2, column=4, value="◀━━━━━ (반시계방향)").font = Font(bold=True, size=11)
        ws.cell(row=tr_start + 4, column=4, value="G1F").font = Font(bold=True, color="FF0000")
        ws.cell(row=tr_start + 4, column=7, value="Goal").font = Font(bold=True, color="FF0000")
        goal_col = 7

    # 3. 하단 G1F -> Goal 직선 구간 (4행, C~G열) + 빨간 결승선 점선
    bot_start = tr_start + 5
    for ri in range(4):
        for ci in range(5):
            val = bot_grid[ri][ci]
            cell = ws.cell(row=bot_start + ri, column=3 + ci)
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
    # 상단 3F 마번 배치
    for ri in range(4):
        for ci in range(5):
            val = top_grid[ri][ci]
            if val != "":
                bg, bd = badge_color(val)
                x, y = 110 + ci * 52, 16 + ri * 24
                items.append(f'<rect x="{x}" y="{y}" width="34" height="20" rx="4" fill="{bg}" stroke="{bd}"/><text x="{x+17}" y="{y+14}" font-size="12" font-weight="bold" text-anchor="middle" fill="#111">{val}</text>')

    # 하단 G1F 마번 배치
    for ri in range(4):
        for ci in range(5):
            val = bot_grid[ri][ci]
            if val != "":
                bg, bd = badge_color(val)
                x, y = 160 + ci * 52, 232 + ri * 24
                items.append(f'<rect x="{x}" y="{y}" width="34" height="20" rx="4" fill="{bg}" stroke="{bd}"/><text x="{x+17}" y="{y+14}" font-size="12" font-weight="bold" text-anchor="middle" fill="#111">{val}</text>')

    if is_jeju:
        lbl_3f, lbl_g1f, goal_x = 340, 260, 145
        arrow = '<path d="M 160 155 L 360 155 Q 395 155 395 175 Q 395 195 360 195 L 180 195" fill="none" stroke="#111" stroke-width="3"/><polygon points="180,189 166,195 180,201" fill="#111"/>'
    else:
        lbl_3f, lbl_g1f, goal_x = 120, 260, 435
        arrow = '<path d="M 380 155 L 180 155 Q 145 155 145 175 Q 145 195 180 195 L 360 195" fill="none" stroke="#111" stroke-width="3"/><polygon points="360,189 374,195 360,201" fill="#111"/>'

    svg = f'''<svg width="100%" viewBox="0 0 560 340" xmlns="http://w3.org" style="max-width:680px;background:#fff;border:1px solid #eee;border-radius:8px;">
      <rect x="40" y="118" width="480" height="104" rx="52" fill="#C6E0B4" stroke="#548235" stroke-width="2"/>
      {arrow}
      <text x="{lbl_3f}" y="138" font-size="14" font-weight="bold" fill="#E00000">3F</text>
      <text x="{lbl_g1f}" y="214" font-size="14" font-weight="bold" fill="#E00000">G1F</text>
      <text x="{goal_x}" y="214" font-size="14" font-weight="bold" fill="#E00000" text-anchor="middle">Goal</text>
      <line x1="{goal_x}" y1="222" x2="{goal_x}" y2="332" stroke="#E00000" stroke-width="3" stroke-dasharray="5,5"/>
      {''.join(items)}
    </svg>'''
    return svg
