# 训练年鉴

个人本地健身年度总结工具，支持 SQLite / JSON 导入、照片与动作编辑、AI 感想草稿、离线网页和一键 PDF。独立于原有校对工具，源训练数据库只读。

## 运行

在工作区根目录执行：

```sh
python3 -B -m annual_report.server
```

打开 http://127.0.0.1:5051 。Python 3.9 或更新版本即可，不需要安装 Python 或 Node 依赖。PDF 使用本机 Chrome；首版验收环境为 macOS。

```sh
python3 -B -m annual_report.server --port 5052 --data-dir /path/to/report-projects
```

默认项目保存在 `annual_report/local_data/`，每个项目包含源文件副本、统一训练数据、配置和图片。编辑自动保存，也可点击“保存”；关闭服务后重新启动即可继续。导入当前数据库会创建一致性快照，不修改原文件。重新导入创建新项目，不覆盖已编辑报告。

## 使用

1. 点击“使用当前训练数据库”，或上传自己的 SQLite / JSON（最大 64 MB）。
2. 选择年份、标题、年度一句话和章节开关；默认选择最新有记录的年份。
3. 选择最多三个重点动作。手动确认负重口径，按 kg 或 lb 分别展示；展开记录可以排除不适合比较的条目。别名编辑格式为每行 `原名 => 统一名`，只合并相同器械和负重口径的动作。
4. 上传一组前后对比照和最多十二张训练照（JPEG / PNG / WebP，每张最大 20 MB），填写日期、说明并调整裁切位置。
5. 编辑事实文案和年度感想。概览、节奏和动作说明留空时使用自动文案。
6. 导出网页或下载 PDF。HTML 内嵌照片、SVG 图表和样式，断开服务后仍能阅读；PDF 保留深色背景，按 A4 分页。

对比照不完整、相册为空或感想为空时，对应章节不输出；也可以主动关闭章节。记录覆盖日期不代表已收集完整全年数据。

## 数据格式与口径

SQLite 必需表：`sessions(id,date)` 和 `exercises(session_id,name)`。课程 ID 用于关联动作，不能用课次替代。重量、次数、组数和其他已有字段均可选；不依赖 attendance 或 notebooks 表。

统一 JSON 版本为 1，也接受现有 `cycle-1.json` 的顶层 sessions 结构：

```json
{
  "schema_version": 1,
  "sessions": [
    {
      "date": "2026-01-10",
      "theme": "下肢",
      "exercises": [
        {
          "name": "杠铃深蹲",
          "weight_kg": 80,
          "reps": 8,
          "sets": 3,
          "weight_basis": "total",
          "skipped": false,
          "uncertain": false
        }
      ]
    }
  ]
}
```

`reps` 可为数字或原始文字，支持 `reps_scheme` 数组；附加字段保留在统一数据中。`weight_basis` 可为 `unknown`（默认）、`per_hand`、`total`、`added`，不从动作名称猜测。最多导入 20,000 节课和 200,000 条动作。

- 训练次数按课程计；训练日数按日期去重。月份图按课程数，星期图按训练日数。连续训练周以周一为起点，仅统计所选年份内有训练的周。
- 完成动作记录数排除 skipped；动作榜按出现课程数，同课重复动作仅计一次。uncertain 条目保留在数量中并标记，但不参与重量曲线。
- 组数只汇总未跳过动作已填的 sets，缺失值不当作已知零；报告显示缺失数量。
- 月度曲线按所选单位取最高记录重量，保留对应次数和日期，空月份不补零。双单位记录不相加。已明确不同口径、不确定或手动排除的记录不进入曲线。
- 旧数据缺少负重口径时可展示记录趋势；用户确认同组负重口径且首末次数一致、已填写时才显示记录重量差值。不计算 1RM、提升百分比、总吨位、热量或体脂。

## AI 与 PDF

“AI 设置”填写兼容 Chat Completions 的 API 基础地址（例如 `https://api.openai.com/v1`）、模型名称和密钥。请求发往基础地址后的 `/chat/completions`。兼容的本地模型可以不填密钥。设置只存在服务进程内，重启后清除；密钥不会返回给页面或写入项目。

只有点击生成时才发送年度统计、选择动作的月度最高重量和填写的报告文字，不发送照片、照片说明或完整逐课明细。结果先作为可编辑草稿保存，点击“采用”才替换感想。模型可能写错事实，采用前应核对；未配置或调用失败不影响保存和导出。

PDF 自动查找 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`，也可通过 `REPORT_CHROME` 指定其他 Chrome / Chromium 可执行文件。每次导出使用独立临时浏览器配置，最长等待 55 秒。找不到浏览器或导出失败时明确提示，项目保留。

## 新增模板

在 `annual_report/templates/` 新增 Python 模块与 CSS，导出 `TEMPLATE`：

```python
from pathlib import Path
from . import TemplateDefinition
from ..render import text

def render(view, image_url):
    # view 是同一份 ReportViewModel，不在模板里重新查询或计算数据。
    # image_url(asset_id) 在预览时返回本地 URL，导出时返回 data URL。
    return f'<main>{view["year"]} · {text(view["title"])}</main>'

TEMPLATE = TemplateDefinition(
    "my-template", "我的模板", render, Path(__file__).with_name("my-template.css")
)
```

重启服务后自动发现模板，显示在模板选择器。CSS 同时包含网页样式和 `@media print` / `@page` 样式。复用 `render.py` 的安全文字处理和 SVG 图表工具；模板不依赖 AI、项目存储或导出方式。

## 接口与验证

主要接口：`GET /api/templates`、`GET /api/projects`、`POST /api/projects/import`、`GET/PUT /api/projects/{id}`、`POST /api/projects/{id}/photos`、`POST /api/projects/{id}/ai-draft`、`GET /api/projects/{id}/preview`、`GET /api/projects/{id}/export.html` 和 `export.pdf`。AI 设置通过 `GET/PUT /api/ai-settings` 管理。

导入请求为 `{"source":"workspace"}`，或 `{"filename":"data.json","data":"BASE64"}`；照片请求为 `{"data":"BASE64"}`。项目写入为 `{"revision":0,"config":{...}}`，版本冲突返回 409；读取返回 project、years、catalog 和 view。统一模型、项目和视图均含 schema_version，当前值为 1。

```sh
python3 -B -m unittest annual_report.tests.test_reports -v
RUN_PDF_TESTS=1 python3 -B -m unittest annual_report.tests.test_reports -v
node --check annual_report/static/app.js
```

测试覆盖真实年度统计、缺失数据、动作口径、源库只读、项目恢复、版本冲突、照片和离线导出、模板扩展及本地模拟 AI。实际云模型调用需要自行配置服务，自动测试使用本地模拟服务。
