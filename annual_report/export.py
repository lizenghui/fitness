"""Print self-contained report HTML with a fresh headless Chrome profile."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def chrome_path():
    candidates = [os.environ.get("REPORT_CHROME"),
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")]
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def pdf(html):
    chrome = chrome_path()
    if not chrome:
        raise RuntimeError("未找到 Chrome。请安装 Chrome，或用 REPORT_CHROME 指定可执行文件路径。")
    with tempfile.TemporaryDirectory(prefix="fitness-pdf-") as tmp:
        tmp = Path(tmp)
        page, output = tmp / "report.html", tmp / "report.pdf"
        page.write_text(html, encoding="utf-8")
        args = [chrome, "--headless", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--disable-extensions", "--disable-background-networking",
                "--disable-component-update", "--disable-sync", "--no-pdf-header-footer",
                "--allow-file-access-from-files", "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=3000", f"--user-data-dir={tmp / 'profile'}",
                f"--print-to-pdf={output}", page.as_uri()]
        try:
            result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=55)
        except subprocess.TimeoutExpired:
            raise RuntimeError("PDF 渲染超时。项目已保存，可重试或减少照片后再次导出。")
        if result.returncode != 0 or not output.is_file():
            raise RuntimeError("Chrome 未能完成 PDF 导出。项目已保存，请检查 Chrome 是否可以运行后重试。")
        raw = output.read_bytes()
        if not raw.startswith(b"%PDF"):
            raise RuntimeError("Chrome 返回了无效 PDF，请重试。")
        return raw
