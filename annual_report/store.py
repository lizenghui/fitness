"""Project storage: atomic JSON snapshots and immutable source/media copies."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import uuid
from .model import ValidationError, default_config, import_sqlite, normalize, validate_config


def write_json(path, value):
    fd, name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def decode_upload(value, limit):
    if not isinstance(value, str) or len(value) > (limit * 4 // 3 + 8):
        raise ValidationError("上传文件过大或格式无效")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, base64.binascii.Error):
        raise ValidationError("文件编码无效")
    if not raw or len(raw) > limit:
        raise ValidationError("上传文件为空或超过大小限制")
    return raw


def image_type(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp", "image/webp"
    raise ValidationError("照片仅支持 JPEG、PNG、WebP")


class Store:
    def __init__(self, root, template_ids):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.template_ids = set(template_ids)
        self.lock = threading.RLock()

    def path(self, project_id):
        if not re.fullmatch(r"[a-f0-9]{32}", project_id):
            raise ValidationError("项目 ID 无效")
        p = self.root / project_id
        if not (p / "project.json").is_file():
            raise FileNotFoundError("项目不存在")
        return p

    def read(self, project_id):
        with self.lock:
            p = self.path(project_id)
            return json.loads((p / "project.json").read_text(encoding="utf-8")), json.loads((p / "dataset.json").read_text(encoding="utf-8"))

    def list(self):
        with self.lock:
            projects = []
            for file in self.root.glob("*/project.json"):
                p = json.loads(file.read_text(encoding="utf-8"))
                projects.append(dict(id=p["id"], title=p["config"]["title"], year=p["config"]["year"], updated=p["updated"], source=p["source"]))
            return sorted(projects, key=lambda p: p["updated"], reverse=True)

    @staticmethod
    def now():
        import datetime
        return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")

    def create(self, raw, filename):
        filename = Path(filename).name
        suffix = Path(filename).suffix.lower()
        if suffix not in (".json", ".sqlite", ".sqlite3", ".db"):
            raise ValidationError("请导入 JSON 或 SQLite 文件")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / ("source" + suffix)
            source.write_bytes(raw)
            if suffix == ".json":
                try:
                    dataset = normalize(json.loads(raw.decode("utf-8-sig")))
                except (UnicodeError, json.JSONDecodeError) as exc:
                    raise ValidationError(f"JSON 文件无效：{exc}")
            else:
                dataset = import_sqlite(source)
        project_id = uuid.uuid4().hex
        p = self.root / project_id
        with self.lock:
            p.mkdir()
            (p / "assets").mkdir()
            (p / ("source" + suffix)).write_bytes(raw)
            config = default_config(dataset)
            if "dark" not in self.template_ids:
                config["template_id"] = sorted(self.template_ids)[0]
            project = dict(schema_version=1, id=project_id, source=filename, revision=0, updated=self.now(), config=config)
            write_json(p / "dataset.json", dataset)
            write_json(p / "project.json", project)
        return project_id

    def save(self, project_id, config, revision):
        with self.lock:
            p = self.path(project_id)
            current, _ = self.read(project_id)
            if revision != current["revision"]:
                raise ConflictError("项目已在其他页面修改，请重新打开项目后再编辑")
            assets = {f.name for f in (p / "assets").iterdir()}
            config = validate_config(config, self.template_ids, assets)
            current.update(config=config, revision=current["revision"] + 1, updated=self.now())
            write_json(p / "project.json", current)
            return current

    def upload_photo(self, project_id, raw):
        extension, mime = image_type(raw)
        asset_id = hashlib.sha256(raw).hexdigest() + "." + extension
        with self.lock:
            path = self.path(project_id) / "assets" / asset_id
            if not path.exists():
                path.write_bytes(raw)
        return dict(asset_id=asset_id, mime=mime, date="", caption="", x=50, y=50)

    def asset(self, project_id, asset_id):
        if not re.fullmatch(r"[a-f0-9]{64}\.(png|jpg|webp)", asset_id):
            raise ValidationError("照片 ID 无效")
        p = self.path(project_id) / "assets" / asset_id
        raw = p.read_bytes()
        _, mime = image_type(raw)
        return raw, mime

    def image_url(self, project_id, asset_id, inline=False):
        if not inline:
            return f"/api/projects/{project_id}/assets/{asset_id}"
        raw, mime = self.asset(project_id, asset_id)
        return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


class ConflictError(ValueError):
    pass
