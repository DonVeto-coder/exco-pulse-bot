"""Build a fresh OEB Exco Action Tracker HTML from live workbook data,
by regenerating the data-critical sections inside the real template.
Usage: python build_html.py <tracker.xlsm> [YYYY-MM-DD]  ->  writes fresh.html
"""
import re, datetime, sys, os
from gen_data import build, ROLE_LABEL
from spark import spark_svg, company_strip_svg

HERE = os.path.dirname(os.path.abspath(__file__))
REF = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()

PULSE = [
    ("Chief Executive Officer", "CEO delivery pulse"),
    ("Finance Manager",         "Finance Mgr delivery pulse"),
    ("Human Resources Manager", "Human Resources Mgr delivery pulse"),
    ("Innovation Manager",      "Innovation Mgr delivery pulse"),
    ("IT Manager",              "IT Mgr delivery pulse"),
    ("Marketing Manager",       "Marketing Mgr delivery pulse"),
    ("Production Manager",      "Production Mgr delivery pulse"),
    ("Sales Manager",           "Sales Mgr delivery pulse"),
    ("Strategy Manager",        "Strategy Mgr delivery pulse"),
]

def match_table(s, start):
    depth = 0
    for m in re.finditer(r'<table\b|</table>', s[start:]):
        if m.group(0).startswith('<table'): depth += 1
        else:
            depth -= 1
            if depth == 0: return start, start + m.end()
    return start, len(s)

