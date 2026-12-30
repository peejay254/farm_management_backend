"""Secure file uploads: allow-list by extension AND content signature, size limit, unique server-side names.
Files go to the configurable UPLOAD_FOLDER; only paths + metadata are stored in MySQL (table file_attachments)."""
import os
import hashlib
import uuid
from datetime import date

from flask import current_app
from werkzeug.utils import secure_filename

from app.database.db_helpers import insert_row, new_uuid
from app.utils.responses import ValidationError
from app.utils.timeutil import today as nairobi_today

# detected type -> (mime, canonical extension)
_TYPES = {"jpeg": ("image/jpeg", "jpg"), "png": ("image/png", "png"), "webp": ("image/webp", "webp"), "pdf": ("application/pdf", "pdf")}
_EXT_TO_TYPE = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp", "pdf": "pdf"}


def _sniff(head):
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"%PDF-"):
        return "pdf"
    return None


def save_upload(file_storage, subfolder="general", allowed=("jpeg", "png", "webp")):
    """Validate and store one uploaded file. Returns a metadata dict (no absolute paths)."""
    cfg = current_app.config
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise ValidationError("No file was uploaded", [{"field": "file", "message": "A file is required"}])
    original = secure_filename(file_storage.filename) or "upload"
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in cfg["ALLOWED_UPLOAD_EXT"] or _EXT_TO_TYPE.get(ext) not in allowed:
        raise ValidationError("File type not allowed", [{"field": "file", "message": "Allowed: " + ", ".join(sorted(allowed))}])
    max_bytes = cfg["MAX_UPLOAD_MB"] * 1024 * 1024
    data = file_storage.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValidationError("File is too large", [{"field": "file", "message": f"Maximum size is {cfg['MAX_UPLOAD_MB']} MB"}])
    if not data:
        raise ValidationError("File is empty", [{"field": "file", "message": "The file has no content"}])
    detected = _sniff(data[:16])
    if detected is None or detected not in allowed or _EXT_TO_TYPE[ext] != detected:
        raise ValidationError("File content does not match its type", [{"field": "file", "message": "The file is not a valid " + ext.upper()}])
    mime, canonical = _TYPES[detected]
    stored = f"{uuid.uuid4().hex}.{canonical}"                       # extension comes from the detected type, never the client
    rel_dir = os.path.join(subfolder, nairobi_today().strftime("%Y/%m"))
    abs_dir = os.path.join(cfg["UPLOAD_FOLDER"], rel_dir)
    os.makedirs(abs_dir, exist_ok=True)
    rel_path = os.path.join(rel_dir, stored).replace(os.sep, "/")
    with open(os.path.join(cfg["UPLOAD_FOLDER"], rel_dir, stored), "wb") as fh:
        fh.write(data)
    return {"stored_name": stored, "original_name": original[:255], "file_path": rel_path, "mime_type": mime,
            "size_bytes": len(data), "checksum_sha256": hashlib.sha256(data).hexdigest()}


def register_file(meta, entity_type, entity_id, uploaded_by, farm_id=None, category="PHOTO"):
    """Record upload metadata in file_attachments. Call inside the same transaction as the parent record."""
    row = {"file_id": new_uuid(), "farm_id": farm_id, "entity_type": entity_type, "entity_id": entity_id, "file_category": category,
           "uploaded_by": uploaded_by, **meta}
    insert_row("file_attachments", row)
    return row


def safe_path(relative_path):
    """Resolve a stored relative path inside UPLOAD_FOLDER; refuses path traversal."""
    base = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    full = os.path.realpath(os.path.join(base, relative_path))
    if os.path.commonpath([base, full]) != base:
        raise ValidationError("Invalid file path")
    return full
