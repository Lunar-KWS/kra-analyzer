from datetime import datetime, timedelta
from analyzer_core import fetch, fetch_many

def load_all_pro_data(meet: str, rc_date_str: str) -> dict:
    dt_target = datetime.strptime(rc_date_str, "%Y%m%d")
    cutoff_45d = (dt_target - timedelta(days=45)).strftime("%Y%m%d")

    # 1. 주행심사 (4개월 치 병렬 동시 조회 + 불합격 제외)
    trial_map = {}
    trial_meet = "3" if str(meet) == "4" else str(meet)
    months_4 = sorted(list(set((dt_target - timedelta(days=d)).strftime("%Y%m") for d in range(0, 125, 25))), reverse=True)
    trial_endpoints = ["/B551015/API336/jejuTrialResult_1", "/B551015/API336/trialResult_1"] if trial_meet == "2" else ["/B551015/API20_1/ridingTestResult_1"]

    for ep in trial_endpoints:
        tasks = [(ep, f"pageNo=1&numOfRows=500&meet={trial_meet}&tr_month={ym}") for ym in months_4]
        rows = fetch_many(tasks, max_workers=4)
        for x in rows:
            if not isinstance(x, dict):
                continue
            d_s = str(x.get("trainDate", "") or x.get("trDate", "") or x.get("rcDate", ""))
            if not d_s or d_s >= rc_date_str or str(x.get("passFlag", "")).strip() == "불합격":
                continue
            nm = str(x.get("hrName", "")).strip()
            hno = str(x.get("hrNo", "")).strip().lstrip("0")
            prev_nm_d = str(trial_map.get(nm, {}).get("trainDate", "") or trial_map.get(nm, {}).get("trDate", "") or trial_map.get(nm, {}).get("rcDate", ""))
            prev_hno_d = str(trial_map.get(hno, {}).get("trainDate", "") or trial_map.get(hno, {}).get("trDate", "") or trial_map.get(hno, {}).get("rcDate", ""))
            if nm and (nm not in trial_map or d_s > prev_nm_d):
                trial_map[nm] = x
            if hno and (hno not in trial_map or d_s > prev_hno_d):
                trial_map[hno] = x
        if trial_map:
            break

    # 2. 구간기록(API6_1) 3페이지 병렬 동시 수집
    sec6_tasks = [("/B551015/API6_1/raceSectionRecord_1", f"pageNo={p}&numOfRows=500&meet={meet}") for p in range(1, 4)]
    sec6_rows = fetch_many(sec6_tasks, max_workers=3)
    sec6_map = {}
    for x in sec6_rows:
        if not isinstance(x, dict):
            continue
        d_s = str(x.get("rcDate", ""))
        if not d_s or d_s >= rc_date_str:
            continue
        nm = str(x.get("hrName", "")).strip()
        if nm:
            sec6_map.setdefault(nm, []).append(x)

    # 3. 일별훈련(API18_1) 최근 14일 병렬 동시 수집 (14회 직렬 -> 1회 병렬 처리)
    train_tasks = [
        ("/B551015/API18_1/dailyTraining_1", f"pageNo=1&numOfRows=300&meet={meet}&tr_date={(dt_target - timedelta(days=i)).strftime('%Y%m%d')}")
        for i in range(1, 15)
    ]
    train_rows = fetch_many(train_tasks, max_workers=8)
    train_days = {}
    for x in train_rows:
        if not isinstance(x, dict):
            continue
        nm = str(x.get("hrName", "")).strip()
        d_s = str(x.get("trDate", "") or x.get("trainDate", "") or "").strip()
        if nm:
            train_days.setdefault(nm, set()).add(d_s if d_s else str(id(x)))
    train_cnt_map = {k: len(v) for k, v in train_days.items()}

    # 4. 마필 질병 정보(API33) 최근 45일 진료 이력 조회
    disease_map = {}
    rows_dis = fetch("/B551015/API33/horseDisease_1", f"pageNo=1&numOfRows=500&meet={meet}")
    for x in rows_dis:
        if not isinstance(x, dict):
            continue
        d_s = str(x.get("trmtDate", "") or x.get("rcDate", "") or "")
        if cutoff_45d <= d_s < rc_date_str:
            nm = str(x.get("hrName", "")).strip()
            d_name = str(x.get("illName", "") or x.get("dsName", "") or "진료이력").strip()
            if nm:
                disease_map[nm] = f"{d_name}({d_s[4:6]}/{d_s[6:8]})"

    return {
        "trial": trial_map,
        "sec6": sec6_map,
        "train_cnt": train_cnt_map,
        "disease": disease_map,
    }
