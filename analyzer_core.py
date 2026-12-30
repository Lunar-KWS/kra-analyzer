import os, re, requests, pandas as pd
from datetime import datetime, timedelta
from openpyxl.styles import PatternFill, Alignment, Font

try:
    import streamlit as st
    SERVICE_KEY = st.secrets["SERVICE_KEY"]
except Exception:
    SERVICE_KEY = os.environ.get("SERVICE_KEY", "")

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

def fetch(path, q):
    host = "apis.data.go.kr"
    r = requests.get(f"https://{host}{path}?serviceKey={SERVICE_KEY}&{q}&_type=json", headers=HEADERS)
    if r.status_code == 200:
        try:
            it = r.json()['response']['body']['items']
            d = it.get('item', []) if it else []
            return d if isinstance(d, list) else [d]
        except Exception: return []
    return []

def parse_wg_num(wg_str):
    m = re.match(r"(\d+)", str(wg_str or "").strip())
    return int(m.group(1)) if m else 0

def parse_int_safe(val):
    s = str(val or "").strip()
    return int(float(s)) if re.match(r"^-?\d+(\.\d+)?$", s) else 0

def is_scratched(h: dict) -> bool:
    all_vals = " ".join(str(v) for v in h.values() if v is not None)
    if any(k in all_vals for k in ("취소", "제외", "실격")): return True
    jk = str(h.get("jkName", "") or "").strip()
    if jk in ("", "-", "없음"): return True
    if float(h.get("wgBudam", 0) or 0) <= 0: return True
    return False

def get_top5_people_2m(hist_df: pd.DataFrame, rc_date_str: str, col_name: str, label: str, min_cnt: int = 10) -> list:
    if hist_df.empty or col_name not in hist_df.columns: return []
    dt_target = datetime.strptime(rc_date_str, "%Y%m%d")
    dt_2m_ago = (dt_target - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m_ago) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    if sub.empty: return []
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    stats = sub.groupby(col_name).agg(rides=("ord_num", "count"), places=("is_place", "sum")).reset_index()
    stats = stats[stats["rides"] >= min_cnt]
    if stats.empty: return []
    stats["place_rate"] = (stats["places"] / stats["rides"] * 100.0).round(1)
    top5 = stats.sort_values(by=["place_rate", "places"], ascending=[False, False]).head(5)
    return top5[col_name].tolist()

