"""Import adapters and template-independent annual statistics (standard library only)."""
import collections
import datetime as dt
import json
import math
import sqlite3
from pathlib import Path

VERSION = 1
SECTIONS = ("comparison", "rhythm", "progress", "gallery", "reflection")
BASES = {"unknown": "记录重量 · 口径未确认", "per_hand": "单手重量",
         "total": "总重量", "added": "额外负重"}


class ValidationError(ValueError):
    pass


def number(value, path, integer=False):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"{path} 必须是非负数字")
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValidationError(f"{path} 必须是非负数字")
    if not math.isfinite(result) or result < 0 or (integer and not result.is_integer()):
        raise ValidationError(f"{path} 必须是非负{'整数' if integer else '数字'}")
    return int(result) if integer else result


def flag(value, path):
    if value in (None, False, 0, "", "0"):
        return False
    if value in (True, 1, "1"):
        return True
    raise ValidationError(f"{path} 必须是布尔值")


def date(value, path):
    try:
        parsed = dt.date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return value
    except (ValueError, TypeError):
        raise ValidationError(f"{path} 需要 YYYY-MM-DD 日期")


def normalize(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
        raise ValidationError("JSON 顶层需要 sessions 数组")
    if payload.get("schema_version", VERSION) != VERSION:
        raise ValidationError("不支持此数据版本；当前为 schema_version=1")
    if len(payload["sessions"]) > 20000:
        raise ValidationError("训练记录超过 20,000 条")
    sessions = []
    exercise_count = 0
    for i, raw in enumerate(payload["sessions"]):
        path = f"sessions[{i}]"
        if not isinstance(raw, dict):
            raise ValidationError(f"{path} 需要对象")
        s = dict(raw)
        if "id" in raw:
            s["source_id"] = raw["id"]
        s["id"] = f"s{i}"
        s["date"] = date(raw.get("date"), path + ".date")
        exercises = raw.get("exercises", [])
        if not isinstance(exercises, list) or len(exercises) > 1000:
            raise ValidationError(f"{path}.exercises 需要不超过 1,000 条的数组")
        exercise_count += len(exercises)
        if exercise_count > 200000:
            raise ValidationError("动作记录超过 200,000 条")
        s["exercises"] = []
        for j, item in enumerate(exercises):
            ep = f"{path}.exercises[{j}]"
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                raise ValidationError(f"{ep}.name 需要非空动作名称")
            e = dict(item)
            if "id" in item:
                e["source_id"] = item["id"]
            if "session_id" in item:
                e["source_session_id"] = item["session_id"]
            e.update(id=f"s{i}:e{j}", name=item["name"].strip(), date=s["date"], session_id=s["id"])
            for key in ("weight_kg", "weight_lb", "sets"):
                e[key] = number(item.get(key), ep + "." + key, integer=key == "sets")
            for key in ("skipped", "uncertain"):
                e[key] = flag(item.get(key), ep + "." + key)
            basis = item.get("weight_basis") or "unknown"
            if basis not in BASES:
                raise ValidationError(f"{ep}.weight_basis 不受支持")
            e["weight_basis"] = basis
            if isinstance(e.get("reps_scheme"), str):
                try:
                    e["reps_scheme"] = json.loads(e["reps_scheme"])
                except ValueError:
                    pass
            s["exercises"].append(e)
        sessions.append(s)
    sessions.sort(key=lambda s: (s["date"], s["id"]))
    return dict(schema_version=VERSION, sessions=sessions,
                metadata={k: v for k, v in payload.items() if k not in ("sessions", "schema_version")})


def import_sqlite(path):
    try:
        with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            for table, required in (("sessions", {"id", "date"}), ("exercises", {"session_id", "name"})):
                cols = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                if not required <= cols:
                    raise ValidationError(f"SQLite 的 {table} 表缺少字段：{', '.join(sorted(required - cols))}")
            if db.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] > 200000:
                raise ValidationError("动作记录超过 200,000 条")
            sessions = [dict(r) for r in db.execute("SELECT * FROM sessions LIMIT 20001")]
            by_id = {}
            for s in sessions:
                if s["id"] in by_id:
                    raise ValidationError("sessions.id 不能重复")
                s["exercises"] = []
                by_id[s["id"]] = s
            for row in db.execute("SELECT * FROM exercises LIMIT 200001"):
                e = dict(row)
                if e["session_id"] not in by_id:
                    raise ValidationError("exercises 存在未关联课程的记录")
                by_id[e["session_id"]]["exercises"].append(e)
            for s in sessions:
                s["exercises"].sort(key=lambda e: (e.get("seq") or 0, str(e.get("id", ""))))
        return normalize({"sessions": sessions})
    except sqlite3.Error as exc:
        raise ValidationError(f"无法读取 SQLite 数据：{exc}")


def years(dataset):
    return sorted({int(s["date"][:4]) for s in dataset["sessions"]}, reverse=True)


