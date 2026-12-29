"""Safe HTML/SVG primitives shared by report templates."""
import datetime as dt
from html import escape


def text(value):
    return escape(str(value if value is not None else ""), quote=True)


def fmt(value):
    if value is None:
        return "—"
    return f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else f"{value:,}"


def paragraph(value, cls="copy"):
    return f'<p class="{cls}">{text(value).replace(chr(10), "<br>")}</p>'


def svg(body, width, height, title):
    return f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{text(title)}" xmlns="http://www.w3.org/2000/svg">{body}</svg>'


def bars(values, labels, title, height=205):
    width, pad, floor = 760, 34, height - 36
    step = (width - pad * 2) / len(values)
    peak = max(values, default=0) or 1
    body = f'<line x1="{pad}" y1="{floor}" x2="{width-pad}" y2="{floor}" stroke="#364046"/>'
    for i, (value, label) in enumerate(zip(values, labels)):
        x = pad + i * step + step * .19
        h = value / peak * (floor - 30)
        body += f'<rect x="{x}" y="{floor-h}" width="{step*.62}" height="{h}" rx="4" fill="#c8fa74"/>'
        body += f'<text x="{pad+(i+.5)*step}" y="{floor-h-9}" text-anchor="middle" fill="#e5ede7" font-size="14">{value}</text>'
        body += f'<text x="{pad+(i+.5)*step}" y="{floor+24}" text-anchor="middle" fill="#aab8b5" font-size="14">{text(label)}</text>'
    return svg(body, width, height, title)


def calendar(view):
    start = dt.date(view["year"], 1, 1)
    end = dt.date(view["year"], 12, 31)
    monday = start - dt.timedelta(days=start.weekday())
    body = ""
    for i, label in enumerate("一二三四五六日"):
        body += f'<text x="4" y="{47+i*16}" font-size="11" fill="#aab8b5">{label}</text>'
    day, last_month = start, None
    while day <= end:
        col = (day - monday).days // 7
        x, y = 28 + col * 13.25, 36 + day.weekday() * 16
        count = view["days"].get(day.isoformat(), 0)
        color = "#c8fa74" if count else "#25312d"
        body += f'<rect x="{x}" y="{y}" width="10.5" height="12" rx="2" fill="{color}"><title>{day.isoformat()}：{count} 次训练</title></rect>'
        if day.month != last_month:
            body += f'<text x="{x}" y="22" font-size="12" fill="#aab8b5">{day.month}月</text>'
            last_month = day.month
        day += dt.timedelta(days=1)
    body += '<text x="28" y="172" font-size="12" fill="#aab8b5">浅绿：有训练记录　深色：未录入训练</text>'
    return svg(body, 760, 190, "年度训练日历")


def curve(strength):
    records = strength["monthly"]
    maximum = max((r["weight"] for r in records if r), default=1) or 1
    body = '<line x1="48" y1="236" x2="724" y2="236" stroke="#364046"/>'
    for tick in (0, .5, 1):
        y = 236 - tick * 172
        body += f'<line x1="48" y1="{y}" x2="724" y2="{y}" stroke="#25312d"/>'
        body += f'<text x="38" y="{y+5}" text-anchor="end" font-size="12" fill="#aab8b5">{fmt(maximum*tick)}</text>'
    previous = None
    for i, record in enumerate(records):
        x = 64 + i * 58
        body += f'<text x="{x}" y="266" text-anchor="middle" font-size="13" fill="#aab8b5">{i+1}月</text>'
        if record is None:
            previous = None
            continue
        y = 236 - record["weight"] / maximum * 172
        if previous:
            body += f'<line x1="{previous[0]}" y1="{previous[1]}" x2="{x}" y2="{y}" stroke="#c8fa74" stroke-width="3"/>'
        body += f'<circle cx="{x}" cy="{y}" r="5" fill="#c8fa74"/><text x="{x}" y="{y-13}" text-anchor="middle" font-size="13" fill="#e5ede7">{fmt(record["weight"])}</text>'
        previous = (x, y)
    return svg(body, 760, 290, strength["name"] + "月最高记录重量")


def document(template, view, image_url):
    css = template.css_path.read_text(encoding="utf-8")
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' + \
        f'<title>{text(view["year"])} · {text(view["title"])}</title><style>{css}</style></head><body>' + \
        template.render(view, image_url) + '</body></html>'
