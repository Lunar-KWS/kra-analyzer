import os, re, math
import numpy as np
import pandas as pd
import subprocess, time
from track_speed_table import adjust_by_speed_table

def parse_rctime_to_sec(time_val) -> float:
    if pd.isna(time_val): return np.nan
    s = str(time_val).strip()
    if ':' in s:
        parts = s.split(':')
        return float(parts[0]) * 60.0 + float(parts[1])
    try: val = float(s)
    except ValueError: return np.nan
    if val >= 400:
        return int(val // 1000) * 60.0 + (val % 1000) / 10.0
    return val

def extract_water_percent(row) -> float:
    if 'waterPercent' in row and pd.notna(row['waterPercent']):
        try: return float(row['waterPercent'])
        except ValueError: pass
    s = str(row.get('track', '') or '').strip()
    m = re.search(r'(\d+)\s*%', s)
    if m: return float(m.group(1))
    if '불량' in s: return 20.0
    if '포화' in s: return 16.0
    if '다습' in s: return 12.0
    if '양호' in s: return 7.0
    return 4.0

def categorize_water(water_pct: float) -> str:
    if pd.isna(water_pct): return 'unknown'
    if water_pct < 6.0: return 'dry'
    elif water_pct < 10.0: return 'good'
    elif water_pct < 15.0: return 'damp'
    else: return 'wet'

def normal_score(val, mean, std) -> float:
    if pd.isna(val) or std is None or std <= 0.05: return 75.0
    z = (mean - val) / std
    prob = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    return round(50.0 + prob * 50.0, 1)

def load_cached_baselines(max_age_days: int = 30):
    cache_dir = os.path.abspath("baseline_cache")
    dist_path = os.path.join(cache_dir, "dist_stats.csv")
    tw_path = os.path.join(cache_dir, "track_water_stats.csv")

    need_update = False
    if not (os.path.exists(dist_path) and os.path.exists(tw_path)):
        need_update = True
    else:
        file_age_days = (time.time() - os.path.getmtime(dist_path)) / 86400.0
        if file_age_days >= max_age_days:
            need_update = True

    if need_update:
        print(f"\n🔄 기준표가 없거나 {max_age_days}일이 경과하여 최신 경주 DB로 자동 업데이트합니다...")
        subprocess.run(["python", "build_baseline.py"], check=False)

    if os.path.exists(dist_path) and os.path.exists(tw_path):
        return pd.read_csv(dist_path), pd.read_csv(tw_path)
    return None, None

def build_converted_records(
    history_df: pd.DataFrame,
    target_dist: int,
    base_weight: float = 55.0,
    min_samples: int = 15,
    cached_dist_stats: pd.DataFrame = None,
    cached_tw_stats: pd.DataFrame = None
) -> pd.DataFrame:
    if history_df.empty: return pd.DataFrame()
    df = history_df.copy()

    df['rcTime_sec'] = df['rcTime'].apply(parse_rctime_to_sec)
    def _tbl_adj_row(r):
        rt_v = r['rcTime_sec']
        if pd.isna(rt_v) or rt_v <= 30.0:
            return rt_v
        adj_rt, _, _, _ = adjust_by_speed_table(r.get('meet', ''), r.get('rank', ''), int(r['rcDist']), float(rt_v))
        return adj_rt

    df['rcTime_sec'] = df.apply(_tbl_adj_row, axis=1)

    df['waterPercent'] = df.apply(extract_water_percent, axis=1)
    df['water_bin'] = df['waterPercent'].apply(categorize_water)
    df['rcDist'] = pd.to_numeric(df['rcDist'], errors='coerce')
    df['wgBudam'] = pd.to_numeric(df.get('wgBudam', base_weight), errors='coerce').fillna(base_weight)
    df['ord'] = pd.to_numeric(df.get('ord', 1), errors='coerce').fillna(1)

    # 3. 거리 환산 유효 범위 제한: 목표 거리와 ±400m 이내 경주만 유효 환산 대상으로 필터링
    df = df[abs(df['rcDist'] - target_dist) <= 400].copy()
    if df.empty: return df

    # 1. 캐싱된 기준 테이블 사용 (없을 경우 입력 데이터에서 즉시 산출)
    if cached_dist_stats is not None and cached_tw_stats is not None:
        dist_stats = cached_dist_stats
        tw_stats = cached_tw_stats
    else:
        valid_df = df[df['rcTime_sec'].between(45.0, 200.0) & (df['ord'] < 90)]
        if valid_df.empty: return df
        dist_stats = valid_df.groupby(['meet', 'rcDist'])['rcTime_sec'].agg(dist_mean='mean', dist_std='std').reset_index()
        tw_stats = valid_df.groupby(['meet', 'rcDist', 'water_bin'])['rcTime_sec'].agg(
            tw_mean='mean', tw_top30=lambda x: np.percentile(x, 30), tw_count='count'
        ).reset_index()

    df = df.merge(dist_stats[['meet', 'rcDist', 'dist_mean', 'dist_std']], on=['meet', 'rcDist'], how='left')
    df = df.merge(tw_stats[['meet', 'rcDist', 'water_bin', 'tw_mean', 'tw_top30', 'tw_count']], on=['meet', 'rcDist', 'water_bin'], how='left')

    df['ref_mean'] = np.where(df['tw_count'] >= min_samples, df['tw_mean'], df['dist_mean'])
    df['ref_top30'] = np.where(df['tw_count'] >= min_samples, df['tw_top30'], df['dist_mean'] * 0.992)

    # 2. 부담중량 보정 + 영천·제주 특수 오프셋 보정
    weight_adj = (base_weight - df['wgBudam']) * 0.16 * (df['rcDist'] / 1200.0)
    is_jeju = df['meet'].astype(str).isin(['2', '제주'])
    # 제주 경마장 핸디캡 6kg 이상 감량 시 추가 보너스 오프셋(-0.4초) 반영
    jeju_bonus = np.where(is_jeju & ((base_weight - df['wgBudam']) >= 6.0), -0.4, 0.0)
    df['weight_adj_sec'] = df['rcTime_sec'] + weight_adj + jeju_bonus

    # 함수율 보정 (제주 1000m 이하 건조 우대 반영)
    water_adj = np.where(
        is_jeju & (df['rcDist'] <= 1000) & (df['water_bin'] == 'dry'),
        -0.5,
        df['dist_mean'] - df['ref_mean']
    )
    df['norm_rcTime_sec'] = df['weight_adj_sec'] + water_adj

    # 영천 경마장 계측 타이머 및 내리막 보정 (+2.0초)
    is_yc = df['meet'].astype(str).isin(['4', '영천'])
    df['norm_rcTime_sec'] = np.where(is_yc, df['norm_rcTime_sec'] + 2.0, df['norm_rcTime_sec'])

    # 표준 스피드 지수
    df['speed_index'] = ((df['ref_top30'] - df['weight_adj_sec']) * (1000.0 / df['rcDist'])).round(3)

    # 목표 거리(target_dist) 직접 비율 환산
    target_mean_map = dist_stats[dist_stats['rcDist'] == target_dist].set_index('meet')['dist_mean'].to_dict()
    df['target_dist_mean'] = df['meet'].map(target_mean_map)

    ratio = np.where(
        df['target_dist_mean'].notna(),
        df['target_dist_mean'] / df['dist_mean'],
        (target_dist / df['rcDist']) ** 1.04
    )
    df['converted_rcTime'] = (df['norm_rcTime_sec'] * ratio).round(2)

    # 미완주(ord >= 90) 기록 무효 처리
    df.loc[(df['ord'] >= 90) | (~df['rcTime_sec'].between(45.0, 200.0)), ['converted_rcTime', 'speed_index']] = np.nan

    drop_cols = ['dist_mean', 'dist_std', 'tw_mean', 'tw_top30', 'tw_count', 'ref_mean', 'ref_top30', 'target_dist_mean']
    return df.drop(columns=[c for c in drop_cols if c in df.columns])

def summarize_horse_features(horse_hist: list) -> dict:
    """출전마별 최근 10전 환산 기록 요약 피처(최고기록, 최근 3전 평균, 기록 단축 기울기) 산출"""
    valid_conv = [x['conv_t'] for x in horse_hist[:10] if x.get('conv_t', 0) > 0]
    valid_spd = [x['spd_idx'] for x in horse_hist[:10] if x.get('spd_idx') is not None and not np.isnan(x.get('spd_idx'))]
    if not valid_conv:
        return {"best_conv": 0.0, "recent3_conv": 0.0, "all10_conv": 0.0, "trend_slope": 0.0, "avg_spd": 0.0}

    best_conv = round(min(valid_conv), 2)
    recent3_conv = round(sum(valid_conv[:3]) / len(valid_conv[:3]), 2)
    all10_conv = round(sum(valid_conv) / len(valid_conv), 2)
    avg_spd = round(sum(valid_spd) / len(valid_spd), 2) if valid_spd else 0.0

    # 기록 단축 기울기: 과거 -> 최신 순으로 나열했을 때 회당 단축 초수 (음수일수록 기록이 빨라지는 추세)
    chronological = list(reversed(valid_conv))
    if len(chronological) >= 2:
        x_idx = np.arange(len(chronological))
        slope = float(np.polyfit(x_idx, chronological, 1)[0])
        trend_slope = round(slope, 3)
    else:
        trend_slope = 0.0

    return {
        "best_conv": best_conv,
        "recent3_conv": recent3_conv,
        "all10_conv": all10_conv,
        "trend_slope": trend_slope,
        "avg_spd": avg_spd
    }
