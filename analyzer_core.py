import os, re, time, requests, urllib3, pandas as pd
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from openpyxl.styles import PatternFill, Alignment, Font
from track_visualizer import draw_track_diagram_excel

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    import streamlit as st
    SERVICE_KEY = st.secrets["SERVICE_KEY"]
except Exception:
    SERVICE_KEY = os.environ.get("SERVICE_KEY", "")

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
_SESSION = requests.Session()
_SESSION.headers.update(HEADERS)

def fetch(path, q, retries=2, timeout=8):
    host = "apis." + "data.go.kr"
    url = f"https://{host}{path}?serviceKey={SERVICE_KEY}&{q}&_type=json"
    for attempt in range(retries):
        try:
            r = _SESSION.get(url, timeout=timeout)
            if r.status_code == 200:
                js = r.json()
                if "response" in js:
                    it = js["response"]["body"]["items"]
                    d = it.get("item", []) if it else []
                    return d if isinstance(d, list) else [d]
        except Exception:
            pass
        if attempt < retries - 1:
            time.sleep(0.4 * (attempt + 1))
    return []

def fetch_many(tasks, max_workers=8):
    """(path, query) 튜플 리스트를 최대 8개 스레드로 동시 수집"""
    if not tasks:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = [ex.submit(fetch, p, q) for p, q in tasks]
        results = []
        for f in futures:
            res = f.result()
            if res:
                results.extend(res)
        return results

def parse_wg_num(wg_str):
    m = re.match(r"(\d+)", str(wg_str or "").strip())
    return int(m.group(1)) if m else 0

def parse_int_safe(val):
    s = str(val or "").strip()
    return int(float(s)) if re.match(r"^-?\d+(\.\d+)?$", s) else 0

def is_scratched(h: dict) -> bool:
    if not isinstance(h, dict):
        return True
    check_keys = ("ordBigo", "bigo", "cancle", "cancel", "status", "chgItem", "chgReason", "rcRslt", "remarks")
    for k in check_keys:
        val = str(h.get(k, "") or "").strip()
        if any(w in val for w in ("취소", "제외", "실격", "중지")):
            return True
    all_vals = " ".join(str(v) for v in h.values() if v is not None)
    if any(w in all_vals for w in ("출전취소", "경주제외", "출전제외", "발주제외", "마필취소")):
        return True
    jk = str(h.get("jkName", "") or "").strip()
    if jk in ("", "-", "없음", "취소", "제외"):
        return True
    try:
        if float(h.get("wgBudam", 0) or 0) <= 0:
            return True
    except Exception:
        return True
    return False

def get_top5_people_2m(hist_df: pd.DataFrame, rc_date_str: str, col_name: str, label: str, min_cnt: int = 10) -> list:
    if hist_df.empty or col_name not in hist_df.columns:
        return []
    dt_2m_ago = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m_ago) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    if sub.empty:
        return []
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    st_df = sub.groupby(col_name).agg(rides=("ord_num", "count"), places=("is_place", "sum")).reset_index()
    st_df = st_df[st_df["rides"] >= min_cnt]
    if st_df.empty:
        return []
    st_df["rate"] = (st_df["places"] / st_df["rides"] * 100.0).round(1)
    return st_df.sort_values(by=["rate", "places"], ascending=[False, False]).head(5)[col_name].tolist()