def waffle_grid(open_n, todo, inprog, overdue):
    t = round(todo / open_n * 100) if open_n else 0
    p = round(inprog / open_n * 100) if open_n else 0
    o = 100 - t - p
    seq = ['#C3C9D4']*t + ['#00B2AD']*p + ['#1B2641']*o
    spacer = '<td style="width:2%;font-size:1px;">&nbsp;</td>'
    rowsep = '<tr><td colspan="19" style="height:4px;font-size:1px;">&nbsp;</td></tr>'
    rows = []
    for r in range(10):
        cells = [f'<td style="width:8.2%;height:26px;background:{seq[r*10+c]};border-radius:3px;font-size:1px;">&nbsp;</td>' for c in range(10)]
        rows.append('<tr>' + spacer.join(cells) + '</tr>')
    return ('<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            'style="width:100%;border-collapse:collapse;table-layout:fixed;">' + rowsep.join(rows) + '</table>')

RANK_SHADES = ['#8E1A12','#A12A20','#C5564B','#D98B83','#E6ADA7','#EFC7C2','#F2D1CD','#F6DBD8','#FAE5E2']

def owner_bars(owners):
    rows = []
    for i, o in enumerate(owners):
        shade = RANK_SHADES[min(i, len(RANK_SHADES)-1)]
        rows.append(
            f'<tr><td style="background:{shade};border-radius:7px;padding:9px 12px;">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;border-collapse:collapse;"><tr>'
            f'<td align="left" style="font-size:12px;font-weight:700;color:#FFFFFF;white-space:nowrap;vertical-align:middle;">{o["dept"]} <span style="font-weight:400;">({o["who"]})</span></td>'
            '<td align="right" style="vertical-align:middle;white-space:nowrap;">'
            '<span style="font-size:8px;letter-spacing:.5px;text-transform:uppercase;color:#E7B4AE;">overdue&nbsp;</span>'
            f'<span style="font-size:16px;font-weight:700;color:#FFFFFF;">{o["overdue"]}</span>'
            '</td></tr></table></td></tr>')
    return ('<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            'style="width:100%;border-collapse:separate;border-spacing:0 5px;">' + ''.join(rows) + '</table>')

def owner_load_svg(owners):
    """Horizontal per-owner load bars: red = overdue, teal = open-but-not-overdue.
    owners: list of {dept, who, open, overdue} already sorted. All values live."""
    W = 680
    row_h, gap, pad_t = 30, 8, 6
    n = len(owners)
    H = pad_t + n*row_h + (n-1)*gap + 4
    lab_x, bar_x, bar_w = 6, 208, 236
    val_x = bar_x + bar_w + 12
    maxv = max([o["open"] for o in owners] + [1])
    parts = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>']
    for i, o in enumerate(owners):
        y = pad_t + i*(row_h+gap); cy = y + row_h/2
        op, ov = o["open"], o["overdue"]
        total_w = op/maxv*bar_w
        red_w   = ov/maxv*bar_w
        teal_w  = max(total_w - red_w, 0)
        parts.append(
            f'<text x="{lab_x}" y="{cy+4:.1f}" font-family="Segoe UI,Arial,sans-serif" '
            f'font-size="13" font-weight="700" fill="#1B2641">{o["dept"]} '
            f'<tspan font-size="11" font-weight="400" fill="#6B7280">({o["who"]})</tspan></text>')
        parts.append(f'<rect x="{bar_x}" y="{y+6:.1f}" width="{bar_w}" height="{row_h-12}" rx="4" fill="#EEF1F5"/>')
        if teal_w > 0:
            parts.append(f'<rect x="{bar_x}" y="{y+6:.1f}" width="{teal_w:.1f}" height="{row_h-12}" rx="4" fill="#00B2AD"/>')
        if red_w > 0:
            parts.append(f'<rect x="{bar_x+teal_w:.1f}" y="{y+6:.1f}" width="{red_w:.1f}" height="{row_h-12}" rx="4" fill="#E03A3A"/>')
        parts.append(
            f'<text x="{val_x}" y="{cy+4:.1f}" font-family="Segoe UI,Arial,sans-serif" '
            f'font-size="11" fill="#525252">{op} open &#183; '
            f'<tspan fill="#E03A3A" font-weight="700">{ov} overdue</tspan></text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" xmlns="http://www.w3.org/2000/svg" '
            f'style="display:block;width:100%;height:auto;">' + "".join(parts) + '</svg>')


def perf_panel_from(d):
    """Live owner-load panel data for all nine Exco roles, from the gen_data dict.
    Only sound measures are used. 'New this week' and 'Carried over' are NOT
    computed: the Date Raised column is blank on ~40% of rows and the Times
    Carried Over column holds no usable counts, so either figure would be
    fabricated. Open / overdue / total are real."""
    open_by  = d["owner_open"]; total_by = d["owner_total"]
    over_by  = {o["role"]: o["overdue"] for o in d["owners_overdue"]}
    owners = []
    for role in ROLE_LABEL:
        dept, who = ROLE_LABEL[role]
        owners.append({"role": role, "dept": dept, "who": who,
                       "open": open_by.get(role, 0),
                       "overdue": over_by.get(role, 0),
                       "total": total_by.get(role, 0)})
    owners.sort(key=lambda o: (-o["overdue"], -o["open"]))
    return {"owners": owners,
            "open":    sum(o["open"] for o in owners),
            "overdue": sum(o["overdue"] for o in owners),
            "n": len(owners)}


def fmt_range(mon):
    sun = mon + datetime.timedelta(days=6)
    if mon.month == sun.month:
        return f"{mon.day:02d} - {sun.day:02d} {mon.strftime('%b')}"
    return f"{mon.day:02d} {mon.strftime('%b')} - {sun.day:02d} {sun.strftime('%b')}"

def build_html(xlsm_path, report_date):
    d = build(xlsm_path, report_date)
    w = d['waffle']; owners = d['owners_overdue']
    h = REF

    h = re.sub(r'Data as at:[^<]*', f"Data as at: {report_date.strftime('%d %b %Y')} &middot; 07:00", h)

    cur_mon = report_date - datetime.timedelta(days=report_date.weekday())
    prv_mon = cur_mon - datetime.timedelta(days=7)
    new_cmp = f"week {prv_mon.isocalendar()[1]} ({fmt_range(prv_mon)}) - week {cur_mon.isocalendar()[1]} ({fmt_range(cur_mon)})"
    h = re.sub(r'week \d+ \([^)]*\) - week \d+ \([^)]*\)', new_cmp, h)

    h = h.replace("1% of 318 open actions", f"1% of {w['open']} open actions")
    h = re.sub(r'To be done \(\d+\)', f"To be done ({w['todo']})", h)
    h = re.sub(r'In progress \(\d+\)', f"In progress ({w['inprog']})", h)
    h = re.sub(r'Overdue \(\d+\)', f"Overdue ({w['overdue']})", h)
    anchor = h.find(f"Overdue ({w['overdue']})")
    tstart = h.find("<table", anchor)
    s, e = match_table(h, tstart)
    h = h[:s] + waffle_grid(w['open'], w['todo'], w['inprog'], w['overdue']) + h[e:]

    oanchor = h.find("High overdue")
    btstart = h.rfind("<table", 0, h.find("border-spacing:0 5px", oanchor))
    s2, e2 = match_table(h, btstart)
    h = h[:s2] + owner_bars(owners) + h[e2:]

    pulses = d["pulses"]; open_by = d["owner_open"]; total_by = d["owner_total"]
    over_by = {o["role"]: o["overdue"] for o in owners}
    for role, alt in PULSE:
        svg = spark_svg(pulses[role])
        h = re.sub(r'<img[^>]*alt="' + re.escape(alt) + r'[^"]*"[^>]*>', lambda m: svg, h, count=1)

    rkeys = list(pulses.keys())
    comp = [{
        "label":     pulses[rkeys[0]][idx]["label"],
        "current":   pulses[rkeys[0]][idx]["current"],
        "delivered": sum(pulses[r][idx]["delivered"] for r in rkeys),
        "planned":   sum(pulses[r][idx]["planned"] for r in rkeys),
    } for idx in range(len(pulses[rkeys[0]]))]
    strip = company_strip_svg(comp)
    h = re.sub(r'<img[^>]*alt="Delivery pulse[^"]*"[^>]*>', lambda m: strip, h, count=1)

    roles = [role for role, _ in PULSE]
    ip = iter(open_by.get(r, 0) for r in roles)
    def _inplay(m):
        try: v = next(ip)
        except StopIteration: return m.group(0)
        return m.group(1) + str(v) + m.group(2)
    h = re.sub(r'(font-size:30px;font-weight:700;color:#1B2641;line-height:1;">)\d+'
               r'(</div><div style="font-size:8px;[^>]*>In play)', _inplay, h)
    to = iter((total_by.get(r, 0), over_by.get(r, 0)) for r in roles)
    def _to(m):
        try: t, o = next(to)
        except StopIteration: return m.group(0)
        return f'{t} total &middot; <strong{m.group(1)}>{o} overdue</strong>'
    h = re.sub(r'\d+ total &middot; <strong([^>]*)>\d+ overdue</strong>', _to, h)

    # ---- BOTTOM PANEL: wire the "Past performance" block to live data ----
    # Previously this panel was a frozen matplotlib PNG plus a hard-coded text
    # line ("Committed 10 -> 143 ... Overdue 207"), unconnected to the workbook.
    # It is now driven by real per-owner open/overdue figures. "New this week"
    # and "Carried over" are dropped because their source columns are unusable.
    pp = perf_panel_from(d)
    asat = report_date.strftime('%d %b %Y')

    # 1) Panel title: there is no weekly history, so stop calling it week-on-week.
    h = h.replace("Past performance &middot; week on week",
                  "Owner load &middot; open &amp; overdue")

    # 2) Subtitle + colour legend -> two honest classes (open on track / overdue).
    sstart = h.find("Owner load (snapshot)")
    if sstart != -1:
        div_start = h.rfind("<div", 0, sstart)
        leg_end = h.find("</table>", sstart) + len("</table>")
        new_block = (
            '<div style="font-size:9px;font-weight:700;letter-spacing:1px;color:#525252;'
            'text-transform:uppercase;padding-bottom:8px;">Owner load &middot; open vs overdue '
            f'&middot; as at {asat}</div>'
            '<table role="presentation" cellspacing="0" cellpadding="0" border="0" '
            'style="border-collapse:collapse;"><tr>'
            '<td width="11" height="11" bgcolor="#00B2AD" style="background:#00B2AD;width:11px;'
            'height:11px;border-radius:2px;font-size:1px;line-height:11px;">&nbsp;</td>'
            '<td style="padding:0 14px 0 6px;font-size:9px;color:#525252;text-transform:uppercase;'
            'letter-spacing:.2px;vertical-align:middle;">Open (on track)</td>'
            '<td width="11" height="11" bgcolor="#E03A3A" style="background:#E03A3A;width:11px;'
            'height:11px;border-radius:2px;font-size:1px;line-height:11px;">&nbsp;</td>'
            '<td style="padding:0 0px 0 6px;font-size:9px;color:#525252;text-transform:uppercase;'
            'letter-spacing:.2px;vertical-align:middle;">Overdue</td>'
            '</tr></table>')
        h = h[:div_start] + new_block + h[leg_end:]

    # 3) Header text line -> real totals.
    h = re.sub(
        r'Committed <strong.*?\(all time\)</span>',
        (f'Open <strong style="color:#1B2641;">{pp["open"]}</strong>&nbsp;&middot;&nbsp; '
         f'Overdue <strong style="color:#E03A3A;">{pp["overdue"]}</strong>&nbsp;'
         f'<span style="color:#888780;font-size:11px;">across {pp["n"]} owners</span>'),
        h, count=1, flags=re.S)

    # 4) Replace the frozen chart PNG with the computed SVG (first <img> after the legend).
    after = h.find("Overdue</td></tr></table>")
    imstart = h.find("<img", after) if after != -1 else -1
    if imstart != -1:
        imend = h.find(">", imstart) + 1
        h = h[:imstart] + owner_load_svg(pp["owners"]) + h[imend:]

    return h, d

if __name__ == "__main__":
    xlsm = sys.argv[1] if len(sys.argv) > 1 else "tracker.xlsm"
    rd = datetime.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else datetime.date.today()
    html, data = build_html(xlsm, rd)
    open("fresh.html", "w", encoding="utf-8").write(html)
    print(f"report_date={rd.isoformat()} waffle={data['waffle']} -> wrote fresh.html ({len(html)} bytes)")
