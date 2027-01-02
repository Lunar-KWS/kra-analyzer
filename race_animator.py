import json, base64, io
from functools import lru_cache
from PIL import Image, ImageDraw, ImageSequence

def _hex_to_rgb(hx):
    hx = hx.lstrip("#")
    return tuple(int(hx[i:i+2], 16) for i in (0, 2, 4))

@lru_cache(maxsize=1)
def _build_gif_sprites_cached():
    return _build_gif_sprites(CAP_STYLES)

def _build_gif_sprites(cap_styles):
    """horse-jockey.gif의 모든 프레임을 살려 배경 투명화 + 1~16번 공식 모자·안장색 변환 후 애니메이션 GIF로 저장"""
    sprites = {}
    try:
        gif = Image.open("horse-jockey.gif")
        durations = []
        raw_frames = []
        for fr in ImageSequence.Iterator(gif):
            durations.append(fr.info.get("duration", 70))
            raw_frames.append(fr.convert("RGBA"))
        if not raw_frames:
            return sprites

        bw, bh = raw_frames[0].size
        for no, st in cap_styles.items():
            c1 = _hex_to_rgb(st["bg"])
            c2 = _hex_to_rgb(st["bg2"]) if st["bg2"] else c1
            bd_c = _hex_to_rgb(st["bd"])
            fg_c = _hex_to_rgb(st["fg"])

            out_frames = []
            for fr in raw_frames:
                img = fr.copy()
                px = img.load()
                for y in range(bh):
                    for x in range(bw):
                        r, g, b, a = px[x, y]
                        if r > 235 and g > 235 and b > 235:
                            px[x, y] = (255, 255, 255, 0)
                        elif b > r + 35 and b > g + 25:
                            use_c = c2 if (st["bg2"] and (x // 4) % 2 == 1) else c1
                            px[x, y] = (use_c[0], use_c[1], use_c[2], 255)

                draw = ImageDraw.Draw(img)
                sx, sy = int(bw * 0.46), int(bh * 0.42)
                draw.rounded_rectangle([sx - 10, sy - 8, sx + 10, sy + 8], radius=3, fill=c1, outline=bd_c, width=1)
                if st["bg2"]:
                    draw.rectangle([sx - 9, sy - 7, sx - 5, sy + 7], fill=c2)
                    draw.rectangle([sx + 5, sy - 7, sx + 9, sy + 7], fill=c2)
                draw.text((sx - (5 if no >= 10 else 2), sy - 6), str(no), fill=fg_c)
                out_frames.append(img)

            buf = io.BytesIO()
            out_frames[0].save(
                buf, format="GIF", save_all=True, append_images=out_frames[1:],
                duration=durations, loop=0, disposal=2
            )
            sprites[no] = "data:image/gif;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
    except Exception:
        pass
    return sprites

CAP_STYLES = {
    1:  {"bg": "#FFFFFF", "bg2": None,      "fg": "#111111", "bd": "#444444"},
    2:  {"bg": "#FFEB00", "bg2": None,      "fg": "#111111", "bd": "#B5A600"},
    3:  {"bg": "#E61919", "bg2": None,      "fg": "#FFFFFF", "bd": "#990000"},
    4:  {"bg": "#222222", "bg2": None,      "fg": "#FFFFFF", "bd": "#000000"},
    5:  {"bg": "#0055CC", "bg2": None,      "fg": "#FFFFFF", "bd": "#003380"},
    6:  {"bg": "#1B9E2E", "bg2": None,      "fg": "#FFFFFF", "bd": "#0E661B"},
    7:  {"bg": "#8B1A1A", "bg2": None,      "fg": "#FFFFFF", "bd": "#550000"},
    8:  {"bg": "#FF77A9", "bg2": None,      "fg": "#FFFFFF", "bd": "#CC4477"},
    9:  {"bg": "#6A2C91", "bg2": None,      "fg": "#FFFFFF", "bd": "#421560"},
    10: {"bg": "#1CA3EC", "bg2": None,      "fg": "#FFFFFF", "bd": "#0C6FA6"},
    11: {"bg": "#FFFFFF", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    12: {"bg": "#FFEB00", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    13: {"bg": "#E61919", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#990000"},
    14: {"bg": "#222222", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#000000"},
    15: {"bg": "#0055CC", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#003380"},
    16: {"bg": "#1B9E2E", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#0E661B"},
}

def build_race_animation_html(horses, meet="1", target_dist=1200, rc_no=1):
    sprites = _build_gif_sprites_cached()
    dist = max(800, int(target_dist))
    steps = list(range(0, dist + 1, 50))
    if steps[-1] != dist:
        steps.append(dist)

    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    rank_map = {h["no"]: idx for idx, h in enumerate(ranked)}
    n = max(1, len(horses))

    # 1단계: 초반 200m 자리잡기 순위 산출
    s1_base = 17.5 if meet == "2" else 14.3
    g1_base = 17.6 if meet == "2" else 13.6
    early_scores = {}
    for h in horses:
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        front_bonus = -2.0 if h.get("is_front") else 0.6
        early_scores[h["no"]] = (s1 - s1_base) * 8.0 + (h["no"] * 0.22) + front_bonus

    early_sorted = sorted(horses, key=lambda x: (early_scores[x["no"]], x["no"]))
    early_rank_map = {h["no"]: idx for idx, h in enumerate(early_sorted)}

    # 초반 200m 최선두마 1두만 4코너 탈출 전까지 선두(1위) 보호
    lead_no = early_sorted[0]["no"] if early_sorted else 0

    # 2단계: 중반(200m ~ 4코너 출구) 각 말의 고유 속도 & 3코너 주행 위치 기반 중반 순위 산출
    mid_scores = {}
    for h in horses:
        no = h["no"]
        if no == lead_no:
            mid_scores[no] = -999.0  # 선두마는 4코너 전까지 1위 고정
            continue
        c3s = [x["c3_ord"] for x in h.get("hist", [])[:3] if x.get("c3_ord", 99) < 90]
        c3_avg = (sum(c3s) / len(c3s)) if c3s else (early_rank_map[no] + 1.5)
        est_t = h.get("est_time", 75.0)
        # 중반 고유 속도(est_time) + 3코너 실제 위치(c3_avg) + 초반 위치(early_rank) 결합
        mid_scores[no] = (c3_avg * 1.4) + (est_t * 0.35) + (early_rank_map[no] * 0.45)

    mid_sorted = sorted(horses, key=lambda x: (mid_scores[x["no"]], x["no"]))
    mid_rank_map = {h["no"]: idx for idx, h in enumerate(mid_sorted)}

    # 4코너 탈출 시점(결승선 전 400m) 설정
    c4_exit_m = max(250, dist - 400)

    sim_data = []
    for h in sorted(horses, key=lambda x: x["no"]):
        no = h["no"]
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        early_rk = early_rank_map[no]
        mid_rk = mid_rank_map[no]
        fin_rank = rank_map.get(no, n - 1)

        # 200m 지점 초반 자리잡기 간격
        gap_200 = early_rk * 1.5

        # 4코너 출구(c4_exit_m) 시점 중반 간격:
        # 선두마(mid_rk=0)는 0.0m 1위 유지, 나머지 말들은 자기 속도에 따라 선입권(1.6m~)까지 자유롭게 순위 변동
        if no == lead_no:
            gap_c4 = 0.0
        else:
            gap_c4 = 1.6 + (mid_rk - 1) * 1.35

        # 결승선 통과 시점 최종 격차 (직선주로 막판 뒷심 G1F + 종합순위 반영)
        final_gap = fin_rank * 2.1 + max(-1.5, (g1 - g1_base) * 2.2)

        gaps = []
        for m in steps:
            if m == 0:
                gap = 0.0
            elif m <= 200:
                # 1단계 (0~200m): 초반 선행권 자리잡기
                gap = gap_200 * (m / 200.0)
            elif m <= c4_exit_m:
                # 2단계 (200m ~ 4코너 탈출 전): 선두마는 1위 유지, 나머지는 자기 속도로 선입권까지 자유롭게 순위 교차
                mid_ratio = (m - 200.0) / max(50.0, float(c4_exit_m - 200.0))
                smooth_mid = mid_ratio * mid_ratio * (3.0 - 2.0 * mid_ratio)
                gap = gap_200 * (1.0 - smooth_mid) + gap_c4 * smooth_mid
            else:
                # 3단계 (4코너 탈출 후 직선 400m ~ 결승선): 선두마 차단 해제, 아껴둔 뒷심으로 막판 역전 스퍼트
                sp_ratio = (m - c4_exit_m) / max(50.0, float(dist - c4_exit_m))
                kick = (sp_ratio ** 1.45) if (no != lead_no and mid_rk >= 4) else (sp_ratio ** 1.05)
                gap = gap_c4 * (1.0 - kick) + final_gap * kick
            gaps.append(round(gap, 2))


        st_c = CAP_STYLES.get(no, CAP_STYLES[1])
        sim_data.append({
            "no": no,
            "lane": h.get("lane_num", 1),
            "gaps": gaps,
            "bg": st_c["bg"],
            "bg2": st_c["bg2"],
            "fg": st_c["fg"],
            "bd": st_c["bd"],
            "img": sprites.get(no, ""),
        })

    for si in range(len(steps)):
        min_g = min(item["gaps"][si] for item in sim_data)
        for item in sim_data:
            item["gaps"][si] = round(item["gaps"][si] - min_g, 2)


    payload = json.dumps({"dist": dist, "rcNo": rc_no, "steps": steps, "horses": sim_data}, ensure_ascii=False)

    return f'''<div id="animWrap" style="border:1px solid #d5d8dc;border-radius:10px;background:#fff;padding:8px;font-family:sans-serif;box-sizing:border-box;">
      <!-- 상단 바: 실시간 1~5위 모자색 마번 + 경주번호/거리 + 5대 버튼 -->
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <div id="top5Bar" style="display:flex;align-items:center;gap:4px;"></div>
          <span style="font-size:13px;font-weight:bold;color:#1b5e20;background:#e8f5e9;padding:4px 9px;border-radius:6px;border:1px solid #a5d6a7;">
            제{rc_no}경주 · {dist}m
          </span>
        </div>
        <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;">
          <button id="btnPlay" onclick="togglePlay()" style="padding:5px 11px;font-size:12px;font-weight:bold;border:none;border-radius:6px;background:#e53935;color:#fff;cursor:pointer;">▶ 재생</button>
          <button onclick="resetSim()" style="padding:5px 9px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">↺ 다시보기</button>
          <button id="btnZoom" onclick="cycleZoom()" style="padding:5px 9px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">🔍 확대 1.0x</button>
          <button id="btnSpd" onclick="cycleSpd()" style="padding:5px 9px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">⏱ 1.0x</button>
          <button id="btnFull" onclick="openFullAnim()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:none;border-radius:6px;background:#1976d2;color:#fff;cursor:pointer;">⛶ 전체화면</button>
        </div>
      </div>

      <!-- 6:2 와이드 중계 화면 (배경 Canvas + 실제 움직이는 GIF 경주마 레이어) -->
      <div id="stageBox" style="position:relative;width:100%;aspect-ratio:6/2;border-radius:8px;overflow:hidden;border:1px solid #cfd8dc;background:#dcedc8;">
        <canvas id="raceCanvas" width="960" height="320" style="width:100%;height:100%;display:block;"></canvas>
        <div id="horseLayer" style="position:absolute;inset:0;pointer-events:none;overflow:hidden;"></div>
      </div>

      <!-- 하단 경주거리 진행 바(Bar) -->
      <div style="margin-top:6px;">
        <div style="display:flex;justify-content:space-between;font-size:11px;font-weight:bold;color:#37474f;margin-bottom:3px;">
          <span>출발 (0m)</span>
          <span id="distBarText" style="color:#d32f2f;">현재 통과 거리: 0m / {dist}m</span>
          <span>결승선 ({dist}m)</span>
        </div>
        <div style="width:100%;height:12px;background:#eceff1;border-radius:6px;overflow:hidden;border:1px solid #cfd8dc;position:relative;cursor:pointer;" onclick="clickBar(event)">
          <div id="distBarFill" style="width:0%;height:100%;background:linear-gradient(90deg,#43a047,#fdd835,#e53935);transition:width 0.05s linear;"></div>
        </div>
      </div>

      <script>
        const DATA = {payload};
        const cv = document.getElementById("raceCanvas"), ctx = cv.getContext("2d");
        const horseLayer = document.getElementById("horseLayer");
        const HORSE_DOMS = {{}};

        // 각 출주마별 실제 애니메이션 GIF <img> DOM 생성
        DATA.horses.forEach(h => {{
          if (h.img) {{
            const im = document.createElement("img");
            im.src = h.img;
            im.style.cssText = "position:absolute;transform:translate(-50%,-50%);pointer-events:none;will-change:left,top,width;";
            horseLayer.appendChild(im);
            HORSE_DOMS[h.no] = im;
          }}
        }});

        let prog = 0, playing = false, spd = 1.0, camZoom = 1.0, lastTs = 0;

        function togglePlay() {{
          if (prog >= 1) prog = 0;
          playing = !playing;
          document.getElementById("btnPlay").innerText = playing ? "⏸ 정지" : "▶ 재생";
          if (playing) {{ lastTs = performance.now(); requestAnimationFrame(loop); }}
        }}
        function resetSim() {{
          prog = 0; playing = true;
          document.getElementById("btnPlay").innerText = "⏸ 정지";
          lastTs = performance.now();
          requestAnimationFrame(loop);
        }}
        function cycleZoom() {{
          camZoom = (camZoom === 1.0) ? 1.35 : ((camZoom === 1.35) ? 1.7 : 1.0);
          document.getElementById("btnZoom").innerText = "🔍 확대 " + camZoom.toFixed(1) + "x";
          drawFrame();
        }}
        function cycleSpd() {{
          spd = (spd === 1.0) ? 1.5 : ((spd === 1.5) ? 2.0 : ((spd === 2.0) ? 0.5 : 1.0));
          document.getElementById("btnSpd").innerText = "⏱ " + spd.toFixed(1) + "x";
        }}
        function clickBar(e) {{
          const rect = e.currentTarget.getBoundingClientRect();
          prog = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
          playing = false;
          document.getElementById("btnPlay").innerText = "▶ 재생";
          drawFrame();
        }}
        function loop(ts) {{
          if (!playing) return;
          const dt = (ts - lastTs) / 1000; lastTs = ts;
          prog = Math.min(1, prog + dt * 0.05 * spd);
          drawFrame();
          if (prog < 1) {{
            requestAnimationFrame(loop);
          }} else {{
            playing = false;
            document.getElementById("btnPlay").innerText = "▶ 재생";
          }}
        }}

        function updateTop5(sortedNow) {{
          const bar = document.getElementById("top5Bar");
          let html = '<span style="font-size:11px;font-weight:bold;color:#555;margin-right:2px;">현재순위</span>';
          sortedNow.slice(0, 5).forEach((item, i) => {{
            const h = item.h;
            const bgStyle = h.bg2
              ? `background:repeating-linear-gradient(90deg,${{h.bg}} 0px,${{h.bg}} 5px,${{h.bg2}} 5px,${{h.bg2}} 10px);`
              : `background:${{h.bg}};`;
            const badgeText = h.bg2 ? "background:rgba(255,255,255,0.88);padding:0 3px;border-radius:3px;" : "";
            html += `<div style="display:inline-flex;align-items:center;justify-content:center;width:28px;height:26px;border-radius:6px;border:2px solid ${{h.bd}};${{bgStyle}}color:${{h.fg}};font-weight:bold;font-size:13px;box-shadow:0 1px 2px rgba(0,0,0,0.15);" title="${{i+1}}위: ${{h.no}}번"><span style="${{badgeText}}">${{h.no}}</span></div>`;
          }});
          bar.innerHTML = html;
        }}

        function drawHorseAndJockey(x, y, h, phase, scaleVal) {{
          ctx.save();
          const bob = playing ? Math.sin(phase) * 2.5 : 0;
          ctx.translate(x, y + bob);
          ctx.scale(scaleVal, scaleVal);
          const stride = playing ? Math.sin(phase) : 0.7;
          const stride2 = playing ? Math.sin(phase + Math.PI * 0.82) : -0.5;

          ctx.fillStyle = "rgba(62, 39, 35, 0.26)";
          ctx.beginPath(); ctx.ellipse(0, 18 - bob * 0.4, 25, 3.6, 0, 0, Math.PI * 2); ctx.fill();

          ctx.lineCap = "round"; ctx.lineJoin = "round";
          ctx.strokeStyle = "#3E1F11"; ctx.lineWidth = 3.2;
          ctx.beginPath(); ctx.moveTo(-14, 2); ctx.lineTo(-20 + stride2 * 10, 10); ctx.lineTo(-27 + stride2 * 14, 16); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(13, 2); ctx.lineTo(19 + stride * 10, 10); ctx.lineTo(26 + stride * 14, 16); ctx.stroke();

          ctx.strokeStyle = "#6B381E"; ctx.lineWidth = 3.6;
          ctx.beginPath(); ctx.moveTo(-12, 2); ctx.lineTo(-16 + stride * 11, 10); ctx.lineTo(-23 + stride * 15, 17); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(15, 2); ctx.lineTo(22 + stride2 * 11, 10); ctx.lineTo(29 + stride2 * 15, 16); ctx.stroke();

          ctx.fillStyle = "#261209";
          ctx.beginPath(); ctx.moveTo(-17, -2); ctx.quadraticCurveTo(-30, -7 + bob, -34, 4); ctx.quadraticCurveTo(-24, 2, -17, 1); ctx.fill();
          ctx.fillStyle = "#733D22";
          ctx.beginPath(); ctx.ellipse(0, 0, 18, 7.2, -0.05, 0, Math.PI * 2); ctx.fill();
          ctx.beginPath(); ctx.moveTo(13, -3); ctx.lineTo(24, -14); ctx.lineTo(31, -8); ctx.lineTo(29, -4); ctx.lineTo(17, 2); ctx.closePath(); ctx.fill();
          ctx.strokeStyle = "#261209"; ctx.lineWidth = 2.6;
          ctx.beginPath(); ctx.moveTo(13, -4); ctx.lineTo(23, -14); ctx.stroke();

          const c1 = h.bg, c2 = h.bg2 || h.bg;
          ctx.save();
          ctx.beginPath(); ctx.roundRect(-12, -6.5, 22, 15, 3); ctx.clip();
          ctx.fillStyle = c1; ctx.fillRect(-12, -6.5, 22, 15);
          if (h.bg2) {{
            ctx.fillStyle = h.bg2;
            for (let sx = -12; sx < 10; sx += 7) ctx.fillRect(sx, -6.5, 3.5, 15);
            ctx.fillStyle = "rgba(255,255,255,0.88)";
            ctx.fillRect(-8, -4.5, 14, 11);
          }}
          ctx.restore();
          ctx.strokeStyle = h.bd; ctx.lineWidth = 1.4;
          ctx.beginPath(); ctx.roundRect(-12, -6.5, 22, 15, 3); ctx.stroke();

          ctx.fillStyle = h.fg; ctx.font = "bold 14px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText(String(h.no), -1, 1.2);

          ctx.strokeStyle = c2; ctx.lineWidth = 4.2;
          ctx.beginPath(); ctx.moveTo(-2, -6); ctx.lineTo(4, -3); ctx.lineTo(2, 4); ctx.stroke();
          ctx.strokeStyle = "#1A1A1A"; ctx.lineWidth = 3.2;
          ctx.beginPath(); ctx.moveTo(2, 4); ctx.lineTo(1, 9); ctx.stroke();

          ctx.fillStyle = c1; ctx.strokeStyle = h.bd; ctx.lineWidth = 1.1;
          ctx.beginPath(); ctx.ellipse(2, -11.5, 7.6, 4.4, -0.25, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
          ctx.strokeStyle = c2; ctx.lineWidth = 3.2;
          ctx.beginPath(); ctx.moveTo(4, -11); ctx.lineTo(12, -7); ctx.lineTo(18, -7); ctx.stroke();
          ctx.fillStyle = "#F5CBA7";
          ctx.beginPath(); ctx.arc(11, -14.5, 3.3, 0, Math.PI * 2); ctx.fill();

          ctx.save();
          ctx.beginPath(); ctx.arc(11, -15.8, 4.8, Math.PI, 0); ctx.closePath();
          ctx.fillStyle = c1; ctx.fill();
          if (h.bg2) {{
            ctx.clip();
            ctx.fillStyle = h.bg2;
            ctx.fillRect(7.5, -21, 2.2, 6);
            ctx.fillRect(12.2, -21, 2.2, 6);
          }}
          ctx.restore();
          ctx.strokeStyle = h.bd; ctx.lineWidth = 1.1;
          ctx.beginPath(); ctx.arc(11, -15.8, 4.8, Math.PI, 0); ctx.stroke();
          ctx.strokeStyle = c1; ctx.lineWidth = 2.1;
          ctx.beginPath(); ctx.moveTo(11, -15.8); ctx.lineTo(18, -14.8); ctx.stroke();

          ctx.restore();
        }}

        function drawFrame() {{
          const W = cv.width, H = cv.height;
          ctx.clearRect(0, 0, W, H);

          const maxIdx = DATA.steps.length - 1;
          const fIdx = prog * maxIdx;
          const i0 = Math.floor(fIdx), i1 = Math.min(maxIdx, i0 + 1), t = fIdx - i0;
          const stepDist = DATA.dist / maxIdx;

          const horseStates = DATA.horses.map((h, idx) => {{
            const g0 = h.gaps[i0], g1 = h.gaps[i1];
            const d0 = Math.max(0, i0 * stepDist - g0 * 3.4);
            const d1 = Math.max(d0, i1 * stepDist - g1 * 3.4);
            const curM = (prog === 0) ? 0 : (d0 + (d1 - d0) * t);
            return {{ h, idx, curM }};
          }});

          const leaderM = Math.max(...horseStates.map(s => s.curM));
          const minM = Math.min(...horseStates.map(s => s.curM));
          const packSpanM = Math.max(28, leaderM - minM + 14);

          const sortedNow = [...horseStates].sort((a, b) => (b.curM - a.curM) || (a.h.no - b.h.no));
          updateTop5(sortedNow);
          const dispM = Math.min(DATA.dist, Math.round(leaderM));
          document.getElementById("distBarText").innerText = (prog >= 1)
            ? `🏁 1등 결승선 골인! (${{DATA.dist}}m 완주)`
            : `현재 통과 거리: ${{dispM}}m / ${{DATA.dist}}m`;
          document.getElementById("distBarFill").style.width = `${{Math.min(100, (leaderM / DATA.dist) * 100).toFixed(1)}}%`;

          const basePxPerM = Math.min(14.5, (W * 0.76) / packSpanM);
          const pxPerM = basePxPerM * camZoom;
          const leaderScreenX = W * 0.80;

          const skyGrad = ctx.createLinearGradient(0, 0, 0, 88);
          skyGrad.addColorStop(0, "#bbdefb"); skyGrad.addColorStop(1, "#e8f5e9");
          ctx.fillStyle = skyGrad;
          ctx.fillRect(0, 0, W, 88);

          ctx.fillStyle = "#81c784";
          ctx.fillRect(0, 62, W, 32);
          const treeSpacing = 68;
          const treeShift = (leaderM * pxPerM * 0.45) % treeSpacing;
          for (let tx = -treeShift - treeSpacing; tx < W + treeSpacing; tx += treeSpacing) {{
            ctx.fillStyle = "#5d4037";
            ctx.fillRect(tx + 18, 66, 5, 22);
            ctx.fillStyle = "#2e7d32";
            ctx.beginPath(); ctx.arc(tx + 20, 56, 17, 0, Math.PI * 2); ctx.fill();
            ctx.fillStyle = "#388e3c";
            ctx.beginPath(); ctx.arc(tx + 34, 60, 14, 0, Math.PI * 2); ctx.fill();
          }}

          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 86, W, 5);
          ctx.strokeStyle = "#90a4ae"; ctx.lineWidth = 1;
          ctx.strokeRect(0, 86, W, 5);
          const postSpacing = 45;
          const postShift = (leaderM * pxPerM) % postSpacing;
          for (let px = -postShift; px < W + postSpacing; px += postSpacing) {{
            ctx.fillStyle = "#eceff1";
            ctx.fillRect(px, 84, 4, 14);
            ctx.strokeRect(px, 84, 4, 14);
          }}

          const sandGrad = ctx.createLinearGradient(0, 96, 0, H);
          sandGrad.addColorStop(0, "#d7be96");
          sandGrad.addColorStop(0.5, "#e6d2b0");
          sandGrad.addColorStop(1, "#cfb386");
          ctx.fillStyle = sandGrad;
          ctx.fillRect(0, 96, W, H - 96);

          for (let m = 0; m <= DATA.dist; m += 100) {{
            const mx = leaderScreenX - (leaderM - m) * pxPerM;
            if (mx < -60 || mx > W + 60) continue;
            const isGoal = (m === DATA.dist);
            ctx.strokeStyle = isGoal ? "#d32f2f" : "rgba(93, 64, 55, 0.42)";
            ctx.lineWidth = isGoal ? 5 : 2;
            ctx.beginPath(); ctx.moveTo(mx, 96); ctx.lineTo(mx, H); ctx.stroke();

            if (isGoal) {{
              ctx.fillStyle = "#d32f2f";
              ctx.fillRect(mx - 5, 56, 10, 42);
              ctx.beginPath(); ctx.roundRect(mx - 34, 30, 68, 26, 6); ctx.fill();
              ctx.fillStyle = "#ffffff"; ctx.font = "bold 17px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
              ctx.fillText("GOAL", mx, 43);
            }} else if (m > 0) {{
              // 100m 단위 펄롱 표지판 (어두운 녹색 팻말 + 큰 흰색 글씨로 시인성 극대화)
              ctx.fillStyle = "rgba(27, 94, 32, 0.90)";
              ctx.beginPath(); ctx.roundRect(mx - 34, 98, 68, 25, 6); ctx.fill();
              ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.5; ctx.stroke();
              ctx.fillStyle = "#ffffff"; ctx.font = "bold 16px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
              ctx.fillText(m + "m", mx, 111);
            }}
          }}


          ctx.fillStyle = "rgba(255,255,255,0.75)";
          ctx.fillRect(0, H - 6, W, 6);

          const totalH = DATA.horses.length;
          const topY = 118, botY = H - 26;
          const renderOrder = horseStates.map((st, i) => {{
            const laneRatio = (totalH <= 1) ? 0.5 : (i / (totalH - 1));
            const hy = topY + laneRatio * (botY - topY);
            const hx = leaderScreenX - (leaderM - st.curM) * pxPerM;
            const scaleVal = 0.88 + laneRatio * 0.22;
            return {{ ...st, hx, hy, scaleVal }};
          }}).sort((a, b) => a.hy - b.hy);

          renderOrder.forEach((item, zIdx) => {{
            const dom = HORSE_DOMS[item.h.no];
            if (dom) {{
              dom.style.left = ((item.hx / W) * 100).toFixed(2) + "%";
              dom.style.top = ((item.hy / H) * 100).toFixed(2) + "%";
              dom.style.width = ((11.5 * item.scaleVal)).toFixed(2) + "%";
              dom.style.zIndex = String(10 + zIdx);
            }} else {{
              drawHorseAndJockey(item.hx, item.hy, item.h, prog * 68 + item.idx * 0.9, item.scaleVal);
            }}
          }});
        }}

        function openFullAnim() {{
          const frame = window.frameElement;
          const stage = document.getElementById("stageBox");
          if (!frame) return;
          const origCss = frame.style.cssText;
          frame.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;z-index:999999;background:#fff;padding:10px 14px;box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column;justify-content:center;";
          if (stage) stage.style.maxHeight = "calc(100vh - 115px)";
          drawFrame();
          const btnF = document.getElementById("btnFull");
          btnF.innerText = "✕ 닫기";
          btnF.style.background = "#333333";
          btnF.onclick = () => {{
            frame.style.cssText = origCss;
            if (stage) stage.style.maxHeight = "";
            drawFrame();
            btnF.innerText = "⛶ 전체화면";
            btnF.style.background = "#1976d2";
            btnF.onclick = openFullAnim;
          }};
        }}

        drawFrame();
      </script>
    </div>'''