def get_combo_pairs(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "trName" not in hist_df.columns or "jkName" not in hist_df.columns:
        return set()
    dt_2m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    st_df = sub.groupby(["trName", "jkName"]).agg(cnt=("ord_num", "count"), plc=("is_place", "sum")).reset_index()
    st_df = st_df[(st_df["cnt"] >= 3) & ((st_df["plc"] / st_df["cnt"]) >= 0.45)]
    return set(zip(st_df["trName"], st_df["jkName"]))

def get_high_div_jockeys(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "plcOdds" not in hist_df.columns:
        return set()
    dt_3m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=90)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_3m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub["plc_odds"] = pd.to_numeric(sub["plcOdds"], errors="coerce").fillna(0.0)
    hits = sub[(sub["ord_num"] <= 3) & (sub["plc_odds"] >= 3.0)]
    if hits.empty:
        return set()
    vc = hits["jkName"].value_counts()
    return set(vc[vc >= 2].index.tolist())

def load_1y_history(meet: str, meet_name: str) -> list:
    os.makedirs("cache", exist_ok=True)
    cache_path = os.path.join("cache", f"hist_1y_{meet_name}.pkl")
    now_dt = datetime.now()
    cutoff_1y = (now_dt - timedelta(days=365)).strftime("%Y%m%d")
    today_str = now_dt.strftime("%Y%m%d")
    cached_rows, latest_date = [], ""
    if os.path.exists(cache_path):
        try:
            df_c = pd.read_pickle(cache_path)
            if not df_c.empty:
                cached_rows = [x for x in df_c.to_dict("records") if str(x.get("rcDate", "")) >= cutoff_1y]
                if cached_rows:
                    latest_date = max(str(x.get("rcDate", "")) for x in cached_rows)
        except Exception:
            cached_rows = []
    start_dt = (datetime.strptime(latest_date, "%Y%m%d") + timedelta(days=1)) if latest_date else (now_dt - timedelta(days=365))
    tasks = []
    for i in range(max(0, (now_dt - start_dt).days) + 1):
        d = start_dt + timedelta(days=i)
        d_s = d.strftime("%Y%m%d")
        if d.weekday() in (4, 5, 6) and d_s < today_str:
            tasks.append(("/B551015/API214_1/RaceDetailResult_1", f"pageNo=1&numOfRows=300&meet={meet}&rc_date={d_s}"))
    new_rows = fetch_many(tasks, max_workers=8)
    merged = {}
    for x in (cached_rows + new_rows):
        d_s = str(x.get("rcDate", ""))
        if d_s >= cutoff_1y:
            merged[(d_s, parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = x
    final_list = list(merged.values())
    if final_list and new_rows:
        pd.DataFrame(final_list).to_pickle(cache_path)
    return final_list


def _parse_kra_web_chulmapyo(meet: str, rc_date: str) -> list:
    """한국마사회 공식 홈페이지(race.kra.co.kr) 출마표 HTML 직접 파싱 (SSL 우회 포함)"""
    entries = []
    dom = "race." + "kra.co.kr"
    web_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Referer": f"https://{dom}/chulmapyo/chulmapyoList.do",
        "Accept-Language": "ko-KR,ko;q=0.9",
    }
    urls = [
        f"https://{dom}/chulmapyo/chulmapyoList.do?Act=02&Sub=1&meet={meet}&rcDate={rc_date}",
        f"https://{dom}/chulmapyo/chulmapyoAllList.do?Act=02&Sub=1&meet={meet}&rcDate={rc_date}",
        f"http://{dom}/chulmapyo/chulmapyoList.do?Act=02&Sub=1&meet={meet}&rcDate={rc_date}",
    ]
    html = ""
    for u in urls:
        try:
            r = requests.get(u, headers=web_headers, timeout=8, verify=False)
            if r.status_code == 200 and len(r.text) > 1000:
                r.encoding = "euc-kr" if "euc-kr" in r.text.lower() else (r.apparent_encoding or "utf-8")
                if "경주" in r.text:
                    html = r.text
                    break
        except Exception:
            continue

    if not html:
        return []

    cur_rc, cur_dist, cur_rank = 0, 1200, ""
    for tbl in re.findall(r"<table[^>]*>(.*?)</table>", html, re.S | re.I):
        plain_hdr = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tbl[:1200])).strip()
        m_rc = re.search(r"제?\s*(\d{1,2})\s*경주", plain_hdr)
        m_dist = re.search(r"(\d{3,4})\s*m", plain_hdr, re.I)
        if m_rc and m_dist:
            cur_rc = int(m_rc.group(1))
            cur_dist = int(m_dist.group(1))
            m_rk = re.search(r"([국혼]\s*\d\s*등급|오픈|OPEN)", plain_hdr, re.I)
            cur_rank = re.sub(r"\s+", "", m_rk.group(1)) if m_rk else ""

        if cur_rc <= 0:
            continue

        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S | re.I):
            cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", td)).strip() for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
            if len(cells) < 6 or not cells[0].isdigit():
                continue
            no = int(cells[0])
            if not (1 <= no <= 16):
                continue

            row_txt = " ".join(cells)
            is_cancel = any(k in row_txt for k in ("취소", "제외", "실격"))
            hr_name = re.sub(r"\(.*?\)|\[.*?\]", "", cells[1]).strip()
            budam, jk_name, tr_name, wg_hr, rating, age = 0.0, "", "", "", 0, 3

            for c in cells[2:]:
                c_clean = re.sub(r"\(.*?\)", "", c).strip()
                if budam == 0.0 and re.match(r"^\d{2}(\.\d)?$", c_clean) and 47.0 <= float(c_clean) <= 66.0:
                    budam = float(c_clean)
                elif re.match(r"^[가-힣]{2,4}$", c_clean):
                    if not jk_name:
                        jk_name = c_clean
                    elif not tr_name:
                        tr_name = c_clean
                elif not wg_hr and re.match(r"^\d{3}\s*\([+-]?\d+\)$", c):
                    wg_hr = c
                elif rating == 0 and c_clean.isdigit() and 15 <= int(c_clean) <= 140 and budam > 0:
                    rating = int(c_clean)
                elif c_clean.isdigit() and 2 <= int(c_clean) <= 10:
                    age = int(c_clean)

            if hr_name:
                entries.append({
                    "rcDate": rc_date,
                    "rcNo": cur_rc,
                    "rcDist": cur_dist,
                    "chulNo": no,
                    "hrName": hr_name,
                    "age": age,
                    "jkName": "취소" if is_cancel else (jk_name or "-"),
                    "trName": tr_name,
                    "wgBudam": 0.0 if is_cancel else (budam if budam > 0 else 54.0),
                    "rank": cur_rank,
                    "rating": rating,
                    "wgHr": wg_hr,
                    "ordBigo": "출전취소/제외" if is_cancel else "",
                })
    return entries