def default_config(dataset):
    year = (years(dataset) or [dt.date.today().year])[0]
    cfg = dict(year=year, template_id="dark", title="健身年度总结", motto="把坚持，练成自己的节奏。",
               sections={key: True for key in SECTIONS}, aliases={}, highlights=[],
               photos={"before": None, "after": None, "gallery": []},
               overview_text="", rhythm_text="", progress_text="", reflection="", ai_draft="")
    cfg["highlights"] = [dict(name=e["name"], unit=e["units"][0], basis="unknown", excluded_ids=[])
                         for e in catalog(dataset, cfg) if e["units"]][:3]
    return cfg


def canonical(name, cfg):
    return cfg.get("aliases", {}).get(name, name)


def active_rows(dataset, cfg):
    return [e for s in dataset["sessions"] if int(s["date"][:4]) == cfg["year"]
            for e in s["exercises"] if not e["skipped"]]


def catalog(dataset, cfg):
    groups = collections.defaultdict(list)
    for e in active_rows(dataset, cfg):
        groups[canonical(e["name"], cfg)].append(e)
    result = []
    for name, rows in groups.items():
        result.append(dict(name=name, count=len({e["session_id"] for e in rows}),
                           raw_names=sorted({e["name"] for e in rows}),
                           units=[u for u in ("kg", "lb") if any(e["weight_" + u] is not None for e in rows)]))
    return sorted(result, key=lambda e: (-e["count"], e["name"]))


def rep_text(e):
    reps = e.get("reps")
    if reps is not None and str(reps).strip():
        return str(reps)
    scheme = e.get("reps_scheme")
    return " + ".join(map(str, scheme)) if isinstance(scheme, list) else "未记录"


def strength(rows, selection, cfg):
    unit, basis = selection["unit"], selection["basis"]
    excluded = set(selection.get("excluded_ids", []))
    records, eligible = [], []
    for e in rows:
        if canonical(e["name"], cfg) != selection["name"]:
            continue
        ok_basis = e["weight_basis"] == basis or e["weight_basis"] == "unknown"
        ok = e["weight_" + unit] is not None and not e["uncertain"] and ok_basis and e["id"] not in excluded
        record = dict(id=e["id"], date=e["date"], name=e["name"], weight=e["weight_" + unit],
                      reps=rep_text(e), sets=e["sets"], note=str(e.get("note") or ""),
                      basis=e["weight_basis"], eligible=ok, excluded=e["id"] in excluded, uncertain=e["uncertain"])
        records.append(record)
        if ok:
            eligible.append(record)
    eligible.sort(key=lambda r: (r["date"], r["id"]))
    monthly = []
    for month in range(1, 13):
        matches = [r for r in eligible if int(r["date"][5:7]) == month]
        monthly.append(max(matches, key=lambda r: r["weight"]) if matches else None)
    first, last = (eligible[0], eligible[-1]) if eligible else (None, None)
    comparable = bool(first and len(eligible) >= 2 and basis != "unknown" and
                      first["reps"] == last["reps"] and first["reps"] != "未记录")
    return dict(name=selection["name"], unit=unit, basis=basis, basis_label=BASES[basis],
                monthly=monthly, first=first, last=last, peak=max((r["weight"] for r in eligible), default=None),
                count=len(eligible), comparable=comparable,
                difference=round(last["weight"] - first["weight"], 4) if comparable else None, records=records)


def build_view(dataset, cfg):
    year = cfg["year"]
    sessions = [s for s in dataset["sessions"] if int(s["date"][:4]) == year]
    rows = active_rows(dataset, cfg)
    days = sorted({s["date"] for s in sessions})
    month_counts = collections.Counter(int(s["date"][5:7]) for s in sessions)
    weekday_counts = collections.Counter(dt.date.fromisoformat(d).weekday() for d in days)
    day_counts = collections.Counter(s["date"] for s in sessions)
    weeks = sorted({dt.date.fromisoformat(d) - dt.timedelta(days=dt.date.fromisoformat(d).weekday()) for d in days})
    longest = run = 0
    previous = None
    for week in weeks:
        run = run + 1 if previous is not None and (week - previous).days == 7 else 1
        longest = max(longest, run)
        previous = week
    most = max(month_counts.values(), default=0)
    best_months = [m for m in range(1, 13) if month_counts[m] == most] if most else []
    missing_sets = sum(e["sets"] is None for e in rows)
    overview = f"{year} 年已录入 {len(sessions)} 次训练，分布在 {len(days)} 个训练日。完成 {len(rows)} 条动作记录，已填写的组数共 {sum(e['sets'] or 0 for e in rows):,} 组。"
    if missing_sets:
        overview += f"另有 {missing_sets} 条完成动作未填组数，未作估算。"
    rhythm = f"{len(month_counts)} 个月有训练记录，最长连续 {longest} 周有训练。"
    if most:
        rhythm += f"训练最多的月份为 {'、'.join(map(str, best_months))} 月，各 {most} 次。"
    view = dict(schema_version=VERSION, year=year, title=cfg["title"], motto=cfg["motto"],
                session_count=len(sessions), training_days=len(days), completed_entries=len(rows),
                recorded_sets=sum(e["sets"] or 0 for e in rows), missing_sets=missing_sets,
                skipped=sum(e["skipped"] for s in sessions for e in s["exercises"]),
                uncertain=sum(e["uncertain"] for e in rows), first=days[0] if days else None, last=days[-1] if days else None,
                active_months=len(month_counts), longest_weeks=longest,
                months=[month_counts[m] for m in range(1, 13)], weekdays=[weekday_counts[w] for w in range(7)],
                days=dict(day_counts), top=catalog(dataset, cfg)[:8],
                strength=[strength(rows, h, cfg) for h in cfg["highlights"]],
                texts=dict(overview=cfg["overview_text"] or overview, rhythm=cfg["rhythm_text"] or rhythm,
                           progress=cfg["progress_text"] or "月度曲线展示最高记录重量与对应次数，反映已记录的训练表现，不是单次极限估算。",
                           reflection=cfg["reflection"]),
                sections=cfg["sections"], photos=cfg["photos"])
    return view


