"""Secure file attachments (photos of crops, pests, diseases, scouting, harvests, expense receipts).
One endpoint family for every entity; each entity type declares who may attach files and which column holds its primary photo.
Files live in UPLOAD_FOLDER (never in MySQL); the database stores the path + metadata (table file_attachments)."""
import mimetypes
from flask import Blueprint, g, request, send_file

from app.database.db_helpers import execute, fetch_all, fetch_one, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_permissions, farm_role_name, has_system_permission, require_farm_permission
from app.services.audit_service import log_audit
from app.utils.file_uploads import register_file, safe_path, save_upload
from app.utils.lookups import vfail
from app.utils.responses import Forbidden, NotFound, created, success
from app.utils.validators import parse_enum_arg, validate_uuid_arg

bp = Blueprint("files", __name__, url_prefix="/api/v1/files")
IMG = ("jpeg", "png", "webp")
MAX_FILES_PER_ENTITY = 10

# entity_type -> how to find its farm, who may attach, which column keeps the primary photo, allowed content
ENTITY_RULES = {
    "CROP_STAGE_LOG": dict(farm_sql="SELECT c.farm_id FROM crop_stage_logs l JOIN production_cycles c ON c.cycle_id = l.cycle_id WHERE l.log_id = %s",
                           perms=("stage_logs.create",), photo=("crop_stage_logs", "log_id", "photograph"), allowed=IMG),
    "FIELD_OBSERVATION": dict(farm_sql="SELECT c.farm_id FROM field_observations o JOIN production_cycles c ON c.cycle_id = o.cycle_id WHERE o.observation_id = %s AND o.deleted_at IS NULL",
                              perms=("observations.create",), photo=("field_observations", "observation_id", "photograph"), allowed=IMG),
    "PRODUCTION_RECORD": dict(farm_sql="SELECT farm_id FROM production_records WHERE record_id = %s AND deleted_at IS NULL",
                              perms=("production.edit_own", "production.edit_any"), photo=None, allowed=IMG + ("pdf",)),
    "CROP": dict(farm_sql=None, system_perm="crops.manage", photo=("crops", "crop_id", "crop_image"), allowed=IMG, int_id=True),
    "PEST": dict(farm_sql=None, system_perm="advisory.manage", photo=("pests", "pest_id", "image"), allowed=IMG, int_id=True),
    "DISEASE": dict(farm_sql=None, system_perm="advisory.manage", photo=("diseases", "disease_id", "image"), allowed=IMG, int_id=True),
}


def register_entity_rule(name, rule):
    """Later modules (scouting, harvest, expenses) add their own rule here."""
    ENTITY_RULES[name] = rule


def _entity_type():
    name = (request.values.get("entity_type") or "").upper()
    if name not in ENTITY_RULES:
        vfail("entity_type", "Must be one of: " + ", ".join(sorted(ENTITY_RULES)))
    return name


def _entity_id(rule, raw):
    raw = (raw or "").strip()
    if rule.get("int_id"):
        if not raw.isdigit():
            vfail("entity_id", "Must be a numeric id")
        return str(int(raw))
    return validate_uuid_arg(raw, "entity_id")


def _resolve(name, entity_id):
    """Return farm_id (or None for farm-less entities) after checking the entity exists."""
    rule = ENTITY_RULES[name]
    if rule["farm_sql"] is None:
        if not fetch_one(f"SELECT 1 AS x FROM {rule['photo'][0]} WHERE {rule['photo'][1]} = %s", (entity_id,)):
            raise NotFound("Record not found")
        return None
    row = fetch_one(rule["farm_sql"], (entity_id,))
    if not row:
        raise NotFound("Record not found")
    return row["farm_id"]