def fetch_entries_fallback(meet: str, rc_date: str) -> list:
    """1순위 KRA 공식 홈페이지 웹 출마표 -> 2순위 공공데이터포털 OpenAPI -> 3순위 로컬 캐시"""
    os.makedirs("cache", exist_ok=True)
    ent_cache = os.path.join("cache", f"entry_{rc_date}_{meet}.pkl")

    entries = _parse_kra_web_chulmapyo(meet, rc_date)
    if not entries:
        raw_single = fetch("/B551015/API26_2/entrySheet_2", f"pageNo=1&numOfRows=200&meet={meet}&rc_date={rc_date}", retries=2, timeout=8)
        entries = [x for x in raw_single if isinstance(x, dict) and str(x.get("rcDate")) == rc_date]

    if entries:
        try:
            pd.DataFrame(entries).to_pickle(ent_cache)
        except Exception:
            pass
        return entries

    if os.path.exists(ent_cache):
        try:
            df_e = pd.read_pickle(ent_cache)
            if not df_e.empty:
                return df_e.to_dict("records")
        except Exception:
            pass

    return []
def parse_pasted_chulmapyo(raw_text: str, meet: str, rc_date: str) -> list:
    """마사회 홈페이지 출마표 전체 복사(Ctrl+A -> Ctrl+C) 텍스트 즉시 파싱"""
    plain = re.sub(r"<[^>]+>", "\t", raw_text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in plain.splitlines() if ln.strip()]
    entries = []
    cur_rc, cur_dist, cur_rank = 0, 1200, ""

    for ln in lines:
        m_rc = re.search(r"제?\s*(\d{1,2})\s*경주", ln)
        m_dist = re.search(r"(\d{3,4})\s*m", ln, re.I)
        if m_rc and m_dist:
            cur_rc = int(m_rc.group(1))
            cur_dist = int(m_dist.group(1))
            m_rk = re.search(r"([국혼]\s*\d\s*등급|오픈|OPEN)", ln, re.I)
            cur_rank = re.sub(r"\s+", "", m_rk.group(1)) if m_rk else ""
            continue

        if cur_rc <= 0:
            continue

        m_row = re.match(r"^(\d{1,2})\s+([가-힣A-Za-z0-9]+)\s+(.*)$", ln)
        if m_row and 1 <= int(m_row.group(1)) <= 16:
            no = int(m_row.group(1))
            hr_name = m_row.group(2).strip()
            if hr_name in ("마번", "마명", "합계", "출전두수"):
                continue
            rest = m_row.group(3)
            is_cancel = any(k in ln for k in ("취소", "제외", "실격"))
            tokens = rest.split()
            budam, jk_name, tr_name, wg_hr, rating, age = 54.0, "", "", "", 0, 3

            for tk in tokens:
                tk_c = re.sub(r"\(.*?\)", "", tk).strip()
                if re.match(r"^\d{2}(\.\d)?$", tk_c) and 47.0 <= float(tk_c) <= 66.0:
                    budam = float(tk_c)
                elif re.match(r"^[가-힣]{2,4}$", tk_c) and tk_c not in ("국내산", "외국산", "거세", "암말", "수말"):
                    if not jk_name:
                        jk_name = tk_c
                    elif not tr_name:
                        tr_name = tk_c
                elif not wg_hr and re.match(r"^\d{3}\([+-]?\d+\)$", tk):
                    wg_hr = tk
                elif rating == 0 and tk_c.isdigit() and 15 <= int(tk_c) <= 140:
                    rating = int(tk_c)
                elif tk_c.isdigit() and 2 <= int(tk_c) <= 10:
                    age = int(tk_c)

            entries.append({
                "rcDate": rc_date, "rcNo": cur_rc, "rcDist": cur_dist,
                "chulNo": no, "hrName": hr_name, "age": age,
                "jkName": "취소" if is_cancel else (jk_name or "-"),
                "trName": tr_name, "wgBudam": 0.0 if is_cancel else budam,
                "rank": cur_rank, "rating": rating, "wgHr": wg_hr,
                "ordBigo": "출전취소/제외" if is_cancel else "",
            })
    return entries
