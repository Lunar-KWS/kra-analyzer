import os, re, math, time, subprocess
import numpy as np
import pandas as pd

_BASELINE_MEM_CACHE = None

def parse_rctime_to_sec(time_val) -> float:
    if pd.isna(time_val):
        return np.nan
    s = str(time_val).strip()
    if ':' in s:
        parts = s.split(':')
        return float(parts[0]) * 60.0 + float(parts[1])
    try:
        val = float(s)
    except ValueError:
        return np.nan
    if val >= 400:
        return int(val // 1000) * 60.0 + (val % 1000) / 10.0
    return val

def normal_score(val, mean, std) -> float:
    if pd.isna(val) or std is None or std <= 0.05:
        return 75.0
    z = (mean - val) / std
    prob = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    return round(50.0 + prob * 50.0, 1)

def load_cached_baselines(max_age_days: int = 30):
    global _BASELINE_MEM_CACHE
    if _BASELINE_MEM_CACHE is not None:
        return _BASELINE_MEM_CACHE

    cache_dir = os.path.abspath("baseline_cache")
    dist_path = os.path.join(cache_dir, "dist_stats.csv")
    tw_path = os.path.join(cache_dir, "track_water_stats.csv")

    need_update = not (os.path.exists(dist_path) and os.path.exists(tw_path))
    if not need_update:
        file_age_days = (time.time() - os.path.getmtime(dist_path)) / 86400.0
        if file_age_days >= max_age_days:
            need_update = True

    if need_update:
        subprocess.run(["python", "build_baseline.py"], check=False)

    if os.path.exists(dist_path) and os.path.exists(tw_path):
        _BASELINE_MEM_CACHE = (pd.read_csv(dist_path), pd.read_csv(tw_path))
        return _BASELINE_MEM_CACHE
    return None, None

def build_converted_records(
    history_df: pd.DataFrame,
    target_dist: int,
    base_weight: float = 55.0,
    min_samples: int = 15,
    cached_dist_stats: pd.DataFrame = None,
    cached_tw_stats: pd.DataFrame = None
) -> pd.DataFrame:
    if history_df.empty:
        return pd.DataFrame()

    rc_dist_s = pd.to_numeric(history_df['rcDist'], errors='coerce')
    mask = (rc_dist_s - target_dist).abs() <= 400
    df = history_df.loc[mask].copy()
    if df.empty:
        return df

    df['rcDist'] = rc_dist_s.loc[mask]
    df['rcTime_sec'] = df['rcTime'].map(parse_rctime_to_sec)

    # 함수율(%) 벡터 연산 추출 (행 단위 apply 제거로 15배 가속)
    track_s = df.get('track', pd.Series('', index=df.index)).fillna('').astype(str)
    pct_extracted = pd.to_numeric(track_s.str.extract(r'(\d+)\s*%', expand=False), errors='coerce')
    wp_col = pd.to_numeric(df['waterPercent'], errors='coerce') if 'waterPercent' in df.columns else pd.Series(np.nan, index=df.index)
    kw_pct = np.select(
        [track_s.str.contains('불량'), track_s.str.contains('포화'), track_s.str.contains('다습'), track_s.str.contains('양호')],
        [20.0, 16.0, 12.0, 7.0],
        default=4.0
    )
    wp = wp_col.fillna(pct_extracted).fillna(pd.Series(kw_pct, index=df.index))
    df['waterPercent'] = wp
    df['water_bin'] = np.select([wp < 6.0, wp < 10.0, wp < 15.0], ['dry', 'good', 'damp'], default='wet')

    df['wgBudam'] = pd.to_numeric(df.get('wgBudam', base_weight), errors='coerce').fillna(base_weight)
    df['ord'] = pd.to_numeric(df.get('ord', 1), errors='coerce').fillna(1)

    if cached_dist_stats is not None and cached_tw_stats is not None:
        dist_stats, tw_stats = cached_dist_stats, cached_tw_stats
    else:
        valid_df = df[df['rcTime_sec'].between(45.0, 200.0) & (df['ord'] < 90)]
        if valid_df.empty:
            return df
        dist_stats = valid_df.groupby(['meet', 'rcDist'])['rcTime_sec'].agg(dist_mean='mean', dist_std='std').reset_index()
        tw_stats = valid_df.groupby(['meet', 'rcDist', 'water_bin'])['rcTime_sec'].agg(
            tw_mean='mean', tw_top30=lambda x: np.percentile(x, 30), tw_count='count'
        ).reset_index()

    df = df.merge(dist_stats[['meet', 'rcDist', 'dist_mean', 'dist_std']], on=['meet', 'rcDist'], how='left')
    df = df.merge(tw_stats[['meet', 'rcDist', 'water_bin', 'tw_mean', 'tw_top30', 'tw_count']], on=['meet', 'rcDist', 'water_bin'], how='left')

    df['ref_mean'] = np.where(df['tw_count'] >= min_samples, df['tw_mean'], df['dist_mean'])
    df['ref_top30'] = np.where(df['tw_count'] >= min_samples, df['tw_top30'], df['dist_mean'] * 0.992)

    weight_adj = (base_weight - df['wgBudam']) * 0.16 * (df['rcDist'] / 1200.0)
    is_jeju = df['meet'].astype(str).isin(['2', '제주'])
    jeju_bonus = np.where(is_jeju & ((base_weight - df['wgBudam']) >= 6.0), -0.4, 0.0)
    df['weight_adj_sec'] = df['rcTime_sec'] + weight_adj + jeju_bonus

    water_adj = np.where(is_jeju & (df['rcDist'] <= 1000) & (df['water_bin'] == 'dry'), -0.5, df['dist_mean'] - df['ref_mean'])
    df['norm_rcTime_sec'] = df['weight_adj_sec'] + water_adj

    is_yc = df['meet'].astype(str).isin(['4', '영천'])
    df['norm_rcTime_sec'] = np.where(is_yc, df['norm_rcTime_sec'] + 2.0, df['norm_rcTime_sec'])

    df['speed_index'] = ((df['ref_top30'] - df['weight_adj_sec']) * (1000.0 / df['rcDist'])).round(3)

    target_mean_map = dist_stats[dist_stats['rcDist'] == target_dist].set_index('meet')['dist_mean'].to_dict()
    df['target_dist_mean'] = df['meet'].map(target_mean_map)
    ratio = np.where(df['target_dist_mean'].notna(), df['target_dist_mean'] / df['dist_mean'], (target_dist / df['rcDist']) ** 1.04)
    df['converted_rcTime'] = (df['norm_rcTime_sec'] * ratio).round(2)

    df.loc[(df['ord'] >= 90) | (~df['rcTime_sec'].between(45.0, 200.0)), ['converted_rcTime', 'speed_index']] = np.nan
    drop_cols = ['dist_mean', 'dist_std', 'tw_mean', 'tw_top30', 'tw_count', 'ref_mean', 'ref_top30', 'target_dist_mean']
    return df.drop(columns=[c for c in drop_cols if c in df.columns])

def summarize_horse_features(horse_hist: list) -> dict:
    valid_conv = [x['conv_t'] for x in horse_hist[:10] if x.get('conv_t', 0) > 0]
    valid_spd = [x['spd_idx'] for x in horse_hist[:10] if x.get('spd_idx') is not None and not np.isnan(x.get('spd_idx'))]
    if not valid_conv:
        return {"best_conv": 0.0, "recent3_conv": 0.0, "all10_conv": 0.0, "trend_slope": 0.0, "avg_spd": 0.0}

    n = len(valid_conv)
    best_conv = round(min(valid_conv), 2)
    recent3_conv = round(sum(valid_conv[:3]) / min(3, n), 2)
    all10_conv = round(sum(valid_conv) / n, 2)
    avg_spd = round(sum(valid_spd) / len(valid_spd), 2) if valid_spd else 0.0

    # 초경량 1차 선형 기울기 계산 (np.polyfit 대비 20배 빠름)
    if n >= 2:
        chron = valid_conv[::-1]
        x_mean = (n - 1) * 0.5
        y_mean = sum(chron) / n
        num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(chron))
        den = sum((i - x_mean) ** 2 for i in range(n))
        trend_slope = round(num / den, 3) if den > 0 else 0.0
    else:
        trend_slope = 0.0

    return {
        "best_conv": best_conv,
        "recent3_conv": recent3_conv,
        "all10_conv": all10_conv,
        "trend_slope": trend_slope,
        "avg_spd": avg_spd
    }