@bp.post("")
@jwt_required
def upload_file():
    """POST /api/v1/files  multipart/form-data: entity_type, entity_id, file   (max MAX_UPLOAD_MB; jpg/png/webp, PDF for production records)
    entity_type: CROP_STAGE_LOG | FIELD_OBSERVATION | PRODUCTION_RECORD | CROP  (more are added by later modules)."""
    name = _entity_type()
    eid = (request.form.get("entity_id") or "").strip()
    rule = ENTITY_RULES[name]
    eid = _entity_id(rule, eid)
    farm_id = _resolve(name, eid)
    if farm_id is None:
        if not has_system_permission(rule["system_perm"]):
            raise Forbidden("You do not have permission to attach files to this record")
    else:
        require_farm_permission(farm_id, "farms.view")                      # must have access to the farm at all
        held = farm_permissions(farm_id)
        if not any(p in held for p in rule["perms"]):
            raise Forbidden("Your role is not permitted to attach files to this record")
        if name == "PRODUCTION_RECORD" and "production.edit_any" not in held:
            rec = fetch_one("SELECT recorded_by, approval_status FROM production_records WHERE record_id = %s", (eid,))
            if rec["recorded_by"] != g.current_user["user_id"] or rec["approval_status"] not in ("DRAFT", "REJECTED"):
                raise Forbidden("Files can only be added to your own draft or rejected records")
    if fetch_one("SELECT COUNT(*) AS n FROM file_attachments WHERE entity_type = %s AND entity_id = %s AND deleted_at IS NULL", (name, eid))["n"] >= MAX_FILES_PER_ENTITY:
        vfail("file", f"At most {MAX_FILES_PER_ENTITY} files per record")
    meta = save_upload(request.files.get("file"), name.lower(), allowed=rule["allowed"])
    with transaction():
        row = register_file(meta, name, eid, g.current_user["user_id"], farm_id=farm_id, category="DOCUMENT" if meta["mime_type"] == "application/pdf" else "PHOTO")
        if rule["photo"] and meta["mime_type"].startswith("image/"):
            t, pk, col = rule["photo"]
            execute(f"UPDATE {t} SET {col} = %s WHERE {pk} = %s AND {col} IS NULL", (meta["file_path"], eid))
        log_audit("CREATE", "file_attachments", row["file_id"], new={"entity_type": name, "entity_id": eid, "original_name": meta["original_name"], "size_bytes": meta["size_bytes"]}, farm_id=farm_id)
    return created({"file_id": row["file_id"], "entity_type": name, "entity_id": eid, "original_name": meta["original_name"], "mime_type": meta["mime_type"],
                    "size_bytes": meta["size_bytes"], "url": f"/api/v1/files/{row['file_id']}"}, "File uploaded")


@bp.get("")
@jwt_required
def list_files():
    """GET /api/v1/files?entity_type=&entity_id="""
    name = _entity_type()
    eid = _entity_id(ENTITY_RULES[name], request.args.get("entity_id", ""))
    farm_id = _resolve(name, eid)
    if farm_id:
        require_farm_permission(farm_id, "farms.view")
    rows = fetch_all("SELECT file_id, original_name, mime_type, size_bytes, file_category, uploaded_by, created_at FROM file_attachments "
                     "WHERE entity_type = %s AND entity_id = %s AND deleted_at IS NULL ORDER BY created_at", (name, eid))
    for r in rows:
        r["url"] = f"/api/v1/files/{r['file_id']}"
    return success(rows, "Files retrieved")


def _get_file(file_id):
    f = fetch_one("SELECT * FROM file_attachments WHERE file_id = %s AND deleted_at IS NULL", (validate_uuid_arg(file_id, "file_id"),))
    if not f:
        raise NotFound("File not found")
    return f


@bp.get("/<file_id>")
@jwt_required(allow_pending_password=False)
def download_file(file_id):
    """GET /api/v1/files/{file_id} -> the file itself (requires access to the farm the record belongs to)."""
    f = _get_file(file_id)
    if f["farm_id"]:
        require_farm_permission(f["farm_id"], "farms.view")
    elif f["uploaded_by"] != g.current_user["user_id"] and not (f["entity_type"] in ("CROP", "PEST", "DISEASE") and has_system_permission("pest_disease.view")):
        raise Forbidden("You do not have access to this file")
    resp = send_file(safe_path(f["file_path"]), mimetype=f["mime_type"] or mimetypes.guess_type(f["file_path"])[0], as_attachment=False, download_name=f["original_name"])
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


@bp.delete("/<file_id>")
@jwt_required
def delete_file(file_id):
    """DELETE /api/v1/files/{file_id} - the uploader, or the OWNER/ADMIN of the farm. The record keeps existing; the file is hidden (soft delete)."""
    f = _get_file(file_id)
    if f["uploaded_by"] != g.current_user["user_id"]:
        if not f["farm_id"] or farm_role_name(f["farm_id"]) not in ("OWNER", "ADMIN"):
            raise Forbidden("Only the uploader or a farm owner/admin can delete this file")
    with transaction():
        execute("UPDATE file_attachments SET deleted_at = NOW() WHERE file_id = %s", (f["file_id"],))
        rule = ENTITY_RULES.get(f["entity_type"])
        if rule and rule.get("photo"):
            t, pk, col = rule["photo"]
            execute(f"UPDATE {t} SET {col} = NULL WHERE {pk} = %s AND {col} = %s", (f["entity_id"], f["file_path"]))
        log_audit("DELETE", "file_attachments", f["file_id"], previous={"original_name": f["original_name"]}, farm_id=f["farm_id"])
    return success(None, "File deleted")
