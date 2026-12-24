"""A one-page progress report as a self-contained HTML file (open it in a browser and print or save as PDF)."""
import html
import math
import os
import time

from . import paths, rules

AXES = ("accuracy", "reaction", "tracking", "strafing")
COLORS = {"accuracy": "#19c6e6", "reaction": "#ff8a3d", "tracking": "#3ddc84", "strafing": "#b57bff"}


def _radar_svg(ratings, earlier, size=260):
    c, r = size / 2, size / 2 - 38

    def pt(i, v):
        a = math.radians(-90 + 90 * i)
        return c + r * v / 100.0 * math.cos(a), c + r * v / 100.0 * math.sin(a)

    def poly(vals, **attrs):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, vals.get(k, 0)) for i, k in enumerate(AXES)))
        return f'<polygon points="{pts}" ' + " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items()) + "/>"
    out = [f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg">']
    for ring in (25, 50, 75, 100):
        out.append(poly({k: ring for k in AXES}, fill="none", stroke="#c3ccd8", stroke_width="1"))
    for i, k in enumerate(AXES):
        x, y = pt(i, 100)
        out.append(f'<line x1="{c}" y1="{c}" x2="{x:.1f}" y2="{y:.1f}" stroke="#c3ccd8"/>')
        lx, ly = pt(i, 122)
        v = ratings.get(k)
        out.append(f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="12" text-anchor="middle" fill="#334">'
                   f'{k} {"-" if v is None else f"{v:.0f}"}</text>')
    if earlier and len(earlier) == 4:
        out.append(poly(earlier, fill="none", stroke="#8794a6", stroke_width="1.5", stroke_dasharray="4 3"))
    if ratings:
        out.append(poly(ratings, fill="rgba(25,198,230,0.28)", stroke="#0aa6c4", stroke_width="2.5"))
    out.append("</svg>")
    return "".join(out)


def build_html(player, sessions, data, drills, settings, sens=None):
    e = html.escape
    name = e((player or {}).get("display_name", "Player"))
    ov = data["overall"]
    rows = []
    for s in sessions[-10:][::-1]:
        f, m = s["footer"], s["meta"]
        try:
            rt = rules.session_rating(m["skill_tag"], f, m["preset_id"])
        except (KeyError, TypeError, ValueError):
            continue
        dn = drills.get(m["drill_id"], {}).get("name", m["drill_id"])
        rows.append(f"<tr><td>{e(m['date_utc'][:16].replace('T', ' '))}</td><td>{e(dn)} {e(m['preset_id'])}</td>"
                    f"<td>{int(f['score']):,}</td><td>{rt:.0f}</td></tr>")
    fc = data["forecast"]
    parts = [f"""<!doctype html><html><head><meta charset="utf-8"><title>Aim Coach report: {name}</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:24px auto;color:#1c2430}}
h1{{margin:0}} .sub{{color:#667;margin-bottom:18px}} .grid{{display:flex;gap:28px;flex-wrap:wrap}}
.card{{border:1px solid #d5dce6;border-radius:10px;padding:14px 18px;margin:10px 0;flex:1;min-width:300px}}
h2{{font-size:15px;margin:0 0 8px;color:#0a7f96;text-transform:uppercase;letter-spacing:.06em}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{padding:4px 8px;border-bottom:1px solid #e6ebf1;text-align:left}}
.big{{font-size:34px;font-weight:600;color:#0a7f96}} .muted{{color:#778}} @media print{{body{{margin:8mm}}}}</style></head><body>
<h1>Aim Coach progress report</h1><div class="sub">{name} &middot; {time.strftime('%Y-%m-%d')} &middot; {data['n_sessions']} sessions</div>
<div class="grid"><div class="card"><h2>Skill radar</h2>{_radar_svg(data['ratings'], data['earlier'])}
<div class="muted">Solid: now. Dashed: before your last 5 sessions.</div></div>
<div class="card"><h2>Overall</h2><div class="big">{'-' if ov is None else f'{ov:.0f}'}</div>
<div>{'' if ov is None else e(rules.tier_from_rating(ov))}</div>{('<div>Aim style: <b>' + e(data['style']['name']) + '</b>. ' + e(data['style']['desc']) + '</div>') if data.get('style') else ''}<div class="muted">Trend: {e(data['plateau']['state'])}. {e(data['plateau']['advice'])}</div>"""]
    if fc:
        parts.append(f"<p>Forecast: about <b>{fc['projected']:.0f}</b> in {fc['horizon']} sessions "
                     f"(range {fc['low']:.0f} to {fc['high']:.0f}). <span class='muted'>A straight-line trend, not a promise.</span></p>")
    parts.append("</div></div>")
    if data["weak"]:
        parts.append('<div class="card"><h2>Weak spots</h2><ul>' + "".join(
            f"<li><b>{e(w['title'])}</b>. {e(w['detail'])}</li>" for w in data["weak"]) + "</ul></div>")
    if data["plan"]:
        parts.append('<div class="card"><h2>Suggested plan</h2><ol>' + "".join(
            f"<li><b>{e(p['role'])}</b>: {e(p['name'])} ({e(p['preset'])}). {e(p['reason'])}</li>" for p in data["plan"]) + "</ol></div>")
    if sens and sens.get("action") != "collect":
        rec = sens.get("recommended")
        txt = (f"Suggested sensitivity {rec['sensitivity']:g} (now {sens['sensitivity']:g}, {rec['change_pct']:+.0f}%). "
               if rec else f"Keep sensitivity {sens['sensitivity']:g}. ")
        parts.append(f"<div class='card'><h2>Sensitivity AI</h2><p>{e(txt)}</p><ul>" + "".join(
            f"<li><b>{e(t)}</b>: {e(x)}</li>" for _, t, x in sens["reasons"]) + "</ul></div>")
    parts.append(f"<div class='card'><h2>Recent sessions</h2><table><tr><th>Date</th><th>Drill</th><th>Score</th><th>Rating</th></tr>"
                 f"{''.join(rows)}</table></div>")
    parts.append("<div class='muted'>Ratings and tips are estimates from your own play, meant as coaching hints.</div></body></html>")
    return "".join(parts)


def write_report(player, sessions, data, drills, settings, sens=None):
    folder = os.path.join(paths.data_dir(), "reports")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"aim_report_{time.strftime('%Y%m%d_%H%M%S')}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_html(player, sessions, data, drills, settings, sens))
    return path
