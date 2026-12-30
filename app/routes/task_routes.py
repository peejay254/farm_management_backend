"""Tasks, the farm activity calendar and in-app notifications."""
from datetime import date, timedelta

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import (farm_permissions, farm_role_name, require_entity_permission, require_farm_permission, requested_farm_scope, role_id_by_name, user_farm_roles)
from app.services.audit_service import log_audit
from app.services.notification_service import notify_users
from app.utils.lookups import vfail
from app.utils.responses import BadRequest, Conflict, Forbidden, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("tasks", __name__, url_prefix="/api/v1")
PRIORITY = ["LOW", "MEDIUM", "HIGH", "URGENT"]
TSTATUS = ["PENDING", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
EVENT_TYPES = ["PLANTING", "FERTILIZER_APPLICATION", "SPRAYING", "IRRIGATION", "SCOUTING", "WEEDING", "PRUNING", "EXPECTED_HARVEST", "TASK", "OTHER"]
MANUAL_TYPES = [t for t in EVENT_TYPES if t not in ("PLANTING", "EXPECTED_HARVEST", "TASK")]


# ====================================================================== tasks
_TASK_SELECT = ("SELECT t.task_id, t.farm_id, f.farm_name, t.block_id, b.block_name, t.cycle_id, c.cycle_name, t.title, t.description, t.assigned_to, a.full_name AS assigned_to_name, "
                "t.assigned_by, m.full_name AS assigned_by_name, t.due_date, t.priority, t.status, (t.status IN ('PENDING','IN_PROGRESS') AND t.due_date < CURDATE()) AS overdue, "
                "t.completed_at, t.completion_notes, t.created_at, t.updated_at FROM tasks t JOIN farms f ON f.farm_id = t.farm_id JOIN users a ON a.user_id = t.assigned_to "
                "JOIN users m ON m.user_id = t.assigned_by LEFT JOIN farm_blocks b ON b.block_id = t.block_id LEFT JOIN production_cycles c ON c.cycle_id = t.cycle_id ")


def _task(tid):
    t = fetch_one(_TASK_SELECT + "WHERE t.task_id = %s AND t.deleted_at IS NULL", (tid,))
    if not t:
        raise NotFound("Task not found")
    t["overdue"] = bool(t["overdue"])
    return t


def _check_assignee(farm_id, user_id):
    """The assignee must be an active user working on this farm (or its owner)."""
    ok = fetch_one("SELECT 1 AS x FROM users u WHERE u.user_id = %s AND u.account_status = 'ACTIVE' AND u.deleted_at IS NULL AND (u.user_id = (SELECT owner_user_id FROM farms WHERE farm_id = %s) "
                   "OR u.user_id IN (SELECT user_id FROM farm_users WHERE farm_id = %s AND status = 'ACTIVE'))", (user_id, farm_id, farm_id))
    if not ok:
        vfail("assigned_to", "The assignee must be an active user of this farm")


def _check_refs(farm_id, d):
    if d.get("block_id") and not fetch_one("SELECT 1 AS x FROM farm_blocks WHERE block_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["block_id"], farm_id)):
        vfail("block_id", "Block not found on this farm")
    if d.get("cycle_id") and not fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["cycle_id"], farm_id)):
        vfail("cycle_id", "Cycle not found on this farm")


