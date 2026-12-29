#!/usr/bin/env python3
"""Build the standalone 2025 recap from a read-only SQLite connection."""
import collections
import datetime
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def analyze_insights(sessions, active, months):
    leg_sessions = [session for session in sessions if '下肢' in (session['theme'] or '')]
    side_records = [exercise for exercise in active if '侧' in (exercise['reps'] or '')]
    side_sessions = {exercise['session_id'] for exercise in side_records}
    bench_80 = [exercise for exercise in active
                if exercise['name'] == '杠铃平板卧推' and exercise['weight_kg'] == 80]
    weekday_count = collections.Counter(datetime.date.fromisoformat(session['date']).weekday()
                                        for session in sessions)
    late_sessions = [session for session in sessions if session['date'] >= '2025-11-01']
    late_fixed_days = sum(datetime.date.fromisoformat(session['date']).weekday() in (1, 4)
                          for session in late_sessions)
    november_sessions = [session for session in sessions if session['date'].startswith('2025-11')]
    november_metcon = [exercise for exercise in active if exercise['date'].startswith('2025-11')
                       and (exercise['phase'] == 'metcon' or '代谢' in (exercise['note'] or '')
                            or '代谢' in exercise['name'])]
    metcon_sessions = {exercise['session_id'] for exercise in november_metcon}
    squat_records = [exercise for exercise in active if exercise['name'] == '杠铃深蹲']
    squat_sets = sum(exercise['sets'] or 0 for exercise in squat_records)
    late_mixed = [session for session in late_sessions
                  if '上' in (session['theme'] or '') and '下肢' in session['theme']]
    december = months[11]
    leg_months = len({session['date'][5:7] for session in leg_sessions})
    insights = [
        dict(slug='leg', title='练腿死忠',
             copy='一半的课表都写着下肢。\n楼梯：这事我记下了。',
             fact=f"{len(leg_sessions)} / {len(sessions)} 节课程主题含下肢，覆盖 {leg_months} 个月。",
             metric=f'{len(leg_sessions)} / {len(sessions)}', label='节课程主题含下肢',
             evidence='按原始课程主题包含“下肢”筛选；这是已入库课表的分布，不推断计划中的练腿日是否跳过。',
             lessons=[session['lesson'] for session in leg_sessions]),
        dict(slug='sides', title='左右端水大师',
             copy='每一节课，都给两边安排了任务。\n左边右边，你谁也不偏心。',
             fact=f'{len(side_records)} 条次数/时间写着“侧”；全年 {len(side_sessions)} 节课，每节都有。',
             metric=f'{len(side_sessions)} / {len(sessions)}', label='节课都有按侧记录',
             evidence=f'排除跳过记录，按 reps 原文含“侧”筛选，共 {len(side_records)} 条；覆盖全部课程。不据此推断左右实际完成量相同。',
             lessons=sorted(session['lesson'] for session in sessions if session['id'] in side_sessions)),
        dict(slug='bench', title='80 公斤熟人局',
             copy='第一次推 5 下，后来推到 7 下。\n同样的 80 公斤，越来越熟。',
             fact=f"11.28→12.26：80 kg × {bench_80[0]['reps']} 次→{bench_80[-1]['reps']} 次，均为 3 组；期间 {len(bench_80)} 条记录。",
             metric='5 → 7', label='次 / 同样的 80 kg',
             evidence='同名动作“杠铃平板卧推”、weight_kg=80，按日期排列：11.28 为 5 次，12.05、12.12 为 6 次，12.19、12.26 为 7 次；均记录 3 组。',
             lessons=[exercise['lesson'] for exercise in bench_80]),
        dict(slug='routine', title='周二周五钉子户',
             copy='到了周二、周五，训练场总能刷出你。\n这两个日子，已经有你的固定席位。',
             fact=f'全年 {weekday_count[1] + weekday_count[4]} / {len(sessions)} 个训练日落在周二或周五；11—12 月 {late_fixed_days} / {len(late_sessions)} 次全在这两天。',
             metric=f'{late_fixed_days} / {len(late_sessions)}', label='次 / 年末固定周二与周五',
             evidence='按课程日期计算星期。全年周二 29 天、周五 28 天；11—12 月周二 9 天、周五 8 天。记录只支持星期规律，不推断到场时刻。',
             lessons=[session['lesson'] for session in late_sessions]),
        dict(slug='finisher', title='十一月，收尾加辣',
             copy='练到收尾，还给自己加一道代谢。\n波比、大绳、药球：轮流上桌。',
             fact=f'11 月 {len(november_sessions)} 节课，{len(metcon_sessions)} 节都有代谢训练记录。',
             metric=f'{len(metcon_sessions)} / {len(november_sessions)}', label='节 / 十一月都有代谢训练',
             evidence='排除跳过记录，按 phase=metcon、备注含“代谢”或动作名含“代谢”任一条件筛选；11 月覆盖全部 8 节课。',
             lessons=sorted(exercise['lesson'] for exercise in november_metcon)),
        dict(slug='squat', title='100 公斤常驻嘉宾',
             copy='深蹲架上的 100 公斤，\n被你练成了全年老朋友。',
             fact=f'{len(squat_records)} 条杠铃深蹲记录，全部 100 kg × 8 次；已记录 {squat_sets} 组。',
             metric=f'{squat_sets}', label='组 / 100 kg 杠铃深蹲',
             evidence='按原始动作名“杠铃深蹲”筛选，排除跳过，21 条记录全部为 100 kg、8 次；各条组数为 3 或 4，合计 70 组。',
             lessons=[exercise['lesson'] for exercise in squat_records]),
        dict(slug='fullbody', title='全身联动玩家',
             copy='练到年底，上下肢开始组队营业。\n一张课表，调动全身。',
             fact=f'11—12 月 {len(late_mixed)} / {len(late_sessions)} 节课，主题全部组合上肢与下肢。',
             metric=f'{len(late_mixed)} / {len(late_sessions)}', label='节 / 年末上下肢组合课',
             evidence='11—12 月原始主题同时包含“上”与“下肢”：上肢拉+下肢推、上肢推+下肢拉、下肢推+上肢拉，共 17 节。',
             lessons=[session['lesson'] for session in late_mixed]),
        dict(slug='december', title='年底冲刺选手',
             copy='十二月，你把训练频率拉到全年最高。\n年终奖，给自己发了一点实力。',
             fact=f"12 月 {december['sessions']} 节课，全年最多；月均 {len(sessions) / 12:g} 节。",
             metric=str(december['sessions']), label='节 / 全年最忙训练月',
             evidence='按课程日期统计各月课程数：7、6、7、8、7、8、8、7、8、7、8、9；12 月为唯一最高值。',
             lessons=[session['lesson'] for session in sessions if session['date'].startswith('2025-12')]),
    ]
    return insights