def parse_kra_txt_bytes(file_bytes: bytes, meet: str, rc_date: str) -> list:
    """마사회 홈페이지 공식 다운로드 출마표 텍스트 파일(.txt, CP949/UTF-8) 파싱"""
    text = ""
    for enc in ("cp949", "euc-kr", "utf-8"):
        try:
            text = file_bytes.decode(enc)
            break
        except Exception:
            continue
    if not text:
        text = file_bytes.decode("cp949", errors="ignore")

    entries = []
    cur_rc, cur_dist, cur_rank = 0, 1200, ""

    for raw_ln in text.splitlines():
        ln = re.sub(r"\s+", " ", raw_ln).strip()
        if not ln:
            continue

        # 경주 헤더 감지 (예: 제1경주 1200M 국6등급 / 1경주 ... 1200m)
        m_rc = re.search(r"제?\s*(\d{1,2})\s*경주", ln)
        m_dist = re.search(r"(\d{3,4})\s*m", ln, re.I)
        if m_rc and m_dist:
            cur_rc = int(m_rc.group(1))
            cur_dist = int(m_dist.group(1))
            m_rk = re.search(r"([국혼]\s*\d\s*등급|오픈|OPEN)", ln, re.I)
            cur_rank = re.sub(r"\s+", "", m_rk.group(1)) if m_rk else ""
            continue

        if cur_rc <= 0:
            continue

        # 마필 행 감지 (마번 1~16으로 시작하는 줄)
        m_row = re.match(r"^(\d{1,2})\s+([가-힣A-Za-z0-9]+)\s+(.*)$", ln)
        if m_row and 1 <= int(m_row.group(1)) <= 16:
            no = int(m_row.group(1))
            hr_name = m_row.group(2).strip()
            if hr_name in ("마번", "마명", "합계", "출전두수", "번호"):
                continue

            rest = m_row.group(3)
            is_cancel = any(k in ln for k in ("취소", "제외", "실격"))
            tokens = rest.split()
            budam, jk_name, tr_name, wg_hr, rating, age = 54.0, "", "", "", 0, 3

            for tk in tokens:
                tk_c = re.sub(r"\(.*?\)", "", tk).strip()
                if re.match(r"^\d{2}(\.\d)?$", tk_c) and 47.0 <= float(tk_c) <= 66.0:
                    budam = float(tk_c)
                elif re.match(r"^[가-힣]{2,4}$", tk_c) and tk_c not in ("국내산", "외국산", "거세", "암말", "수말", "혼합"):
                    if not jk_name:
                        jk_name = tk_c
                    elif not tr_name:
                        tr_name = tk_c
                elif not wg_hr and re.match(r"^\d{3}\([+-]?\d+\)$", tk):
                    wg_hr = tk
                elif rating == 0 and tk_c.isdigit() and 15 <= int(tk_c) <= 140:
                    rating = int(tk_c)
                elif tk_c.isdigit() and 2 <= int(tk_c) <= 10:
                    age = int(tk_c)

            entries.append({
                "rcDate": rc_date, "rcNo": cur_rc, "rcDist": cur_dist,
                "chulNo": no, "hrName": hr_name, "age": age,
                "jkName": "취소" if is_cancel else (jk_name or "-"),
                "trName": tr_name, "wgBudam": 0.0 if is_cancel else budam,
                "rank": cur_rank, "rating": rating, "wgHr": wg_hr,
                "ordBigo": "출전취소/제외" if is_cancel else "",
            })
    return entries
