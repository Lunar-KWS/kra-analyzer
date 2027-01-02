import os, re, pandas as pd
from datetime import datetime, timedelta

DB_DIR = "kra_db"

def decode_kra_bytes(raw: bytes) -> str:
    for enc in ("cp949", "euc-kr", "utf-8"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("cp949", errors="ignore")

def _norm_meet(txt: str, default_code: str = "1") -> tuple:
    if "제주" in txt:
        return "2", "제주"
    if "부경" in txt or "부산" in txt:
        return "3", "부경"
    if "영천" in txt:
        return "4", "영천"
    if "서울" in txt:
        return "1", "서울"
    return default_code, {"1": "서울", "2": "제주", "3": "부경", "4": "영천"}.get(default_code, "서울")

def _norm_date_2y(y2: str, m: str, d: str) -> str:
    yy = int(y2)
    yyyy = 2000 + yy if yy < 80 else 1900 + yy
    return f"{yyyy:04d}{int(m):02d}{int(d):02d}"

def _sec_from_str(s: str) -> float:
    s = str(s or "").strip()
    if ":" in s:
        p = s.split(":")
        try:
            return round(float(p[0]) * 60.0 + float(p[1]), 2)
        except Exception:
            return 0.0
    try:
        return round(float(s), 2)
    except Exception:
        return 0.0

def parse_dacom01_entries(text: str, default_meet: str = "1") -> list:
    """dacom01 (출전표) 통합 파싱 (서울 + 영남 + 제주 100% 지원)"""
    rows = []
    cur_meet, cur_meet_nm = _norm_meet("", default_meet)
    cur_date, cur_rc, cur_dist, cur_rank = "", 0, 1200, ""
    mode = "none"

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue

        # 1. 제목 줄 감지 (예: 제목 : 제주 27.01.02 제 2 일 토요일 1경주;)
        if "제목" in ln and "경주" in ln:
            cur_meet, cur_meet_nm = _norm_meet(ln, default_meet)
            m_dt = re.search(r"(?:20)?(\d{2})[\.\-/](\d{2})[\.\-/](\d{2})", ln)
            if m_dt:
                cur_date = _norm_date_2y(m_dt.group(1), m_dt.group(2), m_dt.group(3))
            m_rc = re.search(r"(?:제\s*)?(\d{1,2})\s*경주", ln)
            if m_rc:
                cur_rc = int(m_rc.group(1))
            mode = "none"
            continue

        # 2. 거리·출전두수·등급 줄 감지 (예: 900 M   출전:10두    제6등급)
        m_sub = re.search(r"(\d{3,4})\s*M\b", ln, re.I)
        if m_sub and ("출전" in ln or "등급" in ln or "오픈" in ln):
            cur_dist = int(m_sub.group(1))
            m_rk = re.search(r"([국혼제한]\s*\d\s*등급|오픈|OPEN)", ln, re.I)
            cur_rank = re.sub(r"\s+", "", m_rk.group(1)) if m_rk else ""
            continue

        # 3. 테이블 구분 (공백 제거 후 '마번'과 '조교사' 포함 시 메인 표 진입)
        compact_ln = re.sub(r"\s+", "", ln)
        if "마번" in compact_ln and "조교사" in compact_ln:
            mode = "main"
            continue
        if "마번" in compact_ln and ("수득상금" in compact_ln or "총전적" in compact_ln):
            mode = "stat"
            continue
        if ln.startswith("---"):
            continue

        if mode == "main" and cur_rc > 0:
            parts = ln.split()
            if len(parts) >= 6 and parts[0].isdigit() and 1 <= int(parts[0]) <= 16:
                no = int(parts[0])
                hr_name = parts[1].strip()
                if hr_name in ("마번", "마명", "합계"):
                    continue
                is_cancel = any(k in ln for k in ("취소", "제외", "실격"))
                age, budam, jk, tr, rating = 3, 55.0, "", "", 0
                for idx_p, tk in enumerate(parts[2:], start=2):
                    tk_c = re.sub(r"\([+-]?\d+\)", "", tk).strip()
                    if re.match(r"^\d{2}(?:\.\d)?$", tk_c) and 45.0 <= float(tk_c) <= 78.0:
                        budam = float(tk_c)
                        if idx_p + 1 < len(parts):
                            jk = re.sub(r"\([+-]?\d+\)", "", parts[idx_p + 1]).strip()
                        if idx_p + 2 < len(parts):
                            tr = parts[idx_p + 2].strip()
                        break
                    elif tk_c.isdigit() and 2 <= int(tk_c) <= 15:
                        age = int(tk_c)
                if parts[-1].isdigit() and 1 <= int(parts[-1]) <= 150:
                    rating = int(parts[-1])

                rows.append({
                    "meet": cur_meet, "meet_name": cur_meet_nm,
                    "rcDate": cur_date, "rcNo": cur_rc, "rcDist": cur_dist,
                    "chulNo": no, "hrName": hr_name, "age": age,
                    "jkName": "취소" if is_cancel else (jk or "-"), "trName": tr,
                    "wgBudam": 0.0 if is_cancel else budam, "rank": cur_rank,
                    "rating": rating, "rcCntT": 0, "wgHr": "", "hrTool": "",
                    "ordBigo": "출전취소/제외" if is_cancel else "",
                })

        elif mode == "stat" and cur_rc > 0:
            parts = ln.split()
            if len(parts) >= 10 and parts[0].isdigit():
                no = int(parts[0])
                hr_name = parts[1].strip()
                try:
                    cnt_t = int(parts[-5])
                except Exception:
                    cnt_t = 0
                for r in rows:
                    if r["rcDate"] == cur_date and r["rcNo"] == cur_rc and r["chulNo"] == no and r["hrName"] == hr_name:
                        r["rcCntT"] = cnt_t
                        break
    return rows

def parse_dacom11_results(text: str, default_meet: str = "1") -> list:
    """dacom11 (경마성적표) 통합 파싱 (서울 + 영남 + 제주 100% 지원)"""
    records = {}
    cur_meet, cur_meet_nm = _norm_meet("", default_meet)
    cur_date, cur_rc, cur_dist, cur_rank, cur_rc_name = "", 0, 1200, "", "일반"
    cur_track, cur_water = "양호", 8.0
    sec_mode = "none"

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue

        m_t = re.search(r"제목\s*:\s*(?:20)?(\d{2})년(\d{2})월(\d{2})일.*?제\s*(\d{1,2})\s*경주", ln)

        if m_t:
            cur_date = _norm_date_2y(m_t.group(1), m_t.group(2), m_t.group(3))
            cur_rc = int(m_t.group(4))
            sec_mode = "none"
            continue

        m_m = re.search(r"\((서울|제주|부경|부산|영천)\).*?(\d{3,4})\s*M\b", ln, re.I)
        if m_m:
            cur_meet, cur_meet_nm = _norm_meet(m_m.group(1), default_meet)
            cur_dist = int(m_m.group(2))
            m_rk = re.search(r"([국혼제한]\s*\d\s*등급|오픈|OPEN)", ln, re.I)
            cur_rank = re.sub(r"\s+", "", m_rk.group(1)) if m_rk else ""
            m_rn = re.search(r"경주명\s*:\s*(\S+)", ln)
            cur_rc_name = m_rn.group(1).strip() if m_rn else "일반"
            continue

        m_w = re.search(r"주로\s*:\s*([가-힣]+)(?:\s*\((\d+)%\))?", ln)
        if m_w:
            w_kw = m_w.group(1)
            pct = float(m_w.group(2)) if m_w.group(2) else {"건조": 4.0, "양호": 7.0, "다습": 12.0, "포화": 16.0, "불량": 20.0}.get(w_kw, 8.0)
            cur_track = f"{w_kw}({int(pct)}%)"
            cur_water = pct
            continue

        compact_ln = re.sub(r"\s+", "", ln)
        if "순위" in compact_ln and "조교사" in compact_ln:
            sec_mode = "t1"; continue
        if "순위" in compact_ln and "마체중" in compact_ln and "도착차" in compact_ln:
            sec_mode = "t2"; continue
        if "순위" in compact_ln and "G-3F" in compact_ln and "S-1F" in compact_ln:
            sec_mode = "t3"; continue
        if "구분" in compact_ln and "출전번호" in compact_ln and "처분" in compact_ln:
            sec_mode = "bigo"; continue
        if ln.startswith("---"):
            continue

        if sec_mode == "t1" and cur_rc > 0:
            parts = ln.split()
            if len(parts) >= 6 and (parts[0].isdigit() or parts[0] in ("중지", "제외", "취소")) and parts[1].isdigit():
                ord_v = int(parts[0]) if parts[0].isdigit() else 99
                no = int(parts[1])
                hr_name = parts[2].strip()
                budam, jk, tr = 55.0, "", ""
                for idx_p, tk in enumerate(parts[3:], start=3):
                    tk_c = re.sub(r"\([+-]?\d+\)", "", tk).strip()
                    if re.match(r"^\d{2}(?:\.\d)?$", tk_c) and 45.0 <= float(tk_c) <= 78.0:
                        budam = float(tk_c)
                        if idx_p + 1 < len(parts):
                            jk = re.sub(r"\([+-]?\d+\)", "", parts[idx_p + 1]).strip()
                        if idx_p + 2 < len(parts):
                            tr = parts[idx_p + 2].strip()
                        break

                key = (cur_meet, cur_date, cur_rc, no)
                records[key] = {
                    "meet": cur_meet_nm, "meetCode": cur_meet, "rcDate": cur_date, "rcNo": cur_rc,
                    "rcDist": cur_dist, "rank": cur_rank, "rcName": cur_rc_name,
                    "track": cur_track, "waterPercent": cur_water,
                    "ord": ord_v, "chulNo": no, "hrName": hr_name, "hrNo": hr_name,
                    "wgBudam": budam, "jkName": jk, "trName": tr,
                    "wgHr": "", "rcTime": 0.0, "sjS1fOrd": 99, "sj_3cOrd": 99, "sj_4cOrd": 99,
                    "bu_3fGTime": 0.0, "bu_1fGTime": 0.0, "ARcTimeS1f": 0.0, "plcOdds": 0.0, "ordBigo": ""
                }
        elif sec_mode == "t2" and cur_rc > 0:
            parts = ln.split()
            if len(parts) >= 5 and parts[1].isdigit():
                no = int(parts[1])
                key = (cur_meet, cur_date, cur_rc, no)
                if key in records:
                    m_wg = re.search(r"(\d{3}(?:[+-]\d+|\(\s*[+-]?\d+\))?)", ln)
                    if m_wg:
                        records[key]["wgHr"] = m_wg.group(1).replace(" ", "")
                    m_rt = re.search(r"(\d:\d{2}\.\d|\d{2}\.\d)", ln)
                    if m_rt:
                        records[key]["rcTime"] = _sec_from_str(m_rt.group(1))
                    ords = [int(x) for x in re.findall(r"\b(\d{1,2})\b", ln[ln.find(".")+2:])] if "." in ln else []
                    if len(ords) >= 4:
                        records[key]["sjS1fOrd"] = ords[0]
                        records[key]["sj_3cOrd"] = ords[-3]
                        records[key]["sj_4cOrd"] = ords[-2]
        elif sec_mode == "t3" and cur_rc > 0:
            parts = ln.split()
            if len(parts) >= 6 and (parts[0].isdigit() or parts[0] in ("중지", "제외", "취소")) and parts[1].isdigit():
                no = int(parts[1])
                key = (cur_meet, cur_date, cur_rc, no)
                if key in records:
                    try:
                        records[key]["bu_3fGTime"] = _sec_from_str(parts[2])
                        records[key]["ARcTimeS1f"] = _sec_from_str(parts[3])
                        records[key]["bu_1fGTime"] = _sec_from_str(parts[-3])
                        records[key]["plcOdds"] = float(parts[-1])
                    except Exception:
                        pass

        elif sec_mode == "bigo" and cur_rc > 0:
            m_bg = re.match(r"^(말|기수)\s+(\d{1,2})\s+\S+\s+(\S+)\s+(.*)$", ln)
            if m_bg:
                no = int(m_bg.group(2))
                key = (cur_meet, cur_date, cur_rc, no)
                if key in records:
                    records[key]["ordBigo"] = f"{m_bg.group(3)} {m_bg.group(4)}".strip()

    return list(records.values())





def parse_dacom71_gear_disease(text: str) -> dict:
    gear_map, dis_map = {}, {}
    cur_date, cur_hr = "", ""
    ignore_kw = ("예방접종", "정치", "진단서", "마체검사", "진정(장제)", "진정(보정)")
    for raw_ln in text.splitlines():
        ln = raw_ln.rstrip()
        if not ln.strip() or ln.strip().startswith("─"):
            continue
        m_d = re.search(r"경주일\s*:\s*(?:서울|제주|부경|부산|영천)?\s*(\d{4})\.(\d{2})\.(\d{2})", ln)
        if m_d:
            cur_date = f"{m_d.group(1)}{m_d.group(2)}{m_d.group(3)}"
            continue
        if "No" in ln and "보조장구" in ln and "진료사항" in ln:
            continue
        m_row = re.match(r"^\s*(\d{1,2})\s+([가-힣A-Za-z0-9]+)\s+(.*)$", ln)
        if m_row:
            cur_hr = m_row.group(2).strip()
            gear_map.setdefault(cur_hr, [])
            dis_map.setdefault(cur_hr, [])
        if cur_hr:
            for g_kw in ("망사눈가면", "눈가면", "망사가면", "귀가면", "혀보정끈", "쿠션편자", "양털코굴레"):
                if g_kw in ln and g_kw not in gear_map[cur_hr]:
                    gear_map[cur_hr].append(g_kw)
            m_trmt = re.search(r"(20\d{2}\.\d{2}\.\d{2})([가-힣A-Za-z0-9(),·\s]+)$", ln)
            if m_trmt:
                t_dt = m_trmt.group(1).replace(".", "")
                t_desc = m_trmt.group(2).strip()
                if cur_date and not any(ik in t_desc for ik in ignore_kw):
                    try:
                        diff_d = (datetime.strptime(cur_date, "%Y%m%d") - datetime.strptime(t_dt, "%Y%m%d")).days
                        if 0 <= diff_d <= 45:
                            dis_map[cur_hr].append(f"{t_desc}({t_dt[4:6]}/{t_dt[6:8]})")
                    except Exception:
                        pass
    return {"gear": {k: ",".join(v) for k, v in gear_map.items() if v}, "disease": {k: v[0] for k, v in dis_map.items() if v}}

def parse_dacom23_trial(text: str) -> dict:
    trial_map = {}
    cur_date, cur_dist, sec = "", 1000, "none"
    no_to_hr = {}
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("---"):
            continue
        m_t = re.search(r"제목\s*:\s*(?:20)?(\d{2})년(\d{2})월(\d{2})일.*?주행심사성적.*?(\d{3,4})\s*M", ln, re.I)

        if m_t:
            cur_date = _norm_date_2y(m_t.group(1), m_t.group(2), m_t.group(3))
            cur_dist = int(m_t.group(4))
            sec = "none"; no_to_hr = {}
            continue
        if "순위" in ln and "기  록" in ln and "판정" in ln:
            sec = "res"; continue
        if "순위" in ln and "G-3" in ln and "S-1F" in ln:
            sec = "time"; continue

        if sec == "res":
            parts = ln.split()
            if len(parts) >= 6 and parts[0].isdigit() and parts[1].isdigit():
                no = int(parts[1])
                hr = parts[2].strip()
                rt_str = parts[4].strip()
                judge = parts[5] if parts[5] in ("합", "불", "유", "연") else (parts[6] if len(parts) > 6 else "")
                if judge == "합":
                    no_to_hr[no] = hr
                    trial_map[hr] = {"trDate": cur_date, "rcDist": cur_dist, "rcTime": _sec_from_str(rt_str), "rcTimeS1f": 0.0, "rcTimeG3f": 0.0, "rcTimeG1f": 0.0}
        elif sec == "time":
            parts = ln.split()
            if len(parts) >= 7 and parts[0].isdigit() and parts[1].isdigit():
                no = int(parts[1])
                hr = no_to_hr.get(no)
                if hr and hr in trial_map:
                    try:
                        trial_map[hr]["rcTimeG3f"] = _sec_from_str(parts[2])
                        trial_map[hr]["rcTimeS1f"] = _sec_from_str(parts[3])
                        trial_map[hr]["rcTimeG1f"] = _sec_from_str(parts[6])
                    except Exception:
                        pass
    return trial_map

def parse_dacom55_train(text: str) -> dict:
    m_dt = re.search(r"제목\s*:\s*(\d{2})\.(\d{2})\.(\d{2})", text)
    tr_date = _norm_date_2y(m_dt.group(1), m_dt.group(2), m_dt.group(3)) if m_dt else datetime.now().strftime("%Y%m%d")
    train_sets = {}
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        m = re.match(r"^\d+\s+\d+조\([^)]+\)\s*\d+\s+([가-힣A-Za-z0-9]+)\s+", ln)
        if m:
            train_sets.setdefault(m.group(1).strip(), set()).add(tr_date)
    return train_sets

def parse_dacom13_changes(text: str) -> dict:
    """dacom13 (■ 말취소 / ■ 기수변경 / 출전마체중안내) 실제 KRA 양식 전용 파서"""
    changes = {"cancel": set(), "jk_change": {}, "budam": {}, "weight": {}}
    sec = "none"
    cur_rc = 0

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("---") or ln.startswith("─"):
            continue

        if "말취소" in ln or "취소사유" in ln:
            sec = "cancel"
            continue
        if "기수변경" in ln or ("변경전" in ln and "변경후" in ln):
            sec = "jk"
            continue
        if "마체중" in ln:
            sec = "weight"
            continue

        # 1. KRA 표준 변경표 행 감지: 2027/01/02  7R  10  파이널질주  조상범  조한별  52.5  3R 후 허리 통증
        m_std = re.match(
            r"^20\d{2}/\d{2}/\d{2}\s+(\d{1,2})R\s+(\d{1,2})\s+([가-힣A-Za-z0-9]+)\s+(.*)$",
            ln
        )
        if m_std:
            rc_v = int(m_std.group(1))
            no_v = int(m_std.group(2))
            hr_v = m_std.group(3).strip()
            rest = m_std.group(4).strip()

            if sec == "cancel" or any(k in rest for k in ("취소", "제외", "실격")):
                changes["cancel"].add((rc_v, no_v))
                changes["cancel"].add((rc_v, hr_v))
            elif sec == "jk":
                tks = rest.split()
                if len(tks) >= 2:
                    after_jk = re.sub(r"\([+-]?\d+\)", "", tks[1]).strip()
                    if after_jk and after_jk not in ("-", "없음"):
                        changes["jk_change"][(rc_v, no_v)] = after_jk
                if len(tks) >= 3 and re.match(r"^\d{2}(?:\.\d)?$", tks[2]):
                    changes["budam"][(rc_v, no_v)] = float(tks[2])
            continue

        # 2. 경주별 출전마체중안내 형식 보조 감지
        m_rc = re.search(r"(?:제\s*)?(\d{1,2})\s*(?:경주|R\b)", ln)
        if m_rc:
            cur_rc = int(m_rc.group(1))
        m_row = re.match(r"^\s*(\d{1,2})\s+([가-힣A-Za-z0-9]+)\s+(.*)$", ln)
        if cur_rc > 0 and m_row:
            no = int(m_row.group(1))
            m_wg = re.search(r"(\d{3}(?:[+-]\d+|\(\s*[+-]?\d+\)))", m_row.group(3))
            if m_wg:
                changes["weight"][(cur_rc, no)] = m_wg.group(1).replace(" ", "")

    return changes


def save_region_files_to_db(uploaded_files, region_key: str) -> dict:
    """region_key('seoul'|'yeongnam'|'jeju') 전용 파싱 후 출전표·성적·심사·조교·진료·변경을 모두 디스크에 영구 저장"""
    default_meet = {"seoul": "1", "yeongnam": "3", "jeju": "2"}[region_key]
    db_group = "jeju" if region_key == "jeju" else "thoroughbred"
    g_dir = os.path.join(DB_DIR, db_group)
    os.makedirs(g_dir, exist_ok=True)

    h_path = os.path.join(g_dir, "history_db.pkl")
    t_path = os.path.join(g_dir, "trial_db.pkl")
    tr_path = os.path.join(g_dir, "train_db.pkl")
    e_path = os.path.join(g_dir, "entry_db.pkl")
    gd_path = os.path.join(g_dir, "gear_dis_db.pkl")
    chg_path = os.path.join(g_dir, "changes_db.pkl")

    h_map = {}
    if os.path.exists(h_path):
        try:
            for r in pd.read_pickle(h_path).to_dict("records"):
                h_map[(r["meetCode"], r["rcDate"], r["rcNo"], r["chulNo"])] = r
        except Exception:
            pass

    e_map = {}
    if os.path.exists(e_path):
        try:
            for r in pd.read_pickle(e_path).to_dict("records"):
                e_map[(str(r["meet"]), str(r["rcDate"]), int(r["rcNo"]), int(r["chulNo"]))] = r
        except Exception:
            pass

    trial_db = pd.read_pickle(t_path) if os.path.exists(t_path) else {}
    train_db = pd.read_pickle(tr_path) if os.path.exists(tr_path) else {}
    gd_db = pd.read_pickle(gd_path) if os.path.exists(gd_path) else {"gear": {}, "disease": {}}
    chg_db = pd.read_pickle(chg_path) if os.path.exists(chg_path) else {"cancel": set(), "jk_change": {}, "weight": {}}

    summary = {"entries": [], "gear_dis": gd_db, "changes": chg_db, "logs": []}

    for uf in uploaded_files:
        fname = uf.name.lower()
        txt = decode_kra_bytes(uf.getvalue())
        compact_txt = re.sub(r"\s+", "", txt)

        if "dacom01" in fname or ("출전:" in compact_txt and "수득상금" in compact_txt):
            ents = parse_dacom01_entries(txt, default_meet=default_meet)
            for r in ents:
                e_map[(str(r["meet"]), str(r["rcDate"]), int(r["rcNo"]), int(r["chulNo"]))] = r
            summary["logs"].append(f"📋 출전표({uf.name}): {len(ents)}두 영구 저장")
        elif "dacom11" in fname or ("도착차" in compact_txt and "단승식" in compact_txt):

            recs = parse_dacom11_results(txt, default_meet=default_meet)
            for r in recs:
                h_map[(r["meetCode"], r["rcDate"], r["rcNo"], r["chulNo"])] = r
            summary["logs"].append(f"🏆 성적표({uf.name}): {len(recs)}건 누적 병합")
        elif "dacom71" in fname or ("보조장구" in compact_txt and "진료사항" in compact_txt):
            gd = parse_dacom71_gear_disease(txt)
            gd_db["gear"].update(gd["gear"])
            gd_db["disease"].update(gd["disease"])
            summary["logs"].append(f"🩺 진료·장구({uf.name}): 장구 {len(gd['gear'])}두, 진료 {len(gd['disease'])}두 저장")
        elif "dacom23" in fname or "주행심사성적" in compact_txt:
            tr_m = parse_dacom23_trial(txt)
            trial_db.update(tr_m)
            summary["logs"].append(f"⏱ 주행심사({uf.name}): 합격 {len(tr_m)}두 누적")
        elif "dacom55" in fname or "조교현황" in compact_txt:
            tr_s = parse_dacom55_train(txt)
            for hr, d_set in tr_s.items():
                train_db.setdefault(hr, set()).update(d_set)
            summary["logs"].append(f"🐎 일별조교({uf.name}): {len(tr_s)}두 누적")
        elif "dacom13" in fname or ("기수변경" in compact_txt or "마체중" in compact_txt):
            chg = parse_dacom13_changes(txt)
            chg_db["cancel"].update(chg["cancel"])
            chg_db["jk_change"].update(chg["jk_change"])
            chg_db["weight"].update(chg["weight"])
            summary["logs"].append(f"🔄 변경·취소·마체중({uf.name}): 영구 반영")


    cutoff = (datetime.now() - timedelta(days=400)).strftime("%Y%m%d")
    if h_map:
        pd.DataFrame([v for v in h_map.values() if str(v.get("rcDate", "")) >= cutoff]).to_pickle(h_path)
    if e_map:
        ent_list = list(e_map.values())
        pd.DataFrame(ent_list).to_pickle(e_path)
        summary["entries"] = ent_list
    pd.to_pickle(trial_db, t_path)
    pd.to_pickle(train_db, tr_path)
    pd.to_pickle(gd_db, gd_path)
    pd.to_pickle(chg_db, chg_path)

    return summary

def load_local_dbs(meet_code: str = "1") -> tuple:
    """(과거성적, 주행심사, 일별조교, 저장된출전표, 진료장구, 변경취소) 6종 모두 디스크에서 즉시 로드"""
    db_group = "jeju" if str(meet_code) == "2" else "thoroughbred"
    g_dir = os.path.join(DB_DIR, db_group)
    os.makedirs(g_dir, exist_ok=True)
    h_path = os.path.join(g_dir, "history_db.pkl")
    t_path = os.path.join(g_dir, "trial_db.pkl")
    tr_path = os.path.join(g_dir, "train_db.pkl")
    e_path = os.path.join(g_dir, "entry_db.pkl")
    gd_path = os.path.join(g_dir, "gear_dis_db.pkl")
    chg_path = os.path.join(g_dir, "changes_db.pkl")
    return (
        pd.read_pickle(h_path).to_dict("records") if os.path.exists(h_path) else [],
        pd.read_pickle(t_path) if os.path.exists(t_path) else {},
        pd.read_pickle(tr_path) if os.path.exists(tr_path) else {},
        pd.read_pickle(e_path).to_dict("records") if os.path.exists(e_path) else [],
        pd.read_pickle(gd_path) if os.path.exists(gd_path) else {"gear": {}, "disease": {}},
        pd.read_pickle(chg_path) if os.path.exists(chg_path) else {"cancel": set(), "jk_change": {}, "weight": {}},
    )
import io, zipfile

def export_db_zip_bytes() -> bytes:
    """kra_db 폴더 전체(더러브렛 + 제주)를 1개의 ZIP 바이트로 압축"""
    os.makedirs(DB_DIR, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(DB_DIR):
            for fn in files:
                full_p = os.path.join(root, fn)
                rel_p = os.path.relpath(full_p, DB_DIR)
                zf.write(full_p, arcname=rel_p)
    return buf.getvalue()

def import_db_zip_bytes(zip_bytes: bytes) -> bool:
    """업로드된 ZIP 백업 파일을 kra_db 폴더에 즉시 압축 해제 복원"""
    try:
        os.makedirs(DB_DIR, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            zf.extractall(DB_DIR)
        return True
    except Exception:
        return False

def ensure_initial_db():
    """클라우드 재시작 시 kra_db가 비어있고 레포지토리에 kra_db.zip이 있으면 자동 복원"""
    tb_h = os.path.join(DB_DIR, "thoroughbred", "history_db.pkl")
    jj_h = os.path.join(DB_DIR, "jeju", "history_db.pkl")
    if not os.path.exists(tb_h) and not os.path.exists(jj_h) and os.path.exists("kra_db.zip"):
        try:
            with open("kra_db.zip", "rb") as f:
                import_db_zip_bytes(f.read())
        except Exception:
            pass