def build():
    with sqlite3.connect(f"file:{ROOT / 'data/fitness.sqlite'}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        sessions = [dict(r) for r in db.execute(
            "SELECT id, lesson, date, theme FROM sessions WHERE date >= '2025-01-01' AND date < '2026-01-01' ORDER BY date, lesson"
        )]
        exercises = [dict(r) for r in db.execute(
            "SELECT e.*, s.date, s.lesson FROM exercises e JOIN sessions s ON s.id=e.session_id WHERE s.date >= '2025-01-01' AND s.date < '2026-01-01' ORDER BY s.date, e.seq, e.id"
        )]
        attendance = db.execute(
            "SELECT COUNT(*) FROM attendance WHERE date >= '2025-01-01' AND date < '2026-01-01'"
        ).fetchone()[0]
    active = [e for e in exercises if not e['skipped']]
    by_session = collections.defaultdict(list)
    for e in exercises:
        by_session[e['session_id']].append(e)
    for s in sessions:
        s['exercises'] = [{k: e[k] for k in ('name', 'weight_kg', 'weight_lb', 'reps', 'sets', 'note', 'skipped')} for e in by_session[s['id']]]
    months = []
    for month in range(1, 13):
        prefix = f'2025-{month:02}'
        month_sessions = [s for s in sessions if s['date'].startswith(prefix)]
        month_exercises = [e for e in exercises if e['date'].startswith(prefix)]
        months.append(dict(month=month, sessions=len(month_sessions), entries=len(month_exercises),
                           sets=sum(e['sets'] or 0 for e in month_exercises if not e['skipped'])))
    strength = {}
    for key, name in [('bench', '杠铃平板卧推'), ('trap', '六角杠硬拉'), ('squat', '杠铃深蹲')]:
        rows = [e for e in active if e['name'] == name and e['weight_kg'] is not None]
        strength[key] = dict(name=name, count=len(rows), first={k: rows[0][k] for k in ('date', 'weight_kg', 'reps', 'sets')},
                             last={k: rows[-1][k] for k in ('date', 'weight_kg', 'reps', 'sets')},
                             peak=max(e['weight_kg'] for e in rows), monthly=[])
        for month in range(1, 13):
            weights = [e['weight_kg'] for e in rows if e['date'].startswith(f'2025-{month:02}')]
            strength[key]['monthly'].append(max(weights) if weights else None)
    names = collections.Counter(e['name'] for e in active)
    weekdays = collections.Counter(datetime.date.fromisoformat(s['date']).weekday() for s in sessions)
    data = dict(year=2025, session_count=len(sessions), entry_count=len(exercises), attendance_count=attendance,
                skipped=sum(bool(e['skipped']) for e in exercises), recorded_sets=sum(e['sets'] or 0 for e in active),
                missing_sets=sum(e['sets'] is None for e in active), first=sessions[0]['date'], last=sessions[-1]['date'],
                active_months=sum(m['sessions'] > 0 for m in months), months=months, sessions=sessions, strength=strength,
                top=[dict(name=name, count=count) for name, count in names.most_common(5)],
                weekdays=[weekdays[i] for i in range(7)], insights=analyze_insights(sessions, active, months),
                source='data/fitness.sqlite', generated=datetime.datetime.now().astimezone().isoformat(timespec='seconds'))
    encoded = json.dumps(data, ensure_ascii=False, indent=2)
    (HERE / 'data.json').write_text(encoded + '\n', encoding='utf-8')
    template = (HERE / 'report.template.html').read_text(encoding='utf-8')
    (HERE / 'index.html').write_text(template.replace('__REPORT_DATA__', encoded.replace('</', '<\/')), encoding='utf-8')
    deck_template = (HERE / 'insights.template.html').read_text(encoding='utf-8')
    (HERE / 'insights.html').write_text(deck_template.replace('__REPORT_DATA__', encoded.replace('</', '<\/')), encoding='utf-8')
    copybook = '# 2025 年度训练人格 · 文案与数据依据\n\n'
    copybook += '每张卡片把真实记录与趣味文案放在一起。文案中的楼梯、固定席位等为修辞；具体数字以数据注脚为准。\n\n'
    for insight in data['insights']:
        copybook += f"## {insight['title']}\n\n{insight['copy']}\n\n**数据注脚：** {insight['fact']}\n\n**分析依据：** {insight['evidence']}\n\n**回查课次：** {', '.join(str(lesson) for lesson in insight['lessons'])}\n\n"
    (HERE / '年度洞察文案.md').write_text(copybook, encoding='utf-8')
    summary = f'''# 2025 健身年度战报

> 把坚持，练成实力。

全年 {data['session_count']} 节训练课，12 个月都有训练记录。记录从 {data['first']} 延续到 {data['last']}，对应第 117–206 课。

- 训练课：{data['session_count']} 节；出勤记录：{attendance} 条。
- 动作记录：{data['entry_count']} 条，其中 {data['skipped']} 条标记跳过。
- 已记录组数：{data['recorded_sets']:,} 组；另有 {data['missing_sets']} 条未标记跳过的动作未填组数，未作估算。
- 最多训练的月份：12 月，9 节课。月均 7.5 节；每个月 6–9 节。
- 杠铃平板卧推：1 月 14 日 70 kg × 6 次 × 3 组 → 12 月 26 日 80 kg × 7 次 × 3 组，记录重量增加 10 kg（14.3%）。
- 六角杠硬拉：2 月 13 日 100 kg × 8 次 × 4 组 → 12 月 19 日 110 kg × 8 次 × 3 组，记录重量增加 10 kg；组数不同，未据此比较总训练量。
- 杠铃深蹲：全年 21 条记录，记录重量均为 100 kg、次数均为 8 次；组数为 3 或 4 组。
- 出现最多的动作名称：引体向上 35 条、杠铃平板卧推 32 条、六角杠硬拉 24 条、杠铃深蹲 21 条、哑铃交替卧推 21 条。
- 训练日中，周二 29 天、周五 28 天，合计 57/90 天。
- 10 月起，课程主题由上肢推、上肢拉、下肢等，更多转为上下肢组合；11–12 月 17 节课的主题全部包含上下肢组合。

## 每月记录

| 月份 | 课程 | 动作记录 | 已记录组数（排除跳过） |
|---|---:|---:|---:|
'''
    summary += ''.join(f"| {m['month']} 月 | {m['sessions']} | {m['entries']} | {m['sets']} |\n" for m in months)
    summary += '\n## 年度训练人格\n\n'
    for insight in data['insights']:
        summary += f"### {insight['title']}\n\n{insight['copy']}\n\n{insight['fact']}\n\n"
    summary += '''
## 数据口径

以当前 SQLite 中日期属于 2025 年的课程为范围。课程数按课程记录计数；动作条数包含跳过记录；组数为未标记跳过动作的已填 sets 之和，包含有记录的代谢组，不另加备注中的热身。动作榜按原始名称、排除跳过统计，不合并别名。月度重量曲线为同名动作当月最高记录重量，不是单次极限（1RM）。重量、次数和组数保留原始口径；未估算时长、热量、缺失重量、总吨位或身体变化。

网页版：index.html；分享海报：fitness-2025.png；可打印版本：fitness-2025.pdf。
'''
    (HERE / '年度总结.md').write_text(summary, encoding='utf-8')
    print(json.dumps({k: data[k] for k in ('session_count', 'entry_count', 'recorded_sets', 'missing_sets')}, ensure_ascii=False))


if __name__ == '__main__':
    build()