def _sync_task_event(task):
    """Every task shows on the calendar (event_type TASK, linked by task_id)."""
    ev = fetch_one("SELECT event_id FROM calendar_events WHERE task_id = %s AND deleted_at IS NULL", (task["task_id"],))
    status = {"PENDING": "SCHEDULED", "IN_PROGRESS": "SCHEDULED", "COMPLETED": "COMPLETED", "CANCELLED": "CANCELLED"}[task["status"]]
    if ev:
        execute("UPDATE calendar_events SET scheduled_date = %s, title = %s, status = %s, block_id = %s, cycle_id = %s, completed_at = CASE WHEN %s = 'COMPLETED' THEN NOW() ELSE NULL END WHERE event_id = %s",
                (task["due_date"], task["title"][:180], status, task["block_id"], task["cycle_id"], status, ev["event_id"]))
    else:
        execute("INSERT INTO calendar_events (event_id, farm_id, block_id, cycle_id, event_type, title, description, scheduled_date, status, task_id, created_by) VALUES (%s,%s,%s,%s,'TASK',%s,%s,%s,%s,%s,%s)",
                (new_uuid(), task["farm_id"], task["block_id"], task["cycle_id"], task["title"][:180], task.get("description"), task["due_date"], status, task["task_id"], task["assigned_by"]))


TASK_SCHEMA = {"farm_id": {"type": "uuid", "required": True}, "title": {"type": "str", "required": True, "max": 180}, "description": {"type": "str", "max": 5000},
               "assigned_to": {"type": "uuid", "required": True}, "block_id": {"type": "uuid"}, "cycle_id": {"type": "uuid"}, "due_date": {"type": "date", "required": True},
               "priority": {"type": "enum", "choices": PRIORITY}}


