def build_formation_grid(horses, meet="1", stage="3c"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    top3_nos = {h["no"] for h in ranked[:3]}
    dark_nos = {h["no"] for h in ranked[3:] if h.get("upset_score", 0) >= 15}

    def get_stage_metric(h):
        hist = h.get("hist", [])
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        g3 = h["avg_g3f"] if h.get("avg_g3f", 99) < 99 else (51.0 if meet == "2" else 38.8)
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        if stage == "3c":
            c3_vals = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
            c3_avg = (sum(c3_vals) / len(c3_vals)) if c3_vals else (3.5 if h.get("is_front") else 7.5)
            return (c3_avg * 0.6) + (s1 * 0.4)
        else:
            # 결승선 200m 전: 3코너 위치에서 G3F·G1F 추입 탄력 반영
            c3_vals = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
            c3_avg = (sum(c3_vals) / len(c3_vals)) if c3_vals else (3.5 if h.get("is_front") else 7.5)
            return (c3_avg * 0.35) + (g3 * 0.45) + (g1 * 0.2)

    sorted_h = sorted(horses, key=lambda x: (get_stage_metric(x), x["no"]))
    n = len(sorted_h)
    is_jeju = (str(meet) == "2")
    col_assign = {}
    for idx, h in enumerate(sorted_h):
        rc = 4 if idx == 0 else (3 if idx < max(2, n * 0.35) else (2 if idx < max(4, n * 0.7) else (1 if idx < n - 1 else 0)))
        col_assign[h["no"]] = rc if is_jeju else (4 - rc)

    grid = [["" for _ in range(5)] for _ in range(4)]
    col_order = range(4, -1, -1) if is_jeju else range(5)
    for h in sorted(horses, key=lambda x: -x["no"]):
        no, c = h["no"], col_assign[h["no"]]
        pref = [3, 2, 1, 0] if no <= 3 else ([2, 1, 3, 0] if no <= 6 else ([1, 0, 2, 3] if no <= 9 else [0, 1, 2, 3]))
        placed = False
        for r in pref:
            if grid[r][c] == "":
                grid[r][c] = no
                placed = True
                break
        if not placed:
            for r in pref:
                for cc in col_order:
                    if grid[r][cc] == "":
                        grid[r][cc] = no
                        placed = True
                        break
                if placed:
                    break
    return grid, top3_nos, dark_nos

def save_race_sheet(writer, horses, rc_no, target_dist, is_past_date, meet="1"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    res_list = []
    for idx, h in enumerate(ranked, start=1):
        hist, feat = h["hist"], h.get("feat", {})
        u_sc, u_rsn = h.get("upset_score", 0), h.get("upset_reason", "-")
        dh = f"주력({u_rsn})" if idx <= 3 and u_sc >= 20 else ("주력(상위권)" if idx <= 3 else (f"🔥강력복병({u_rsn})" if u_sc >= 25 else (f"⚡주의복병({u_rsn})" if u_sc >= 15 else "-")))
        row = {"예상순위": idx, "종합점수": h["final_score"], "복병지수": u_sc}
        if is_past_date:
            row["실제착순"] = h["actual_ord"]
        row.update({"마번": h["no"], "마명": h["name"], "등급": h["rank"], "기수": h["jk"], "조교사": h["tr"], "부담중량": h["budam"], "각질": "선행/선입" if h["is_front"] else "추입/자유", "해당거리최고기록": h["dist_best"], "해당거리평균기록": h["dist_avg"], "스피드지수": feat.get("avg_spd", "-"), "최고환산기록": f"{feat['best_conv']}초" if feat.get("best_conv", 0) > 0 else "-", "최근3전환산평균": f"{feat['recent3_conv']}초" if feat.get("recent3_conv", 0) > 0 else "-", "스피드 변화": feat.get("trend_slope", 0.0), "평균S1F": h["adj_s1f"] if h["adj_s1f"] > 0 else "-", "평균G3F": h["avg_g3f"] if h["avg_g3f"] < 99 else "-", "평균G1F": h["avg_g1f"] if h["avg_g1f"] < 99 else "-", "직전주로": hist[0]["track"] if hist else "주심/신마", "채점상세내역": h["reason_str"], "복병구분": dh})
        res_list.append(row)
    sh_name = f"{rc_no}경주({target_dist}m)"
    pd.DataFrame(res_list).to_excel(writer, sheet_name=sh_name, index=False)
    ws = writer.sheets[sh_name]
    f_top, f_dark = PatternFill("solid", fgColor="FFF2CC"), PatternFill("solid", fgColor="D9E1F2")
    for r_i in range(2, ws.max_row + 1):
        dv = str(ws.cell(row=r_i, column=ws.max_column).value or "")
        if r_i <= 4:
            for c in ws[r_i]: c.fill = f_top
        elif "🔥강력복병" in dv or "⚡주의복병" in dv:
            for c in ws[r_i]: c.fill = f_dark

    for stage, label in [("3c", "① 3코너 진입 지점 전개도"), ("200m", "② 결승선 200m 전 전개도")]:
        grid, top3_nos, dark_nos = build_formation_grid(horses, meet=meet, stage=stage)
        sr = ws.max_row + 2
        dir_txt = "◀ 추입 [ 제주(시계방향) " + label + " ➔ ] 선행 ▶" if str(meet) == "2" else "◀ 선행 [ 반시계방향 " + label + " ◀ ] 추입 ▶"
        ws.cell(row=sr, column=2, value=dir_txt).font = Font(bold=True)
        for ri, rv in enumerate(grid):
            for ci, val in enumerate(rv):
                cell = ws.cell(row=sr + 1 + ri, column=2 + ci)
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if val != "":
                    cell.value, cell.font = int(val), Font(bold=True, size=11)
                    if val in top3_nos: cell.fill = f_top
                    elif val in dark_nos: cell.fill = f_dark
