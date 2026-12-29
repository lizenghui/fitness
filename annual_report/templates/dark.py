from pathlib import Path
from . import TemplateDefinition
from ..render import bars, calendar, curve, fmt, paragraph, text


def render(view, image_url):
    chapters = []
    def chapter(label, title, body, cls=""):
        number = len(chapters) + 1
        chapters.append(f'<section class="chapter {cls}"><header><span class="eyebrow">TRAINING / {view["year"]} / {text(label)}</span><span class="chapter-no">{number:02}</span></header><h2>{text(title)}</h2>{body}<footer><span>{text(view["title"])} · {view["year"]}</span><span>{number:02}</span></footer></section>')
    def photo(p, label=""):
        return '<figure><div class="photo-frame"><img alt="' + text(p["caption"] or label or "训练照片") + '" src="' + text(image_url(p["asset_id"])) + f'" style="object-position:{p["x"]}% {p["y"]}%"></div><figcaption><strong>{text(label)}</strong><time>{text(p["date"])}</time>{paragraph(p["caption"], "caption")}</figcaption></figure>'
    coverage = f'记录覆盖 {view["first"]} — {view["last"]}' if view["first"] else '所选年份暂无训练记录'
    metrics = ''.join(f'<div class="metric"><b>{fmt(value)}</b><span>{label}</span></div>' for value, label in
                      ((view["session_count"], "次训练"), (view["training_days"], "个训练日"),
                       (view["completed_entries"], "条完成动作"), (view["recorded_sets"], "组已记录训练")))
    chapter("ANNUAL RECAP", view["title"], f'<div class="year">{view["year"]}<span>YOUR YEAR IN TRAINING</span></div>' +
            paragraph(view["motto"], "motto") + f'<p class="coverage">{coverage}</p><div class="metrics">{metrics}</div>' +
            paragraph(view["texts"]["overview"]) + f'<p class="note">组数仅统计已填写值。{view["missing_sets"]} 条完成动作缺少组数；{view["skipped"]} 条跳过动作未计入完成动作。记录覆盖范围不代表全年数据完整。</p>', "hero")
    photos, sections = view["photos"], view["sections"]
    if sections["comparison"] and photos["before"] and photos["after"]:
        chapter("THEN & NOW", "把变化留在照片里", '<div class="comparison">' + photo(photos["before"], "BEFORE / 起点") + photo(photos["after"], "AFTER / 此刻") + '</div><p class="note">照片与说明由本人选择，不从照片估算体脂或身体指标。</p>')
    if sections["rhythm"]:
        chapter("CONSISTENCY", "这一年，练出了节奏", paragraph(view["texts"]["rhythm"]) +
                '<div class="chart"><h3>每月训练次数</h3>' + bars(view["months"], list(range(1,13)), "每月训练次数") +
                '</div><div class="chart"><h3>训练日历</h3>' + calendar(view) +
                '</div><div class="chart"><h3>星期出勤 · 训练日数</h3>' + bars(view["weekdays"], ["一","二","三","四","五","六","日"], "星期训练日分布", 160) + '</div>')
    if sections["progress"]:
        ranking = ''.join(f'<li><span class="rank">{i+1:02}</span><span>{text(e["name"])}</span><b>{e["count"]}<small>课</small></b></li>' for i, e in enumerate(view["top"]))
        chapter("MOVEMENTS", "反复练习，留下积累", paragraph(view["texts"]["progress"]) +
                '<h3>动作出勤榜</h3><ol class="ranking">' + ranking + '</ol><p class="note">按出现课程数排名，同课重复动作只计一次；排除跳过动作，仅应用本人确认的名称合并。</p>')
        for s in view["strength"]:
            monthly = ''.join(f'<tr><td>{i+1}月</td><td>{fmt(r["weight"])} {s["unit"]}</td><td>{text(r["reps"])}</td><td>{text(r["date"])}</td></tr>' for i, r in enumerate(s["monthly"]) if r)
            difference = f'首末可比记录重量差值：{fmt(s["difference"])} {s["unit"]}。' if s["comparable"] else '首末记录次数不同、缺失或负重口径未确认，不计算提升百分比。'
            details = '<div class="strength-meta"><span>' + text(s["basis_label"]) + f'</span><span>{s["count"]} 条有效重量记录</span><span>最高 {fmt(s["peak"])} {s["unit"]}</span></div>'
            chapter("PERFORMANCE", s["name"], details + (curve(s) if s["count"] else '<p class="empty">暂无符合所选单位和口径的重量记录</p>') +
                    '<table><thead><tr><th>月份</th><th>最高重量</th><th>对应次数 / 原始记法</th><th>记录日期</th></tr></thead><tbody>' + monthly + '</tbody></table>' +
                    paragraph(difference, "note") + '<p class="note">无记录月份留空。曲线展示记录表现，不是 1RM 或身体力量的推断；单位、器械与负重口径须一致。</p>')
    if sections["gallery"] and photos["gallery"]:
        for i in range(0, len(photos["gallery"]), 4):
            chapter("TRAINING MOMENTS", "那些认真训练的瞬间", '<div class="gallery">' + ''.join(photo(p) for p in photos["gallery"][i:i+4]) + '</div>')
    if sections["reflection"] and view["texts"]["reflection"].strip():
        chapter("LOOKING BACK", "写给这一年的自己", paragraph(view["texts"]["reflection"], "reflection"))
    return '<main class="report">' + ''.join(chapters) + '</main>'


TEMPLATE = TemplateDefinition("dark", "深色 · 训练年鉴", render, Path(__file__).with_name("dark.css"))