@bp.post("/tasks")
@jwt_required
def create_task():
    """POST /api/v1/tasks (OWNER, ADMIN)  farm_id, title, assigned_to, due_date required; description, block_id, cycle_id, priority (default MEDIUM).
    The assignee is notified and the task appears on the farm calendar."""
    d = validate(get_json_body(), TASK_SCHEMA)
    require_farm_permission(d["farm_id"], "tasks.manage")
    if d["due_date"] < nairobi_today():
        vfail("due_date", "Cannot be in the past")
    _check_assignee(d["farm_id"], d["assigned_to"])
    _check_refs(d["farm_id"], d)
    tid = new_uuid()
    with transaction():
        execute("INSERT INTO tasks (task_id, farm_id, block_id, cycle_id, title, description, assigned_to, assigned_by, due_date, priority) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (tid, d["farm_id"], d.get("block_id"), d.get("cycle_id"), d["title"], d.get("description"), d["assigned_to"], g.current_user["user_id"], d["due_date"], d.get("priority", "MEDIUM")))
        _sync_task_event({"task_id": tid, "farm_id": d["farm_id"], "block_id": d.get("block_id"), "cycle_id": d.get("cycle_id"), "title": d["title"], "description": d.get("description"),
                          "due_date": d["due_date"], "status": "PENDING", "assigned_by": g.current_user["user_id"]})
        if d["assigned_to"] != g.current_user["user_id"]:
            notify_users([d["assigned_to"]], d["farm_id"], "TASK_ASSIGNED", f"New task: {d['title']}"[:180], f"Due {d['due_date']}. Assigned by {g.current_user['full_name']}.",
                         "HIGH" if d.get("priority") in ("HIGH", "URGENT") else "NORMAL", "task", tid)
        log_audit("CREATE", "tasks", tid, new=d, farm_id=d["farm_id"])
    return created(_task(tid), "Task created successfully")


@bp.get("/tasks")
@jwt_required
def list_tasks():
    """GET /api/v1/tasks?farm_id=&status=&priority=&assigned_to=&cycle_id=&due_from=&due_to=&overdue=true&q=
    Managers (OWNER, ADMIN) see every task of their farms; everyone else sees only the tasks assigned to them."""
    ids = requested_farm_scope("tasks.view")
    marks, fids = in_clause(ids)
    where, params = [f"t.farm_id IN ({marks})", "t.deleted_at IS NULL"], list(fids)
    managers = [f for f in ids if "tasks.manage" in farm_permissions(f)]
    if managers:
        mm, mids = in_clause(managers)
        where.append(f"(t.farm_id IN ({mm}) OR t.assigned_to = %s)"); params += list(mids) + [g.current_user["user_id"]]
    else:
        where.append("t.assigned_to = %s"); params.append(g.current_user["user_id"])
    if request.args.get("status"):
        where.append("t.status = %s"); params.append(parse_enum_arg("status", TSTATUS))
    if request.args.get("priority"):
        where.append("t.priority = %s"); params.append(parse_enum_arg("priority", PRIORITY))
    for arg, col in (("assigned_to", "t.assigned_to"), ("cycle_id", "t.cycle_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if parse_date_arg("due_from"):
        where.append("t.due_date >= %s"); params.append(parse_date_arg("due_from"))
    if parse_date_arg("due_to"):
        where.append("t.due_date <= %s"); params.append(parse_date_arg("due_to"))
    if request.args.get("overdue", "").lower() == "true":
        where.append("t.status IN ('PENDING','IN_PROGRESS') AND t.due_date < CURDATE()")
    if request.args.get("q"):
        where.append("t.title LIKE %s"); params.append(like_pattern(request.args["q"][:100]))
    items, meta = paginate(_TASK_SELECT + "WHERE " + " AND ".join(where), params, {"due_date": "t.due_date", "priority": "FIELD(t.priority,'LOW','MEDIUM','HIGH','URGENT')", "status": "t.status", "created_at": "t.created_at"},
                           "due_date", "t.task_id")
    for t in items:
        t["overdue"] = bool(t["overdue"])
    return success(items, "Tasks retrieved", meta=meta)


def _task_access(tid, need_manage=False):
    farm_id = require_entity_permission("task", tid, "tasks.view")
    t = fetch_one("SELECT * FROM tasks WHERE task_id = %s AND deleted_at IS NULL", (tid,))
    manager = "tasks.manage" in farm_permissions(farm_id)
    if need_manage and not manager:
        raise Forbidden("Only a farm owner or admin can change this task")
    if not manager and t["assigned_to"] != g.current_user["user_id"]:
        raise Forbidden("This task is not assigned to you")
    return farm_id, t, manager


@bp.get("/tasks/<task_id>")
@jwt_required
def get_task(task_id):
    """GET /api/v1/tasks/{task_id}"""
    tid = validate_uuid_arg(task_id, "task_id")
    _task_access(tid)
    return success(_task(tid), "Task retrieved")


@bp.put("/tasks/<task_id>")
@jwt_required
def update_task(task_id):
    """PUT /api/v1/tasks/{task_id} (OWNER, ADMIN) - title, description, assignee, block, cycle, due date, priority."""
    tid = validate_uuid_arg(task_id, "task_id")
    farm_id, old, _ = _task_access(tid, need_manage=True)
    d = validate(get_json_body(), {k: v for k, v in TASK_SCHEMA.items() if k != "farm_id"}, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    if old["status"] in ("COMPLETED", "CANCELLED"):
        raise Conflict(f"A {old['status'].lower()} task cannot be edited")
    if "assigned_to" in d:
        _check_assignee(farm_id, d["assigned_to"])
    if "due_date" in d and d["due_date"] < nairobi_today() and d["due_date"] != old["due_date"]:
        vfail("due_date", "Cannot be moved into the past")
    _check_refs(farm_id, {"block_id": d.get("block_id"), "cycle_id": d.get("cycle_id")})
    with transaction():
        execute("UPDATE tasks SET " + ", ".join(f"{k} = %s" for k in d) + " WHERE task_id = %s", list(d.values()) + [tid])
        t = fetch_one("SELECT * FROM tasks WHERE task_id = %s", (tid,))
        _sync_task_event(t)
        if "assigned_to" in d and d["assigned_to"] != old["assigned_to"] and d["assigned_to"] != g.current_user["user_id"]:
            notify_users([d["assigned_to"]], farm_id, "TASK_ASSIGNED", f"Task assigned to you: {t['title']}"[:180], f"Due {t['due_date']}.", "NORMAL", "task", tid)
        log_audit("UPDATE", "tasks", tid, previous={k: old[k] for k in d}, new=d, farm_id=farm_id)
    return success(_task(tid), "Task updated")


@bp.patch("/tasks/<task_id>/status")
@jwt_required
def task_status(task_id):
    """PATCH /api/v1/tasks/{task_id}/status {"status": "IN_PROGRESS|COMPLETED|CANCELLED", "completion_notes"?}
    The assignee may start or complete their own task; only a manager may cancel or re-open one. The calendar entry follows."""
    tid = validate_uuid_arg(task_id, "task_id")
    farm_id, old, manager = _task_access(tid)
    d = validate(get_json_body(), {"status": {"type": "enum", "required": True, "choices": ["PENDING", "IN_PROGRESS", "COMPLETED", "CANCELLED"]}, "completion_notes": {"type": "str", "max": 5000}})
    new = d["status"]
    allowed = {"PENDING": {"IN_PROGRESS", "COMPLETED", "CANCELLED"}, "IN_PROGRESS": {"COMPLETED", "CANCELLED", "PENDING"}, "COMPLETED": {"PENDING"}, "CANCELLED": {"PENDING"}}
    if new not in allowed[old["status"]]:
        raise Conflict(f"A task cannot move from {old['status']} to {new}")
    if not manager and new in ("CANCELLED", "PENDING"):
        raise Forbidden("Only a farm owner or admin can cancel or re-open a task")
    with transaction():
        execute("UPDATE tasks SET status = %s, completion_notes = COALESCE(%s, completion_notes), completed_at = CASE WHEN %s = 'COMPLETED' THEN NOW() ELSE NULL END WHERE task_id = %s",
                (new, d.get("completion_notes"), new, tid))
        t = fetch_one("SELECT * FROM tasks WHERE task_id = %s", (tid,))
        _sync_task_event(t)
        if new == "COMPLETED" and old["assigned_by"] != g.current_user["user_id"]:
            notify_users([old["assigned_by"]], farm_id, "PRODUCTION_UPDATE", f"Task completed: {t['title']}"[:180], d.get("completion_notes") or "The task was marked completed.", "NORMAL", "task", tid)
        log_audit("STATUS_CHANGE", "tasks", tid, previous={"status": old["status"]}, new={"status": new, "completion_notes": d.get("completion_notes")}, farm_id=farm_id)
    return success(_task(tid), f"Task marked {new}")


@bp.delete("/tasks/<task_id>")
@jwt_required
def delete_task(task_id):
    """DELETE /api/v1/tasks/{task_id} (OWNER, ADMIN) - soft delete; its calendar entry is removed."""
    tid = validate_uuid_arg(task_id, "task_id")
    farm_id, old, _ = _task_access(tid, need_manage=True)
    with transaction():
        soft_delete("tasks", "task_id", tid, has_deleted_by=False)
        execute("UPDATE calendar_events SET deleted_at = NOW() WHERE task_id = %s AND deleted_at IS NULL", (tid,))
        log_audit("DELETE", "tasks", tid, previous={"title": old["title"]}, farm_id=farm_id)
    return success(None, "Task deleted")


# ====================================================================== calendar
_EV_SELECT = ("SELECT e.event_id, e.farm_id, f.farm_name, e.block_id, b.block_name, e.cycle_id, c.cycle_name, e.event_type, e.title, e.description, e.scheduled_date, e.status, "
              "(e.status = 'SCHEDULED' AND e.scheduled_date < CURDATE()) AS overdue, DATEDIFF(e.scheduled_date, CURDATE()) AS days_until, e.completed_at, e.production_record_id, e.task_id, "
              "e.auto_generated, e.created_at FROM calendar_events e JOIN farms f ON f.farm_id = e.farm_id LEFT JOIN farm_blocks b ON b.block_id = e.block_id "
              "LEFT JOIN production_cycles c ON c.cycle_id = e.cycle_id ")


def _event(eid):
    e = fetch_one(_EV_SELECT + "WHERE e.event_id = %s AND e.deleted_at IS NULL", (eid,))
    if not e:
        raise NotFound("Calendar event not found")
    e["overdue"] = bool(e["overdue"])
    return e


def _cal_list(extra, extra_params, default_sort_dir="asc"):
    marks, ids = in_clause(requested_farm_scope("calendar.view"))
    where, params = [f"e.farm_id IN ({marks})", "e.deleted_at IS NULL"] + extra, list(ids) + extra_params
    for arg, col in (("cycle_id", "e.cycle_id"), ("block_id", "e.block_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("type"):
        where.append("e.event_type = %s"); params.append(parse_enum_arg("type", EVENT_TYPES))
    items, meta = paginate(_EV_SELECT + "WHERE " + " AND ".join(where), params, {"scheduled_date": "e.scheduled_date", "event_type": "e.event_type"}, "scheduled_date", "e.event_id", default_dir=default_sort_dir)
    for e in items:
        e["overdue"] = bool(e["overdue"])
    return items, meta


@bp.get("/calendar")
@jwt_required
def calendar():
    """GET /api/v1/calendar?farm_id=&date_from=&date_to=&type=&status=&cycle_id=&block_id=  (default window: this month; max 366 days)"""
    today = nairobi_today()
    d_from = parse_date_arg("date_from") or today.replace(day=1)
    d_to = parse_date_arg("date_to") or (d_from + timedelta(days=30))
    if d_to < d_from or (d_to - d_from).days > 366:
        raise BadRequest("Invalid date range (maximum 366 days)")
    extra, ep = ["e.scheduled_date BETWEEN %s AND %s"], [d_from, d_to]
    if request.args.get("status"):
        extra.append("e.status = %s"); ep.append(parse_enum_arg("status", ["SCHEDULED", "COMPLETED", "SKIPPED", "CANCELLED"]))
    items, meta = _cal_list(extra, ep)
    meta["window"] = {"date_from": d_from, "date_to": d_to}
    return success(items, "Calendar retrieved", meta=meta)


@bp.get("/calendar/upcoming")
@jwt_required
def calendar_upcoming():
    """GET /api/v1/calendar/upcoming?days=14&farm_id=&type= -> SCHEDULED activities from today to today+days (planting, fertiliser, spraying, irrigation, scouting, expected harvest, tasks)"""
    try:
        days = int(request.args.get("days", 14))
    except ValueError:
        raise BadRequest("days must be an integer")
    if not 1 <= days <= 366:
        raise BadRequest("days must be between 1 and 366")
    items, meta = _cal_list(["e.status = 'SCHEDULED'", "e.scheduled_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL %s DAY)"], [days])
    meta["within_days"] = days
    return success(items, "Upcoming activities retrieved", meta=meta)


@bp.get("/calendar/overdue")
@jwt_required
def calendar_overdue():
    """GET /api/v1/calendar/overdue?farm_id= -> SCHEDULED activities whose date has passed (oldest first)"""
    items, meta = _cal_list(["e.status = 'SCHEDULED'", "e.scheduled_date < CURDATE()"], [])
    return success(items, "Overdue activities retrieved", meta=meta)


EVENT_SCHEMA = {"farm_id": {"type": "uuid", "required": True}, "event_type": {"type": "enum", "required": True, "choices": MANUAL_TYPES}, "title": {"type": "str", "required": True, "max": 180},
                "description": {"type": "str", "max": 5000}, "scheduled_date": {"type": "date", "required": True}, "block_id": {"type": "uuid"}, "cycle_id": {"type": "uuid"}}


@bp.post("/calendar/events")
@jwt_required
def create_event():
    """POST /api/v1/calendar/events (OWNER, ADMIN, AGRONOMIST) - schedule a FERTILIZER_APPLICATION, SPRAYING, IRRIGATION, SCOUTING, WEEDING, PRUNING or OTHER activity.
    Planting and expected-harvest dates are created automatically with the cycle; tasks appear automatically."""
    d = validate(get_json_body(), EVENT_SCHEMA)
    require_farm_permission(d["farm_id"], "calendar.manage")
    _check_refs(d["farm_id"], d)
    eid = new_uuid()
    with transaction():
        execute("INSERT INTO calendar_events (event_id, farm_id, block_id, cycle_id, event_type, title, description, scheduled_date, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (eid, d["farm_id"], d.get("block_id"), d.get("cycle_id"), d["event_type"], d["title"], d.get("description"), d["scheduled_date"], g.current_user["user_id"]))
        log_audit("CREATE", "calendar_events", eid, new=d, farm_id=d["farm_id"])
    return created(_event(eid), "Event scheduled")


@bp.put("/calendar/events/<event_id>")
@jwt_required
def update_event(event_id):
    """PUT /api/v1/calendar/events/{id} - reschedule or edit a manual event (auto-generated and task events are changed through their cycle / task)."""
    eid = validate_uuid_arg(event_id, "event_id")
    farm_id = require_entity_permission("calendar_event", eid, "calendar.manage")
    d = validate(get_json_body(), {k: v for k, v in EVENT_SCHEMA.items() if k != "farm_id"}, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    old = fetch_one("SELECT * FROM calendar_events WHERE event_id = %s AND deleted_at IS NULL", (eid,))
    if old["auto_generated"] or old["task_id"]:
        raise Conflict("This event is managed through its production cycle or task")
    _check_refs(farm_id, d)
    with transaction():
        execute("UPDATE calendar_events SET " + ", ".join(f"{k} = %s" for k in d) + " WHERE event_id = %s", list(d.values()) + [eid])
        log_audit("UPDATE", "calendar_events", eid, previous={k: old[k] for k in d}, new=d, farm_id=farm_id)
    return success(_event(eid), "Event updated")


@bp.patch("/calendar/events/<event_id>/status")
@jwt_required
def event_status(event_id):
    """PATCH /api/v1/calendar/events/{id}/status {"status": "COMPLETED|SKIPPED|CANCELLED|SCHEDULED", "production_record_id"?} - link the production record that fulfilled the activity."""
    eid = validate_uuid_arg(event_id, "event_id")
    farm_id = require_entity_permission("calendar_event", eid, "calendar.manage")
    d = validate(get_json_body(), {"status": {"type": "enum", "required": True, "choices": ["SCHEDULED", "COMPLETED", "SKIPPED", "CANCELLED"]}, "production_record_id": {"type": "uuid"}})
    old = fetch_one("SELECT * FROM calendar_events WHERE event_id = %s AND deleted_at IS NULL", (eid,))
    if old["task_id"]:
        raise Conflict("Update the task instead: the calendar follows it")
    if d.get("production_record_id") and not fetch_one("SELECT 1 AS x FROM production_records WHERE record_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["production_record_id"], farm_id)):
        vfail("production_record_id", "Production record not found on this farm")
    with transaction():
        execute("UPDATE calendar_events SET status = %s, completed_at = CASE WHEN %s = 'COMPLETED' THEN NOW() ELSE NULL END, production_record_id = COALESCE(%s, production_record_id) WHERE event_id = %s",
                (d["status"], d["status"], d.get("production_record_id"), eid))
        log_audit("STATUS_CHANGE", "calendar_events", eid, previous={"status": old["status"]}, new=d, farm_id=farm_id)
    return success(_event(eid), f"Event marked {d['status']}")


@bp.delete("/calendar/events/<event_id>")
@jwt_required
def delete_event(event_id):
    """DELETE /api/v1/calendar/events/{id} - manual events only (soft delete)."""
    eid = validate_uuid_arg(event_id, "event_id")
    farm_id = require_entity_permission("calendar_event", eid, "calendar.manage")
    old = fetch_one("SELECT * FROM calendar_events WHERE event_id = %s AND deleted_at IS NULL", (eid,))
    if old["auto_generated"] or old["task_id"]:
        raise Conflict("This event is managed through its production cycle or task")
    with transaction():
        soft_delete("calendar_events", "event_id", eid, has_deleted_by=False)
        log_audit("DELETE", "calendar_events", eid, previous={"title": old["title"]}, farm_id=farm_id)
    return success(None, "Event deleted")


# ====================================================================== notifications (always the caller's own)
NTYPES = ["LOW_STOCK", "EXPIRING_INPUT", "WEATHER_ALERT", "PRODUCTION_UPDATE", "PENDING_APPROVAL", "HARVEST_REMINDER", "PEST_DISEASE_ALERT", "TASK_ASSIGNED", "TASK_OVERDUE", "SYSTEM"]


@bp.get("/notifications")
@jwt_required
def list_notifications():
    """GET /api/v1/notifications?is_read=true|false&type=&farm_id=&page=&per_page= - the signed-in user's notifications, newest first"""
    where, params = ["n.user_id = %s"], [g.current_user["user_id"]]
    if request.args.get("is_read"):
        v = request.args["is_read"].lower()
        if v not in ("true", "false"):
            raise BadRequest("is_read must be true or false")
        where.append("n.is_read = %s"); params.append(1 if v == "true" else 0)
    if request.args.get("type"):
        where.append("n.notification_type = %s"); params.append(parse_enum_arg("type", NTYPES))
    if request.args.get("farm_id"):
        where.append("n.farm_id = %s"); params.append(validate_uuid_arg(request.args["farm_id"], "farm_id"))
    sql = ("SELECT n.notification_id, n.farm_id, n.notification_type, n.title, n.message, n.priority, n.related_entity, n.related_id, n.is_read, n.read_at, n.created_at "
           "FROM notifications n WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"created_at": "n.created_at", "priority": "FIELD(n.priority,'LOW','NORMAL','HIGH','URGENT')"}, "created_at", "n.notification_id", default_dir="desc")
    for n in items:
        n["is_read"] = bool(n["is_read"])
    meta["unread"] = fetch_one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = %s AND is_read = 0", (g.current_user["user_id"],))["n"]
    return success(items, "Notifications retrieved", meta=meta)


@bp.get("/notifications/unread-count")
@jwt_required
def unread_count():
    """GET /api/v1/notifications/unread-count -> {"unread": n, "high_priority": n} (for the header badge)"""
    r = fetch_one("SELECT COUNT(*) AS unread, COALESCE(SUM(priority IN ('HIGH','URGENT')),0) AS high FROM notifications WHERE user_id = %s AND is_read = 0", (g.current_user["user_id"],))
    return success({"unread": r["unread"], "high_priority": int(r["high"])}, "Unread count retrieved")


@bp.patch("/notifications/<notification_id>/read")
@jwt_required
def mark_read(notification_id):
    """PATCH /api/v1/notifications/{id}/read"""
    nid = validate_uuid_arg(notification_id, "notification_id")
    if not fetch_one("SELECT 1 AS x FROM notifications WHERE notification_id = %s AND user_id = %s", (nid, g.current_user["user_id"])):
        raise NotFound("Notification not found")
    execute("UPDATE notifications SET is_read = 1, read_at = COALESCE(read_at, NOW()) WHERE notification_id = %s", (nid,))
    return success(None, "Notification marked as read")


@bp.post("/notifications/read-all")
@jwt_required
def mark_all_read():
    """POST /api/v1/notifications/read-all"""
    n = execute("UPDATE notifications SET is_read = 1, read_at = NOW() WHERE user_id = %s AND is_read = 0", (g.current_user["user_id"],))
    return success({"marked": n}, "All notifications marked as read")
