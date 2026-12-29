"""Run with python3 -m annual_report.server."""
import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from urllib.parse import urlsplit
from .ai import Provider
from .export import chrome_path, pdf
from .model import ValidationError, build_view, catalog, years
from .render import document
from .store import ConflictError, Store, decode_upload
from .templates import discover

HERE = Path(__file__).resolve().parent
WORKSPACE_DB = HERE.parent / "data" / "fitness.sqlite"


class Application:
    def __init__(self, data_dir, workspace_db=WORKSPACE_DB):
        self.templates = discover()
        if not self.templates:
            raise RuntimeError("至少需要一个报告模板")
        self.store = Store(data_dir, self.templates)
        self.provider = Provider()
        self.workspace_db = Path(workspace_db)
        self.pdf_lock = threading.Lock()

    def state(self, project_id):
        project, dataset = self.store.read(project_id)
        return dict(project=project, years=years(dataset), catalog=catalog(dataset, project["config"]),
                    raw_names=sorted({e["name"] for s in dataset["sessions"] for e in s["exercises"]}),
                    view=build_view(dataset, project["config"]))

    def html(self, project_id, inline=False):
        project, dataset = self.store.read(project_id)
        view = build_view(dataset, project["config"])
        return document(self.templates[project["config"]["template_id"]], view,
                        lambda asset_id: self.store.image_url(project_id, asset_id, inline))

    def import_workspace(self):
        if not self.workspace_db.is_file():
            raise ValidationError("未找到当前目录的训练数据库，请上传 SQLite 或 JSON")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "snapshot.sqlite"
            with sqlite3.connect(self.workspace_db.resolve().as_uri() + "?mode=ro", uri=True) as source:
                with sqlite3.connect(target) as destination:
                    source.backup(destination)
            return self.store.create(target.read_bytes(), self.workspace_db.name)


class Handler(BaseHTTPRequestHandler):
    @property
    def app(self):
        return self.server.app

    def respond(self, raw, mime="application/json; charset=utf-8", status=200, filename=None):
        if not isinstance(raw, bytes):
            raw = raw.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="' + filename + '"')
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, value, status=200):
        self.respond(json.dumps(value, ensure_ascii=False, allow_nan=False), status=status)

    def body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValidationError("请求需要 application/json")
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValidationError("请求长度无效")
        if not 0 < size <= 96 * 1024 * 1024:
            raise ValidationError("请求为空或超过 96 MB")
        try:
            value = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError):
            raise ValidationError("请求 JSON 无效")
        if not isinstance(value, dict):
            raise ValidationError("请求需要 JSON 对象")
        return value

    def dispatch(self):
        try:
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if self.headers.get("Host") not in hosts:
                self.json({"error": "仅接受本机访问"}, 403)
                return
            origin = self.headers.get("Origin")
            if origin and origin not in {"http://" + host for host in hosts}:
                self.json({"error": "请求来源无效"}, 403)
                return
            self.route(urlsplit(self.path).path)
        except ConflictError as exc:
            self.json({"error": str(exc)}, 409)
        except (ValidationError, ValueError, TypeError) as exc:
            self.json({"error": str(exc)}, 400)
        except FileNotFoundError as exc:
            self.json({"error": str(exc)}, 404)
        except RuntimeError as exc:
            self.json({"error": str(exc)}, 502)
        except Exception:
            import traceback
            traceback.print_exc()
            self.json({"error": "本地处理失败，请查看服务终端。已保存的项目仍可重新打开。"}, 500)

    def route(self, path):
        method = self.command
        if method == "GET" and path in ("/", "/app.js", "/app.css"):
            name = "index.html" if path == "/" else path[1:]
            mime = {"index.html": "text/html", "app.js": "text/javascript", "app.css": "text/css"}[name]
            self.respond((HERE / "static" / name).read_bytes(), mime + "; charset=utf-8")
            return
        if method == "GET" and path == "/api/health":
            self.json(dict(ok=True, chrome=bool(chrome_path()), workspace=bool(self.app.workspace_db.is_file())))
            return
        if method == "GET" and path == "/api/templates":
            self.json([dict(id=t.id, name=t.name) for t in self.app.templates.values()])
            return
        if path == "/api/ai-settings":
            if method == "GET":
                self.json(self.app.provider.public())
                return
            if method == "PUT":
                self.json(self.app.provider.configure(self.body()))
                return
        if method == "GET" and path == "/api/projects":
            self.json(self.app.store.list())
            return
        if method == "POST" and path == "/api/projects/import":
            value = self.body()
            if value.get("source") == "workspace":
                project_id = self.app.import_workspace()
            else:
                filename = value.get("filename")
                if not isinstance(filename, str):
                    raise ValidationError("请提供文件名")
                project_id = self.app.store.create(decode_upload(value.get("data"), 64 * 1024 * 1024), filename)
            self.json(self.app.state(project_id), 201)
            return
        match = re.fullmatch(r"/api/projects/([a-f0-9]{32})(?:/(.*))?", path)
        if not match:
            self.json({"error": "接口不存在"}, 404)
            return
        project_id, action = match.groups()
        if not action:
            if method == "GET":
                self.json(self.app.state(project_id))
                return
            if method == "PUT":
                value = self.body()
                self.app.store.save(project_id, value.get("config"), value.get("revision"))
                self.json(self.app.state(project_id))
                return
        if method == "POST" and action == "photos":
            self.json(self.app.store.upload_photo(project_id, decode_upload(self.body().get("data"), 20 * 1024 * 1024)), 201)
            return
        if method == "GET" and action and action.startswith("assets/"):
            raw, mime = self.app.store.asset(project_id, action[7:])
            self.respond(raw, mime)
            return
        if method == "GET" and action == "preview":
            self.respond(self.app.html(project_id), "text/html; charset=utf-8")
            return
        if method == "GET" and action == "export.html":
            project, _ = self.app.store.read(project_id)
            self.respond(self.app.html(project_id, inline=True), "text/html; charset=utf-8",
                         filename=f"fitness-{project['config']['year']}.html")
            return
        if method == "GET" and action == "export.pdf":
            if not self.app.pdf_lock.acquire(blocking=False):
                raise ValidationError("已有 PDF 正在导出，请稍后再试")
            try:
                project, _ = self.app.store.read(project_id)
                raw = pdf(self.app.html(project_id, inline=True))
            finally:
                self.app.pdf_lock.release()
            self.respond(raw, "application/pdf", filename=f"fitness-{project['config']['year']}.pdf")
            return
        if method == "POST" and action == "ai-draft":
            self.body()
            self.json({"draft": self.app.provider.draft(self.app.state(project_id)["view"])})
            return
        self.json({"error": "接口或请求方法不存在"}, 404)

    do_GET = dispatch
    do_POST = dispatch
    do_PUT = dispatch


def make_server(port, data_dir, workspace_db=WORKSPACE_DB):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.app = Application(data_dir, workspace_db)
    return server


def main():
    parser = argparse.ArgumentParser(description="本地健身年度总结生成器")
    parser.add_argument("--port", type=int, default=5051)
    parser.add_argument("--data-dir", type=Path, default=HERE / "local_data")
    args = parser.parse_args()
    try:
        server = make_server(args.port, args.data_dir)
    except OSError as exc:
        parser.exit(1, f"无法启动：{exc}。可用 --port 指定其他端口。\n")
    print(f"健身年度总结：http://127.0.0.1:{args.port}\n项目保存于 {args.data_dir.resolve()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