def get_combo_pairs(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "trName" not in hist_df.columns or "jkName" not in hist_df.columns: return set()
    dt_2m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    st_df = sub.groupby(["trName", "jkName"]).agg(cnt=("ord_num", "count"), plc=("is_place", "sum")).reset_index()
    st_df = st_df[(st_df["cnt"] >= 3) & ((st_df["plc"] / st_df["cnt"]) >= 0.45)]
    return set(zip(st_df["trName"], st_df["jkName"]))

def get_high_div_jockeys(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "plcOdds" not in hist_df.columns: return set()
    dt_3m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=90)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_3m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub["plc_odds"] = pd.to_numeric(sub["plcOdds"], errors="coerce").fillna(0.0)
    upset_hits = sub[(sub["ord_num"] <= 3) & (sub["plc_odds"] >= 3.0)]
    if upset_hits.empty: return set()
    vc = upset_hits["jkName"].value_counts()
    return set(vc[vc >= 2].index.tolist())

def load_1y_history(meet: str, meet_name: str) -> list:
    cache_dir = os.path.abspath("cache")
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = os.path.join(cache_dir, f"hist_1y_{meet_name}.pkl")
    now_dt = datetime.now()
    cutoff_1y = (now_dt - timedelta(days=365)).strftime("%Y%m%d")

    cached_rows, latest_cached_date = [], ""
    if os.path.exists(cache_path):
        try:
            df_c = pd.read_pickle(cache_path)
            if not df_c.empty:
                cached_rows = [x for x in df_c.to_dict("records") if str(x.get("rcDate", "")) >= cutoff_1y]
                if cached_rows:
                    latest_cached_date = max(str(x.get("rcDate", "")) for x in cached_rows)
        except Exception:
            cached_rows = []

    start_dt = datetime.strptime(latest_cached_date, "%Y%m%d") if latest_cached_date else (now_dt - timedelta(days=365))
    days_gap = max(0, (now_dt - start_dt).days)
    new_rows = []
    for i in range(days_gap + 1):
        d = start_dt + timedelta(days=i)
        if d.weekday() in (4, 5, 6):
            rows = fetch("/B551015/API214_1/RaceDetailResult_1", f"pageNo=1&numOfRows=300&meet={meet}&rc_date={d.strftime('%Y%m%d')}")
            if rows: new_rows.extend(rows)

    merged = {}
    for x in (cached_rows + new_rows):
        d_s = str(x.get("rcDate", ""))
        if d_s >= cutoff_1y:
            merged[(d_s, parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = x

    final_list = list(merged.values())
    if final_list:
        pd.DataFrame(final_list).to_pickle(cache_path)
    return final_list

def build_formation_grid(horses, meet="1"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    top3_nos = {h["no"] for h in ranked[:3]}
    dark_nos = {h["no"] for h in ranked[3:] if h.get("upset_score", 0) >= 15}

    def get_s1(h):
        v = h.get("adj_s1f", 0.0)
        return v if v > 0 else (17.2 if meet == "2" else (13.9 if h.get("is_front") else 14.8))

    s1_sorted = sorted(horses, key=lambda x: (get_s1(x), x["no"]))
    n = len(s1_sorted)
    is_jeju = (str(meet) == "2")

    col_assign = {}
    for idx, h in enumerate(s1_sorted):
        if idx == 0 and h.get("is_front"): rank_col = 4
        elif idx < max(2, n * 0.35): rank_col = 3
        elif idx < max(4, n * 0.70): rank_col = 2
        elif idx < n - 1: rank_col = 1
        else: rank_col = 0
        col_assign[h["no"]] = rank_col if is_jeju else (4 - rank_col)

    grid = [["" for _ in range(5)] for _ in range(4)]
    col_order = range(4, -1, -1) if is_jeju else range(5)

    for h in sorted(horses, key=lambda x: -x["no"]):
        no = h["no"]
        c = col_assign[no]
        pref_rows = [3, 2, 1, 0] if no <= 3 else ([2, 1, 3, 0] if no <= 6 else ([1, 0, 2, 3] if no <= 9 else [0, 1, 2, 3]))
        placed = False
        for r in pref_rows:
            if grid[r][c] == "":
                grid[r][c] = no
                placed = True
                break
        if not placed:
            for r in pref_rows:
                for cc in col_order:
                    if grid[r][cc] == "":
                        grid[r][cc] = no
                        placed = True
                        break
                if placed: break
    return grid, top3_nos, dark_nos

def write_formation_to_excel(ws, horses, meet="1"):
    grid, top3_nos, dark_nos = build_formation_grid(horses, meet=meet)
    start_r = ws.max_row + 3
    title = "◀ 추입(후미)     [ 제주(시계방향) 경주 초반 전개 예상도 (진행방향 ➔) ]     선행(앞선) ▶" if str(meet) == "2" else "◀ 선행(앞선)     [ 반시계방향 경주 초반 전개 예상도 (◀ 진행방향) ]     추입(후미) ▶"
    ws.cell(row=start_r, column=2, value=title).font = Font(bold=True)

    fill_top = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    fill_dark = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_bg = PatternFill(start_color="F9F9F9", end_color="F9F9F9", fill_type="solid")

    for r_idx, row_vals in enumerate(grid):
        for c_idx, val in enumerate(row_vals):
            cell = ws.cell(row=start_r + 1 + r_idx, column=2 + c_idx)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if val != "":
                cell.value = int(val)
                cell.font = Font(bold=True, size=11)
                if val in top3_nos: cell.fill = fill_top
                elif val in dark_nos: cell.fill = fill_dark
                else: cell.fill = fill_bg

def save_race_sheet(writer, horses, rc_no, target_dist, is_past_date, meet="1"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    res_list = []
    for idx, h in enumerate(ranked, start=1):
        hist, feat = h["hist"], h.get("feat", {})
        u_sc, u_rsn = h.get("upset_score", 0), h.get("upset_reason", "-")
        if idx <= 3:
            dh_label = f"주력({u_rsn})" if u_sc >= 20 else "주력(상위권)"
        elif u_sc >= 25:
            dh_label = f"🔥강력복병({u_rsn})"
        elif u_sc >= 15:
            dh_label = f"⚡주의복병({u_rsn})"
        else:
            dh_label = "-"

        row_dict = {"예상순위": idx, "종합점수": h["final_score"], "복병지수": u_sc}
        if is_past_date:
            row_dict["실제착순"] = h["actual_ord"]
        row_dict.update({
            "마번": h["no"], "마명": h["name"], "등급": h["rank"], "기수": h["jk"], "조교사": h["tr"], "부담중량": h["budam"],
            "각질": "선행/선입" if h["is_front"] else "추입/자유",
            "해당거리최고기록": h["dist_best"], "해당거리평균기록": h["dist_avg"],
            "스피드지수": feat.get("avg_spd", "-"),
            "최고환산기록": f"{feat['best_conv']}초" if feat.get("best_conv", 0) > 0 else "-",
            "최근3전환산평균": f"{feat['recent3_conv']}초" if feat.get("recent3_conv", 0) > 0 else "-",
            "스피드 변화": feat.get("trend_slope", 0.0),
            "평균S1F": h["adj_s1f"] if h["adj_s1f"] > 0 else "-",
            "평균G3F": h["avg_g3f"] if h["avg_g3f"] < 99 else "-",
            "평균G1F": h["avg_g1f"] if h["avg_g1f"] < 99 else "-",
            "직전주로": hist[0]["track"] if hist else "주심/신마",
            "채점상세내역": h["reason_str"],
            "복병구분": dh_label
        })
        res_list.append(row_dict)

df_r = pd.DataFrame(res_list)
sh_name = f"{rc_no}경주({target_dist}m)"
df_r.to_excel(writer, sheet_name=sh_name, index=False)
ws = writer.sheets[sh_name]
fill_top = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
fill_dark = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
last_col = ws.max_column
for r_i in range(2, ws.max_row + 1):
dh_val = str(ws.cell(row=r_i, column=last_col).value or "")
if r_i <= 4:
for c in ws[r_i]: c.fill = fill_top
elif "🔥강력복병" in dh_val or "⚡주의복병" in dh_val:
for c in ws[r_i]: c.fill = fill_dark
for col in ws.columns:
ws.column_dimensions[col[0].column_letter].width = min(max((len(str(c.value or "")) * 1.5 for c in col), default=10) + 3, 70)
write_formation_to_excel(ws, horses, meet=meet)
    df_r = pd.DataFrame(res_list)
    sh_name = f"{rc_no}경주({target_dist}m)"
    df_r.to_excel(writer, sheet_name=sh_name, index=False)
    ws = writer.sheets[sh_name]
    fill_top = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    fill_dark = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    last_col = ws.max_column
    for r_i in range(2, ws.max_row + 1):
        dh_val = str(ws.cell(row=r_i, column=last_col).value or "")
        if r_i <= 4:
            for c in ws[r_i]: c.fill = fill_top
        elif "🔥강력복병" in dh_val or "⚡주의복병" in dh_val:
            for c in ws[r_i]: c.fill = fill_dark
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max((len(str(c.value or "")) * 1.5 for c in col), default=10) + 3, 70)
    write_formation_to_excel(ws, horses, meet=meet)
