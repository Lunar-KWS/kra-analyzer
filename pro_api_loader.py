from datetime import datetime, timedelta
from analyzer_core import fetch, parse_int_safe

def load_all_pro_data(meet: str, rc_date_str: str) -> dict:
    dt_target = datetime.strptime(rc_date_str, "%Y%m%d")
    cutoff_14d = (dt_target - timedelta(days=14)).strftime("%Y%m%d")
    cutoff_45d = (dt_target - timedelta(days=45)).strftime("%Y%m%d")

  # 1. 주행심사 상세결과 (서울/부경: API20_1, 제주: API336 전용 엔드포인트 자동 전환)
  trial_map = {}
  trial_endpoints = ["/B551015/API336/jejuTrialResult_1", "/B551015/API336/trialResult_1"] if str(meet) == "2" else ["/B551015/API20_1/trialDetailResult_1"]
  for ep in trial_endpoints:
      for p in range(1, 3):
          rows = fetch(ep, f"pageNo={p}&numOfRows=500&meet={meet}")
          if not rows: break
          for x in rows:
              d_s = str(x.get("rcDate", ""))
              if not d_s or d_s >= rc_date_str: continue
              nm = str(x.get("hrName", "")).strip()
              hno = str(x.get("hrNo", "")).strip().lstrip("0")
              if nm and (nm not in trial_map or d_s > str(trial_map[nm].get("rcDate", ""))):
                  trial_map[nm] = x
              if hno and (hno not in trial_map or d_s > str(trial_map[hno].get("rcDate", ""))):
                  trial_map[hno] = x
      if trial_map:
          break


    # 2. 경주 구간별 성적 정보 (API6_1) - API37_1 누락 구간기록 보완용
    sec6_map = {}
    for p in range(1, 4):
        rows = fetch("/B551015/API6_1/raceSectionRecord_1", f"pageNo={p}&numOfRows=500&meet={meet}")
        if not rows: break
        for x in rows:
            d_s = str(x.get("rcDate", ""))
            if not d_s or d_s >= rc_date_str: continue
            nm = str(x.get("hrName", "")).strip()
            if nm: sec6_map.setdefault(nm, []).append(x)

    # 3. 일별훈련 상세정보 (API18_1) - 최근 2주간 조교일수 집계
    train_days = {}
    for i in range(1, 15):
        d_s = (dt_target - timedelta(days=i)).strftime("%Y%m%d")
        rows = fetch("/B551015/API18_1/dailyTraining_1", f"pageNo=1&numOfRows=300&meet={meet}&tr_date={d_s}")
        for x in rows:
            nm = str(x.get("hrName", "")).strip()
            if nm:
                train_days.setdefault(nm, set()).add(d_s)
    train_cnt_map = {k: len(v) for k, v in train_days.items()}

    # 4. 마필 질병 정보 (API33) - 최근 45일 이내 진료 이력 조회
    disease_map = {}
    rows_dis = fetch("/B551015/API33/horseDisease_1", f"pageNo=1&numOfRows=500&meet={meet}")
    for x in rows_dis:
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