def validate_config(cfg, template_ids, asset_ids):
    if not isinstance(cfg, dict):
        raise ValidationError("报告配置需要对象")
    result = {}
    year = cfg.get("year")
    if isinstance(year, bool) or not isinstance(year, int) or not 1900 <= year <= 9999:
        raise ValidationError("年份需要 1900–9999 的整数")
    result["year"] = year
    if cfg.get("template_id") not in template_ids:
        raise ValidationError("未知模板")
    result["template_id"] = cfg["template_id"]
    for key, limit in (("title", 100), ("motto", 300), ("overview_text", 3000), ("rhythm_text", 3000),
                       ("progress_text", 3000), ("reflection", 12000), ("ai_draft", 16000)):
        value = cfg.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValidationError(f"{key} 需要不超过 {limit} 字的文字")
        result[key] = value
    sections = cfg.get("sections", {})
    if not isinstance(sections, dict) or any(not isinstance(sections.get(k, True), bool) for k in SECTIONS):
        raise ValidationError("章节开关需要布尔值")
    result["sections"] = {k: sections.get(k, True) for k in SECTIONS}
    aliases = cfg.get("aliases", {})
    if not isinstance(aliases, dict) or len(aliases) > 2000 or any(
            not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip() or len(v) > 200 for k, v in aliases.items()):
        raise ValidationError("动作别名需要原名到统一名称的映射")
    result["aliases"] = {k.strip(): v.strip() for k, v in aliases.items()}
    highlights = cfg.get("highlights", [])
    if not isinstance(highlights, list) or len(highlights) > 3:
        raise ValidationError("最多选择 3 个重点动作")
    result["highlights"] = []
    for h in highlights:
        if not isinstance(h, dict) or not isinstance(h.get("name"), str) or not h["name"].strip() or h.get("unit") not in ("kg", "lb") or h.get("basis") not in BASES:
            raise ValidationError("重点动作需要名称、kg/lb 单位和负重口径")
        excluded = h.get("excluded_ids", [])
        if not isinstance(excluded, list) or len(excluded) > 200000 or any(not isinstance(x, str) for x in excluded):
            raise ValidationError("排除记录需要 ID 数组")
        result["highlights"].append(dict(name=h["name"].strip(), unit=h["unit"], basis=h["basis"], excluded_ids=excluded))
    photos = cfg.get("photos", {})
    if not isinstance(photos, dict) or not isinstance(photos.get("gallery", []), list) or len(photos.get("gallery", [])) > 12:
        raise ValidationError("训练相册最多 12 张")
    def photo(p):
        if p is None:
            return None
        if not isinstance(p, dict) or p.get("asset_id") not in asset_ids:
            raise ValidationError("照片文件不存在，请重新上传")
        d = p.get("date", "")
        if d:
            date(d, "照片日期")
        caption = p.get("caption", "")
        if not isinstance(caption, str) or len(caption) > 120:
            raise ValidationError("照片说明最多 120 字")
        x, y = number(p.get("x", 50), "照片裁切 x"), number(p.get("y", 50), "照片裁切 y")
        if x is None or y is None or x > 100 or y > 100:
            raise ValidationError("照片裁切位置需要 0–100")
        return dict(asset_id=p["asset_id"], date=d, caption=caption, x=x, y=y)
    result["photos"] = dict(before=photo(photos.get("before")), after=photo(photos.get("after")),
                            gallery=[photo(p) for p in photos.get("gallery", [])])
    if any(p is None for p in result["photos"]["gallery"]):
        raise ValidationError("相册照片不能为空")
    return result
