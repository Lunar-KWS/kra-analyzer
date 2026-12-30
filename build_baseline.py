import os, requests
import numpy as np
import pandas as pd
from time_converter import parse_rctime_to_sec, extract_water_percent, categorize_water

SERVICE_KEY = "vjBu8n9O3lT8l7DkLzFiCDZhfPdmLeCiLj%2FvGMXv8TgYbnT1Wa7BKn0DVefCBRbqg5QLR9AQ1LABXGRw0h7DSQ%3D%3D"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
MEET_NAMES = {"1": "서울", "2": "제주", "3": "부경", "4": "영천"}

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

print("🚀 전 경마장(서울·제주·부경·영천) 기준 기록 테이블(CSV) 구축을 시작합니다...")
all_records = []

for meet_code, meet_name in MEET_NAMES.items():
    print(f"   ▶ [{meet_name}] 최근 경주 데이터 수집 중 (최대 15,000건)...")
    for p in range(1, 16):
        chunk = fetch("/B551015/API214_1/RaceDetailResult_1", f"pageNo={p}&numOfRows=1000&meet={meet_code}")
        if not chunk: break
        for row in chunk:
            row["meet"] = meet_name
        all_records.extend(chunk)

df = pd.DataFrame(all_records)
if df.empty:
    print("❌ 데이터 수집 실패. 네트워크 또는 인증키를 확인하세요."); exit()

df['rcTime_sec'] = df['rcTime'].apply(parse_rctime_to_sec)
df['waterPercent'] = df.apply(extract_water_percent, axis=1)
df['water_bin'] = df['waterPercent'].apply(categorize_water)
df['rcDist'] = pd.to_numeric(df['rcDist'], errors='coerce')
df['ord'] = pd.to_numeric(df.get('ord', 1), errors='coerce').fillna(1)

valid_df = df[df['rcTime_sec'].between(45.0, 200.0) & (df['ord'] < 90)].copy()

# 1. 경마장·거리별 기준 테이블 (dist_stats.csv)
dist_stats = valid_df.groupby(['meet', 'rcDist'])['rcTime_sec'].agg(
    dist_mean='mean', dist_std='std', dist_count='count'
).reset_index()

# 2. 경마장·거리·함수율 구간별 기준 테이블 (track_water_stats.csv)
tw_stats = valid_df.groupby(['meet', 'rcDist', 'water_bin'])['rcTime_sec'].agg(
    tw_mean='mean', tw_top30=lambda x: np.percentile(x, 30), tw_count='count'
).reset_index()

cache_dir = os.path.abspath("baseline_cache")
os.makedirs(cache_dir, exist_ok=True)
dist_path = os.path.join(cache_dir, "dist_stats.csv")
tw_path = os.path.join(cache_dir, "track_water_stats.csv")

dist_stats.to_csv(dist_path, index=False, encoding="utf-8-sig")
tw_stats.to_csv(tw_path, index=False, encoding="utf-8-sig")

print(f"\n✅ 기준 기록 테이블 캐싱 완료! (총 {len(valid_df):,}건 유효 경주 반영)")
print(f"   👉 {dist_path}")
print(f"   👉 {tw_path}")
