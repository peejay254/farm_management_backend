"""Pest & disease knowledge base, stage-based crop advisories, scouting and treatments.

Four things are kept apart (see docs/DATABASE_DESIGN.md section 4):
  potential risks   = knowledge-base links crop(+stage) -> pest/disease. They NEVER say a pest is present.
  field findings    = scouting records with finding_status SUSPECTED (or NONE_OBSERVED for a clean round)
  confirmed         = scouting records with finding_status CONFIRMED (confirmer + time recorded)
  controls applied  = crop_treatments (with pre-harvest interval, enforced on harvests)
The starter content is general IPM guidance and carries no pesticide rates: dose, interval and PPE come from the PCPB-registered product label."""
from datetime import date

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_permissions, permission_required, require_entity_permission, require_farm_permission, requested_farm_scope
from app.services import crop_health_service as ch
from app.services.audit_service import log_audit
from app.services.notification_service import notify_farm_roles
from app.utils.formatting import fq
from app.utils.lookups import vfail
from app.utils.responses import BadRequest, Conflict, Forbidden, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("crop_health", __name__, url_prefix="/api/v1")
SAFETY_NOTE = ("Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, "
               "and rotate modes of action to delay resistance. These notes are general guidance, not a prescription.")
RISK = ["LOW", "MEDIUM", "HIGH"]
SEV = ["NONE", "LOW", "MODERATE", "HIGH", "SEVERE"]
FINDING_TYPES = ["PEST", "DISEASE", "NUTRIENT_DEFICIENCY", "WEED", "PHYSIOLOGICAL", "OTHER", "NONE_OBSERVED"]
FINDING_STATUS = ["SUSPECTED", "CONFIRMED", "RULED_OUT", "NONE_OBSERVED"]


def _crop(crop_id):
    c = fetch_one("SELECT crop_id, crop_name FROM crops WHERE crop_id = %s", (crop_id,))
    if not c:
        raise NotFound("Crop not found")
    return c


def _stage_field(crop_id, stage_id, field):
    """Like _stage but a 422 on a body/field (for create/update payloads)."""
    s = fetch_one("SELECT stage_id FROM crop_growth_stages WHERE stage_id = %s AND crop_id = %s", (stage_id, crop_id))
    if not s:
        vfail(field, "Growth stage does not belong to this crop")


def _stage(crop_id, stage_id):
    s = fetch_one("SELECT stage_id, stage_name, stage_order FROM crop_growth_stages WHERE stage_id = %s AND crop_id = %s", (stage_id, crop_id))
    if not s:
        raise NotFound("Growth stage not found for this crop")
    return s


# ====================================================================== knowledge base: pests & diseases
KINDS = {
    "pest": dict(table="pests", pk="pest_id", name="pest_name", link="crop_pests", link_fk="pest_id", extra=("scientific_name", "pest_type"), type_col="pest_type",
                 types=["INSECT", "MITE", "NEMATODE", "BIRD", "RODENT", "OTHER"], plural="pests"),
    "disease": dict(table="diseases", pk="disease_id", name="disease_name", link="crop_diseases", link_fk="disease_id", extra=("causal_organism", "pathogen_type"), type_col="pathogen_type",
                    types=["FUNGUS", "OOMYCETE", "BACTERIUM", "VIRUS", "NEMATODE", "PHYSIOLOGICAL", "OTHER"], plural="diseases"),
}
CONTENT = ("description", "symptoms", "favourable_conditions", "prevention_methods", "control_methods")


def _kb_schema(kind):
    k = KINDS[kind]
    sc = {k["name"]: {"type": "str", "required": True, "max": 120}, k["extra"][0]: {"type": "str", "max": 150},
          k["type_col"]: {"type": "enum", "choices": k["types"]}, "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE", "DRAFT"]}, "verified": {"type": "bool"}}
    for c in CONTENT:
        sc[c] = {"type": "str", "max": 20000}
    return sc


def _kb_list(kind):
    k = KINDS[kind]
    where, params = ["x.status = %s"], [parse_enum_arg("status", ["ACTIVE", "INACTIVE", "DRAFT"]) if request.args.get("status") else "ACTIVE"]
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append(f"(x.{k['name']} LIKE %s OR x.{k['extra'][0]} LIKE %s)"); params += [like, like]
    if request.args.get("type"):
        where.append(f"x.{k['type_col']} = %s"); params.append(parse_enum_arg("type", k["types"]))
    if request.args.get("crop_id"):
        try:
            where.append(f"EXISTS (SELECT 1 FROM {k['link']} l WHERE l.{k['link_fk']} = x.{k['pk']} AND l.crop_id = %s)"); params.append(int(request.args["crop_id"]))
        except ValueError:
            raise BadRequest("crop_id must be an integer")
    sql = (f"SELECT x.{k['pk']} AS id, x.{k['name']} AS name, x.{k['extra'][0]} AS {k['extra'][0]}, x.{k['type_col']} AS type, x.description, x.status, x.verified_at IS NOT NULL AS verified, "
           f"(SELECT GROUP_CONCAT(DISTINCT c.crop_name ORDER BY c.crop_name SEPARATOR ', ') FROM {k['link']} l JOIN crops c ON c.crop_id = l.crop_id WHERE l.{k['link_fk']} = x.{k['pk']}) AS crops "
           f"FROM {k['table']} x WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"name": f"x.{k['name']}", "type": f"x.{k['type_col']}", "updated_at": "x.updated_at"}, "name", f"x.{k['pk']}")
    for it in items:
        it["verified"] = bool(it["verified"])
    return items, meta


def _kb_get(kind, kid):
    k = KINDS[kind]
    row = fetch_one(f"SELECT x.*, v.full_name AS verified_by_name FROM {k['table']} x LEFT JOIN users v ON v.user_id = x.verified_by WHERE x.{k['pk']} = %s", (kid,))
    if not row:
        raise NotFound(f"{kind.capitalize()} not found")
    row["verified"] = row["verified_at"] is not None
    row["crops"] = fetch_all(f"SELECT l.id AS link_id, c.crop_id, c.crop_name, l.stage_id, s.stage_name, l.risk_level, l.description AS risk_note FROM {k['link']} l JOIN crops c ON c.crop_id = l.crop_id "
                             f"LEFT JOIN crop_growth_stages s ON s.stage_id = l.stage_id WHERE l.{k['link_fk']} = %s ORDER BY c.crop_name, s.stage_order", (kid,))
    row["note"] = "Knowledge-base entry. Listing a crop here means the problem is POSSIBLE on it, not that it is present."
    return row


def _kb_create(kind):
    k = KINDS[kind]
    data = validate(get_json_body(), _kb_schema(kind))
    if fetch_one(f"SELECT 1 AS x FROM {k['table']} WHERE {k['name']} = %s", (data[k["name"]],)):
        raise Conflict(f"A {kind} with that name already exists")
    ver = data.pop("verified", False)
    cols = list(data)
    with transaction():
        execute(f"INSERT INTO {k['table']} ({', '.join(cols)}, updated_by{', verified_by, verified_at' if ver else ''}) VALUES ({', '.join(['%s'] * len(cols))}, %s{', %s, NOW()' if ver else ''})",
                [data[c] for c in cols] + [g.current_user["user_id"]] + ([g.current_user["user_id"]] if ver else []))
        kid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", k["table"], kid, new=data)
    return created(_kb_get(kind, kid), f"{kind.capitalize()} created successfully")


def _kb_update(kind, kid):
    k = KINDS[kind]
    data = validate(get_json_body(), _kb_schema(kind), partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    old = _kb_get(kind, kid)
    ver = data.pop("verified", None)
    if k["name"] in data and fetch_one(f"SELECT 1 AS x FROM {k['table']} WHERE {k['name']} = %s AND {k['pk']} <> %s", (data[k["name"]], kid)):
        raise Conflict(f"A {kind} with that name already exists")
    sets, params = [f"{c} = %s" for c in data], list(data.values())
    content_changed = any(c in data and data[c] != old.get(c) for c in CONTENT)
    if ver is True:
        sets += ["verified_by = %s", "verified_at = NOW()"]; params.append(g.current_user["user_id"])
    elif ver is False or content_changed:                                  # an edited entry must be re-verified
        sets += ["verified_by = NULL", "verified_at = NULL"]
    sets.append("updated_by = %s"); params.append(g.current_user["user_id"])
    with transaction():
        execute(f"UPDATE {k['table']} SET {', '.join(sets)} WHERE {k['pk']} = %s", params + [kid])
        log_audit("UPDATE", k["table"], kid, previous={c: old.get(c) for c in data}, new={**data, **({"verified": ver} if ver is not None else {})})
    return success(_kb_get(kind, kid), f"{kind.capitalize()} updated")


for _kind, _k in KINDS.items():
    def _make(kind, k):
        p = k["plural"]

        @bp.get(f"/{p}", endpoint=f"list_{p}")
        @jwt_required
        @permission_required("pest_disease.view")
        def _list():
            items, meta = _kb_list(kind)
            return success(items, f"{p.capitalize()} retrieved", meta=meta)

        @bp.get(f"/{p}/<int:kid>", endpoint=f"get_{kind}")
        @jwt_required
        @permission_required("pest_disease.view")
        def _get(kid):
            return success(_kb_get(kind, kid), f"{kind.capitalize()} retrieved")

        @bp.post(f"/{p}", endpoint=f"create_{kind}")
        @jwt_required
        @permission_required("advisory.manage")
        def _create():
            return _kb_create(kind)

        @bp.put(f"/{p}/<int:kid>", endpoint=f"update_{kind}")
        @jwt_required
        @permission_required("advisory.manage")
        def _update(kid):
            return _kb_update(kind, kid)

        @bp.get(f"/crops/<int:crop_id>/{p}", endpoint=f"crop_{p}")
        @jwt_required
        @permission_required("pest_disease.view")
        def _crop_list(crop_id):
            c = _crop(crop_id)
            stage = None
            if request.args.get("stage_id"):
                try:
                    stage = _stage(crop_id, int(request.args["stage_id"]))
                except ValueError:
                    raise BadRequest("stage_id must be an integer")
            return success({"crop": c, "stage": stage, "type": "potential_risk", "note": "These are POSSIBLE problems for the crop (and stage). They are NOT evidence that any is present: confirm by scouting.",
                            p: _risk_rows(kind, crop_id, stage["stage_id"] if stage else None), "safety_note": SAFETY_NOTE}, f"Potential {p} retrieved")

        @bp.post(f"/crops/<int:crop_id>/{p}", endpoint=f"link_{kind}")
        @jwt_required
        @permission_required("advisory.manage")
        def _link(crop_id):
            _crop(crop_id)
            d = validate(get_json_body(), {k["link_fk"]: {"type": "int", "required": True, "min": 1}, "stage_id": {"type": "int", "min": 1},
                                           "risk_level": {"type": "enum", "choices": RISK}, "description": {"type": "str", "max": 500}})
            if not fetch_one(f"SELECT 1 AS x FROM {k['table']} WHERE {k['pk']} = %s", (d[k["link_fk"]],)):
                vfail(k["link_fk"], f"Unknown {kind}")
            if d.get("stage_id"):
                _stage_field(crop_id, d["stage_id"], "stage_id")
            if fetch_one(f"SELECT 1 AS x FROM {k['link']} WHERE crop_id = %s AND {k['link_fk']} = %s AND stage_id <=> %s", (crop_id, d[k["link_fk"]], d.get("stage_id"))):
                raise Conflict("That link already exists")
            with transaction():
                execute(f"INSERT INTO {k['link']} (crop_id, {k['link_fk']}, stage_id, risk_level, description) VALUES (%s,%s,%s,%s,%s)",
                        (crop_id, d[k["link_fk"]], d.get("stage_id"), d.get("risk_level", "MEDIUM"), d.get("description")))
                lid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
                log_audit("CREATE", k["link"], lid, new={"crop_id": crop_id, **d})
            return created({"link_id": lid, "crop_id": crop_id, **d, "risk_level": d.get("risk_level", "MEDIUM")}, "Link created")

        @bp.delete(f"/crops/<int:crop_id>/{p}/<int:link_id>", endpoint=f"unlink_{kind}")
        @jwt_required
        @permission_required("advisory.manage")
        def _unlink(crop_id, link_id):
            with transaction():
                if not execute(f"DELETE FROM {k['link']} WHERE id = %s AND crop_id = %s", (link_id, crop_id)):
                    raise NotFound("Link not found")
                log_audit("DELETE", k["link"], link_id, previous={"crop_id": crop_id})
            return success(None, "Link removed")
    _make(_kind, _k)


def _risk_rows(kind, crop_id, stage_id=None):
    k = KINDS[kind]
    cond, params = "", [crop_id]
    if stage_id:
        cond = " AND (l.stage_id = %s OR l.stage_id IS NULL)"; params.append(stage_id)
    rows = fetch_all(f"SELECT l.id AS link_id, x.{k['pk']} AS id, x.{k['name']} AS name, x.{k['extra'][0]} AS {k['extra'][0]}, x.{k['type_col']} AS type, l.stage_id, s.stage_name, l.risk_level, "
                     f"l.description AS risk_note, x.symptoms, x.favourable_conditions, x.prevention_methods, x.control_methods, x.verified_at IS NOT NULL AS verified "
                     f"FROM {k['link']} l JOIN {k['table']} x ON x.{k['pk']} = l.{k['link_fk']} LEFT JOIN crop_growth_stages s ON s.stage_id = l.stage_id "
                     f"WHERE l.crop_id = %s AND x.status = 'ACTIVE'{cond} ORDER BY FIELD(l.risk_level,'HIGH','MEDIUM','LOW'), x.{k['name']}", params)
    for r in rows:
        r["verified"] = bool(r["verified"])
        r["applies_to"] = r["stage_name"] or "all stages"
    return rows


# ====================================================================== advisories
ADV_CATEGORIES = ["SCOUTING", "PEST_MANAGEMENT", "DISEASE_MANAGEMENT", "NUTRITION", "IRRIGATION", "WEED_MANAGEMENT", "HARVEST", "POST_HARVEST", "SAFETY", "GENERAL"]
ADV_SCHEMA = {"stage_id": {"type": "int", "min": 1}, "advisory_category": {"type": "enum", "required": True, "choices": ADV_CATEGORIES}, "advisory_title": {"type": "str", "required": True, "max": 180},
              "advisory_description": {"type": "str", "max": 20000}, "recommended_action": {"type": "str", "max": 20000}, "application_method": {"type": "str", "max": 20000},
              "recommended_timing": {"type": "str", "max": 255}, "severity": {"type": "enum", "choices": ["INFO", "ADVISORY", "WARNING", "CRITICAL"]},
              "source_reference": {"type": "str", "max": 500}, "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE", "DRAFT"]}, "verified": {"type": "bool"}}


def _advisory(aid):
    a = fetch_one("SELECT a.*, s.stage_name, a.verified_at IS NOT NULL AS verified FROM agronomic_advisories a LEFT JOIN crop_growth_stages s ON s.stage_id = a.stage_id WHERE a.advisory_id = %s", (aid,))
    if not a:
        raise NotFound("Advisory not found")
    a["verified"] = bool(a["verified"])
    return a


@bp.get("/crops/<int:crop_id>/advisories")
@jwt_required
@permission_required("pest_disease.view")
def crop_advisories(crop_id):
    """GET /api/v1/crops/{crop_id}/advisories?stage_id=&category=&status=ACTIVE (stage_id also returns the crop-wide advisories that apply at every stage)"""
    _crop(crop_id)
    where, params = ["a.crop_id = %s", "a.status = %s"], [crop_id, parse_enum_arg("status", ["ACTIVE", "INACTIVE", "DRAFT"]) if request.args.get("status") else "ACTIVE"]
    if request.args.get("stage_id"):
        try:
            sid = int(request.args["stage_id"])
        except ValueError:
            raise BadRequest("stage_id must be an integer")
        _stage(crop_id, sid)
        where.append("(a.stage_id = %s OR a.stage_id IS NULL)"); params.append(sid)
    if request.args.get("category"):
        where.append("a.advisory_category = %s"); params.append(parse_enum_arg("category", ADV_CATEGORIES))
    rows = fetch_all("SELECT a.advisory_id, a.crop_id, a.stage_id, s.stage_name, a.advisory_category, a.advisory_title, a.advisory_description, a.recommended_action, a.application_method, "
                     "a.recommended_timing, a.severity, a.source_reference, a.status, a.verified_at IS NOT NULL AS verified, a.updated_at FROM agronomic_advisories a "
                     "LEFT JOIN crop_growth_stages s ON s.stage_id = a.stage_id WHERE " + " AND ".join(where) + " ORDER BY s.stage_order, FIELD(a.severity,'CRITICAL','WARNING','ADVISORY','INFO'), a.advisory_title", params)
    for r in rows:
        r["verified"] = bool(r["verified"])
    return success(rows, "Advisories retrieved", meta={"total": len(rows), "safety_note": SAFETY_NOTE})


@bp.post("/crops/<int:crop_id>/advisories")
@jwt_required
@permission_required("advisory.manage")
def create_advisory(crop_id):
    """POST /api/v1/crops/{crop_id}/advisories (OWNER) - the advisory database is editable"""
    _crop(crop_id)
    d = validate(get_json_body(), ADV_SCHEMA)
    if d.get("stage_id"):
        _stage_field(crop_id, d["stage_id"], "stage_id")
    ver = d.pop("verified", False)
    with transaction():
        cols = ["crop_id", "created_by"] + list(d)
        execute(f"INSERT INTO agronomic_advisories ({', '.join(cols)}{', verified_by, verified_at' if ver else ''}) VALUES ({', '.join(['%s'] * len(cols))}{', %s, NOW()' if ver else ''})",
                [crop_id, g.current_user["user_id"]] + [d[c] for c in d] + ([g.current_user["user_id"]] if ver else []))
        aid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", "agronomic_advisories", aid, new=d)
    return created(_advisory(aid), "Advisory created successfully")


@bp.put("/advisories/<int:advisory_id>")
@jwt_required
@permission_required("advisory.manage")
def update_advisory(advisory_id):
    """PUT /api/v1/advisories/{id} (OWNER). Editing content clears the verification unless `verified: true` is sent."""
    old = _advisory(advisory_id)
    d = validate(get_json_body(), {k: v for k, v in ADV_SCHEMA.items()}, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    if d.get("stage_id"):
        _stage_field(old["crop_id"], d["stage_id"], "stage_id")
    ver = d.pop("verified", None)
    sets, params = [f"{c} = %s" for c in d], list(d.values())
    changed = any(c in d and d[c] != old.get(c) for c in ("advisory_description", "recommended_action", "application_method", "recommended_timing", "advisory_title"))
    if ver is True:
        sets += ["verified_by = %s", "verified_at = NOW()"]; params.append(g.current_user["user_id"])
    elif ver is False or changed:
        sets += ["verified_by = NULL", "verified_at = NULL"]
    with transaction():
        execute(f"UPDATE agronomic_advisories SET {', '.join(sets)} WHERE advisory_id = %s", params + [advisory_id])
        log_audit("UPDATE", "agronomic_advisories", advisory_id, previous={c: old.get(c) for c in d}, new=d)
    return success(_advisory(advisory_id), "Advisory updated")


# ====================================================================== the stage view: potential vs actual vs confirmed vs control
@bp.get("/crops/<int:crop_id>/stage-advisories/<int:stage_id>")
@jwt_required
@permission_required("pest_disease.view")
def stage_advisories(crop_id, stage_id):
    """GET /api/v1/crops/{crop_id}/stage-advisories/{stage_id}[?cycle_id=]
    Everything an agronomist needs for a crop at a growth stage, in separate sections:
      potential_risks (possible pests/diseases - NOT evidence), scouting_recommendations (what to look for), preventive_practices, advisories, recommended_controls,
      and - when cycle_id is given - field_findings (suspected), confirmed_incidences and treatments_applied for that cycle at this stage."""
    crop, stage = _crop(crop_id), _stage(crop_id, stage_id)
    pests, diseases = _risk_rows("pest", crop_id, stage_id), _risk_rows("disease", crop_id, stage_id)
    scouting = [{"target": r["name"], "kind": kind, "risk_level": r["risk_level"], "look_for": r["symptoms"], "conditions_that_favour_it": r["favourable_conditions"]}
                for kind, rows in (("pest", pests), ("disease", diseases)) for r in rows]
    prevention = [{"target": r["name"], "kind": kind, "practices": r["prevention_methods"]} for kind, rows in (("pest", pests), ("disease", diseases)) for r in rows if r["prevention_methods"]]
    advisories = fetch_all("SELECT advisory_id, stage_id, advisory_category, advisory_title, advisory_description, recommended_action, application_method, recommended_timing, severity, source_reference, "
                           "verified_at IS NOT NULL AS verified FROM agronomic_advisories WHERE crop_id = %s AND status = 'ACTIVE' AND (stage_id = %s OR stage_id IS NULL) "
                           "ORDER BY stage_id IS NULL, FIELD(severity,'CRITICAL','WARNING','ADVISORY','INFO')", (crop_id, stage_id))
    for a in advisories:
        a["verified"] = bool(a["verified"])
    out = {"crop": crop, "stage": stage,
           "potential_risks": {"note": "Possible problems at this stage. Their presence is NOT assumed - confirm by scouting.", "pests": pests, "diseases": diseases},
           "scouting_recommendations": scouting, "preventive_practices": prevention, "advisories": advisories, "safety_note": SAFETY_NOTE}
    controls = []
    if request.args.get("cycle_id"):
        cid = validate_uuid_arg(request.args["cycle_id"], "cycle_id")
        require_entity_permission("cycle", cid, "scouting.view")
        cyc = fetch_one("SELECT cycle_id, crop_id FROM production_cycles WHERE cycle_id = %s", (cid,))
        if cyc["crop_id"] != crop_id:
            vfail("cycle_id", "The cycle is not a cycle of this crop")
        finds = fetch_all(_SCOUT_SELECT + "WHERE s.cycle_id = %s AND s.crop_stage_id = %s AND s.deleted_at IS NULL ORDER BY s.scouting_date DESC", (cid, stage_id))
        out["field_findings"] = {"note": "ACTUAL field observations, not yet confirmed.", "records": [f for f in finds if f["finding_status"] == "SUSPECTED"],
                                 "clean_rounds": sum(1 for f in finds if f["finding_status"] == "NONE_OBSERVED")}
        out["confirmed_incidences"] = {"note": "Findings confirmed by an agronomist.", "records": [f for f in finds if f["finding_status"] == "CONFIRMED"]}
        out["treatments_applied"] = fetch_all("SELECT treatment_id, treatment_date, treatment_type, product_name, active_ingredient, dosage, application_unit, target_pest_or_disease, "
                                              "pre_harvest_interval_days, earliest_harvest_date FROM crop_treatments WHERE cycle_id = %s AND deleted_at IS NULL ORDER BY treatment_date DESC", (cid,))
        for f in finds:
            if f["finding_status"] in ("SUSPECTED", "CONFIRMED") and (f["pest_id"] or f["disease_id"]):
                kb = fetch_one("SELECT control_methods, prevention_methods FROM pests WHERE pest_id = %s", (f["pest_id"],)) if f["pest_id"] else \
                     fetch_one("SELECT control_methods, prevention_methods FROM diseases WHERE disease_id = %s", (f["disease_id"],))
                controls.append({"target": f["pest_name"] or f["disease_name"], "based_on": f["finding_status"], "control_methods": kb["control_methods"], "scouting_id": f["scouting_id"]})
    out["recommended_controls"] = {"note": "Control measures for what was actually FOUND in the cycle (needs ?cycle_id=). Chemical use must follow the registered label.", "items": controls}
    return success(out, "Stage advisories retrieved")


# ====================================================================== scouting
_SCOUT_SELECT = ("SELECT s.scouting_id, s.cycle_id, c.cycle_name, s.farm_id, s.block_id, b.block_name, c.crop_id, cr.crop_name, s.scouting_date, s.crop_stage_id, gs.stage_name, s.finding_type, "
                 "s.pest_id, p.pest_name, s.disease_id, d.disease_name, s.finding_status, s.confirmed_by, cu.full_name AS confirmed_by_name, s.confirmed_at, s.affected_plants, "
                 "s.total_plants_inspected, s.incidence_percentage, s.severity, s.affected_area, s.symptoms_observed, s.photograph, s.recommended_action, s.scouted_by, "
                 "u.full_name AS scouted_by_name, s.created_at, s.updated_at FROM crop_scouting_records s JOIN production_cycles c ON c.cycle_id = s.cycle_id JOIN crops cr ON cr.crop_id = c.crop_id "
                 "JOIN farm_blocks b ON b.block_id = s.block_id JOIN users u ON u.user_id = s.scouted_by LEFT JOIN crop_growth_stages gs ON gs.stage_id = s.crop_stage_id "
                 "LEFT JOIN pests p ON p.pest_id = s.pest_id LEFT JOIN diseases d ON d.disease_id = s.disease_id LEFT JOIN users cu ON cu.user_id = s.confirmed_by ")

SCOUT_SCHEMA = {
    "cycle_id": {"type": "uuid", "required": True}, "scouting_date": {"type": "date", "required": True}, "crop_stage_id": {"type": "int", "min": 1},
    "finding_type": {"type": "enum", "required": True, "choices": FINDING_TYPES}, "pest_id": {"type": "int", "min": 1}, "disease_id": {"type": "int", "min": 1},
    "finding_status": {"type": "enum", "choices": FINDING_STATUS}, "affected_plants": {"type": "int", "min": 0, "max": 100000000}, "total_plants_inspected": {"type": "int", "min": 1, "max": 100000000},
    "severity": {"type": "enum", "choices": SEV}, "affected_area": {"type": "decimal", "min": 0, "max": 100000, "places": 2}, "symptoms_observed": {"type": "str", "max": 5000},
    "recommended_action": {"type": "str", "max": 5000},
}


def _scouting(sid):
    r = fetch_one(_SCOUT_SELECT + "WHERE s.scouting_id = %s AND s.deleted_at IS NULL", (sid,))
    if not r:
        raise NotFound("Scouting record not found")
    return r


def _check_finding(m, cycle):
    """Business rules on the (merged) finding."""
    t = m["finding_type"]
    if t == "NONE_OBSERVED":
        if m.get("pest_id") or m.get("disease_id"):
            vfail("finding_type", "A clean scouting round cannot name a pest or disease")
        m["finding_status"], m["severity"] = "NONE_OBSERVED", "NONE"
        return
    if m.get("finding_status") == "NONE_OBSERVED":
        vfail("finding_status", "NONE_OBSERVED is only for finding_type NONE_OBSERVED")
    if t == "PEST" and not m.get("pest_id"):
        vfail("pest_id", "Choose the pest (see GET /pests)")
    if t == "DISEASE" and not m.get("disease_id"):
        vfail("disease_id", "Choose the disease (see GET /diseases)")
    if t != "PEST" and m.get("pest_id") or t != "DISEASE" and m.get("disease_id"):
        vfail("finding_type", "pest_id / disease_id must match the finding_type")
    if not m.get("severity") or m["severity"] == "NONE":
        vfail("severity", "Give the severity of the finding (LOW, MODERATE, HIGH or SEVERE)")
    if m.get("affected_plants") is not None and m.get("total_plants_inspected") is not None and m["affected_plants"] > m["total_plants_inspected"]:
        vfail("affected_plants", "Cannot exceed the number of plants inspected")
    if m.get("affected_area") is not None and m["affected_area"] > cycle["planted_area"]:
        vfail("affected_area", f"Cannot exceed the planted area ({fq(cycle['planted_area'])} acres)")


def _kb_exists(m):
    if m.get("pest_id") and not fetch_one("SELECT 1 AS x FROM pests WHERE pest_id = %s AND status = 'ACTIVE'", (m["pest_id"],)):
        vfail("pest_id", "Unknown pest")
    if m.get("disease_id") and not fetch_one("SELECT 1 AS x FROM diseases WHERE disease_id = %s AND status = 'ACTIVE'", (m["disease_id"],)):
        vfail("disease_id", "Unknown disease")


@bp.post("/scouting")
@jwt_required
def create_scouting():
    """POST /api/v1/scouting (AGRONOMIST)
    cycle_id, scouting_date, finding_type required. PEST needs pest_id, DISEASE needs disease_id; findings need severity; use NONE_OBSERVED to record a clean round.
    New findings start as SUSPECTED (the default) - confirmation is a separate, recorded step (PUT finding_status=CONFIRMED). crop_stage_id defaults to the latest logged stage.
    HIGH/SEVERE or CONFIRMED findings notify the farm's admins and owner. Attach photos with POST /files (SCOUTING)."""
    d = validate(get_json_body(), SCOUT_SCHEMA)
    farm_id = require_entity_permission("cycle", d["cycle_id"], "scouting.create")
    cyc = fetch_one("SELECT c.*, cr.crop_name, b.block_name FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id JOIN farm_blocks b ON b.block_id = c.block_id WHERE c.cycle_id = %s", (d["cycle_id"],))
    if cyc["cycle_status"] not in ("ACTIVE", "HARVESTING"):
        raise Conflict(f"Scouting can only be recorded for ACTIVE or HARVESTING cycles (this one is {cyc['cycle_status']})")
    if not (cyc["planting_date"] <= d["scouting_date"] <= nairobi_today()):
        vfail("scouting_date", "Must be between the planting date and today")
    if d.get("crop_stage_id"):
        _stage_field(cyc["crop_id"], d["crop_stage_id"], "crop_stage_id")
    else:
        last = fetch_one("SELECT stage_id FROM crop_stage_logs WHERE cycle_id = %s ORDER BY observation_date DESC, created_at DESC LIMIT 1", (d["cycle_id"],))
        d["crop_stage_id"] = last["stage_id"] if last else None
    if d.get("finding_status") == "CONFIRMED":
        pass                                                                # allowed: the scouter confirms on the spot
    d.setdefault("finding_status", "SUSPECTED")
    _check_finding(d, cyc)
    _kb_exists(d)
    warnings = []
    for kind, key, link, fk in (("pest", "pest_id", "crop_pests", "pest_id"), ("disease", "disease_id", "crop_diseases", "disease_id")):
        if d.get(key) and not fetch_one(f"SELECT 1 AS x FROM {link} WHERE crop_id = %s AND {fk} = %s", (cyc["crop_id"], d[key])):
            warnings.append(f"This {kind} is not listed as a known risk for {cyc['crop_name']} in the knowledge base. Check the identification (and consider adding the link).")
    sid = new_uuid()
    me = g.current_user["user_id"]
    with transaction():
        conf = d["finding_status"] == "CONFIRMED"
        execute("INSERT INTO crop_scouting_records (scouting_id, cycle_id, farm_id, block_id, scouting_date, crop_stage_id, crop_id, finding_type, pest_id, disease_id, finding_status, "
                "confirmed_by, confirmed_at, affected_plants, total_plants_inspected, severity, affected_area, symptoms_observed, recommended_action, scouted_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s," + ("NOW()" if conf else "NULL") + ",%s,%s,%s,%s,%s,%s,%s)",
                (sid, d["cycle_id"], farm_id, cyc["block_id"], d["scouting_date"], d.get("crop_stage_id"), cyc["crop_id"], d["finding_type"], d.get("pest_id"), d.get("disease_id"), d["finding_status"],
                 me if conf else None, d.get("affected_plants"), d.get("total_plants_inspected"), d["severity"], d.get("affected_area"), d.get("symptoms_observed"), d.get("recommended_action"), me))
        log_audit("CREATE", "crop_scouting_records", sid, new=d, farm_id=farm_id)
        rec = _scouting(sid)
        if d["finding_type"] != "NONE_OBSERVED" and (conf or d["severity"] in ("HIGH", "SEVERE")):
            what = rec["pest_name"] or rec["disease_name"] or rec["finding_type"].replace("_", " ").title()
            notify_farm_roles(farm_id, ["ADMIN", "OWNER"], "PEST_DISEASE_ALERT", f"{what} on {rec['crop_name']} ({rec['block_name']})",
                              f"{rec['severity']} severity, {rec['finding_status'].lower()}" + (f", {fq(rec['incidence_percentage'])}% of plants affected" if rec["incidence_percentage"] is not None else "") + ".",
                              "HIGH", "scouting", sid, exclude_user_id=me)
    out = _scouting(sid)
    if warnings:
        out["warnings"] = warnings
    return created(out, "Scouting recorded")


@bp.get("/scouting")
@jwt_required
def list_scouting():
    """GET /api/v1/scouting?farm_id=&cycle_id=&block_id=&crop_id=&pest_id=&disease_id=&finding_type=&status=&severity=&date_from=&date_to=&page=&per_page=&sort_by=scouting_date|severity|incidence_percentage|created_at"""
    marks, ids = in_clause(requested_farm_scope("scouting.view"))
    where, params = [f"s.farm_id IN ({marks})", "s.deleted_at IS NULL"], list(ids)
    for arg, col in (("cycle_id", "s.cycle_id"), ("block_id", "s.block_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    for arg, col in (("crop_id", "c.crop_id"), ("pest_id", "s.pest_id"), ("disease_id", "s.disease_id")):
        if request.args.get(arg):
            try:
                where.append(f"{col} = %s"); params.append(int(request.args[arg]))
            except ValueError:
                raise BadRequest(f"{arg} must be an integer")
    if request.args.get("finding_type"):
        where.append("s.finding_type = %s"); params.append(parse_enum_arg("finding_type", FINDING_TYPES))
    if request.args.get("status"):
        where.append("s.finding_status = %s"); params.append(parse_enum_arg("status", FINDING_STATUS))
    if request.args.get("severity"):
        where.append("s.severity = %s"); params.append(parse_enum_arg("severity", SEV))
    if parse_date_arg("date_from"):
        where.append("s.scouting_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("s.scouting_date <= %s"); params.append(parse_date_arg("date_to"))
    items, meta = paginate(_SCOUT_SELECT + "WHERE " + " AND ".join(where), params, {"scouting_date": "s.scouting_date", "severity": "FIELD(s.severity,'NONE','LOW','MODERATE','HIGH','SEVERE')",
                                                                                     "incidence_percentage": "s.incidence_percentage", "created_at": "s.created_at"}, "scouting_date", "s.scouting_id", default_dir="desc")
    return success(items, "Scouting records retrieved", meta=meta)


@bp.get("/scouting/<scouting_id>")
@jwt_required
def get_scouting(scouting_id):
    """GET /api/v1/scouting/{scouting_id} -> record, the knowledge-base entry for the pest/disease, and the treatments applied in response"""
    sid = validate_uuid_arg(scouting_id, "scouting_id")
    require_entity_permission("scouting", sid, "scouting.view")
    r = _scouting(sid)
    if r["pest_id"]:
        r["knowledge"] = {"type": "pest", **{k: v for k, v in fetch_one("SELECT pest_name AS name, symptoms, favourable_conditions, prevention_methods, control_methods FROM pests WHERE pest_id = %s", (r["pest_id"],)).items()}}
    elif r["disease_id"]:
        r["knowledge"] = {"type": "disease", **{k: v for k, v in fetch_one("SELECT disease_name AS name, symptoms, favourable_conditions, prevention_methods, control_methods FROM diseases WHERE disease_id = %s", (r["disease_id"],)).items()}}
    r["treatments"] = fetch_all("SELECT treatment_id, treatment_date, treatment_type, product_name, active_ingredient, dosage, application_unit, pre_harvest_interval_days, earliest_harvest_date "
                                "FROM crop_treatments WHERE scouting_id = %s AND deleted_at IS NULL ORDER BY treatment_date", (sid,))
    r["files"] = fetch_all("SELECT file_id, original_name, mime_type, size_bytes FROM file_attachments WHERE entity_type = 'SCOUTING' AND entity_id = %s AND deleted_at IS NULL", (sid,))
    return success(r, "Scouting record retrieved")


@bp.put("/scouting/<scouting_id>")
@jwt_required
def update_scouting(scouting_id):
    """PUT /api/v1/scouting/{scouting_id} (AGRONOMIST) - correct a record or move it SUSPECTED -> CONFIRMED / RULED_OUT. Confirming records who confirmed and when."""
    sid = validate_uuid_arg(scouting_id, "scouting_id")
    farm_id = require_entity_permission("scouting", sid, "scouting.update")
    schema = {k: v for k, v in SCOUT_SCHEMA.items() if k not in ("cycle_id",)}
    d = validate(get_json_body(), schema, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM crop_scouting_records WHERE scouting_id = %s AND deleted_at IS NULL FOR UPDATE", (sid,))
        cyc = fetch_one("SELECT planted_area, planting_date, crop_id FROM production_cycles WHERE cycle_id = %s", (old["cycle_id"],))
        merged = {**old, **d}
        if "scouting_date" in d and not (cyc["planting_date"] <= d["scouting_date"] <= nairobi_today()):
            vfail("scouting_date", "Must be between the planting date and today")
        if d.get("crop_stage_id"):
            _stage_field(cyc["crop_id"], d["crop_stage_id"], "crop_stage_id")
        if d.get("finding_type") == "NONE_OBSERVED":
            merged["pest_id"] = merged["disease_id"] = None
        elif "finding_type" in d and d["finding_type"] != old["finding_type"]:
            if d["finding_type"] != "PEST" and "pest_id" not in d: merged["pest_id"] = None
            if d["finding_type"] != "DISEASE" and "disease_id" not in d: merged["disease_id"] = None
        _check_finding(merged, cyc)
        _kb_exists(merged)
        changes = {k: merged[k] for k in ("scouting_date", "crop_stage_id", "finding_type", "pest_id", "disease_id", "finding_status", "affected_plants", "total_plants_inspected",
                                           "severity", "affected_area", "symptoms_observed", "recommended_action") if merged.get(k) != old.get(k)}
        raw = []                                                           # SQL expressions applied in the same UPDATE (keeps CHECK ck_scout_conf satisfied)
        if merged["finding_status"] == "CONFIRMED" and old["finding_status"] != "CONFIRMED":
            changes["confirmed_by"] = g.current_user["user_id"]; raw.append("confirmed_at = NOW()")
        elif merged["finding_status"] != "CONFIRMED" and old["finding_status"] == "CONFIRMED":
            changes["confirmed_by"] = None; raw.append("confirmed_at = NULL")
        if changes or raw:
            execute("UPDATE crop_scouting_records SET " + ", ".join([f"{k} = %s" for k in changes] + raw) + " WHERE scouting_id = %s", list(changes.values()) + [sid])
        log_audit("UPDATE", "crop_scouting_records", sid, previous={k: old.get(k) for k in changes}, new=changes, farm_id=farm_id)
    return success(_scouting(sid), "Scouting record updated")


# ====================================================================== pesticide product register
PROD_SCHEMA = {"product_name": {"type": "str", "required": True, "max": 150}, "active_ingredient": {"type": "str", "required": True, "max": 200},
               "product_type": {"type": "enum", "required": True, "choices": ["INSECTICIDE", "FUNGICIDE", "HERBICIDE", "ACARICIDE", "NEMATICIDE", "BIOPESTICIDE", "ADJUVANT", "OTHER"]},
               "pcpb_registration_no": {"type": "str", "max": 60}, "resistance_group": {"type": "str", "max": 40}, "label_dosage_text": {"type": "str", "max": 10000},
               "pre_harvest_interval_days": {"type": "int", "min": 0, "max": 365}, "re_entry_interval_hours": {"type": "int", "min": 0, "max": 720},
               "safety_precautions": {"type": "str", "max": 10000}, "ppe_required": {"type": "str", "max": 255}, "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE", "WITHDRAWN"]},
               "label_verified": {"type": "bool"}}


def _product(pid):
    p = fetch_one("SELECT p.*, p.label_verified_at IS NOT NULL AS label_verified, u.full_name AS label_verified_by_name FROM pesticide_products p LEFT JOIN users u ON u.user_id = p.label_verified_by WHERE p.product_id = %s", (pid,))
    if not p:
        raise NotFound("Product not found")
    p["label_verified"] = bool(p["label_verified"])
    return p


@bp.get("/pesticide-products")
@jwt_required
@permission_required("pest_disease.view")
def list_products():
    """GET /api/v1/pesticide-products?q=&type=&status=  - the farm's register of PCPB-registered products. Starts EMPTY: enter products only by transcribing the registered label."""
    where, params = ["p.status = %s"], [parse_enum_arg("status", ["ACTIVE", "INACTIVE", "WITHDRAWN"]) if request.args.get("status") else "ACTIVE"]
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(p.product_name LIKE %s OR p.active_ingredient LIKE %s)"); params += [like, like]
    if request.args.get("type"):
        where.append("p.product_type = %s"); params.append(parse_enum_arg("type", ["INSECTICIDE", "FUNGICIDE", "HERBICIDE", "ACARICIDE", "NEMATICIDE", "BIOPESTICIDE", "ADJUVANT", "OTHER"]))
    items, meta = paginate("SELECT p.product_id, p.product_name, p.active_ingredient, p.product_type, p.pcpb_registration_no, p.resistance_group, p.pre_harvest_interval_days, "
                           "p.re_entry_interval_hours, p.status, p.label_verified_at IS NOT NULL AS label_verified FROM pesticide_products p WHERE " + " AND ".join(where), params,
                           {"product_name": "p.product_name", "product_type": "p.product_type"}, "product_name", "p.product_id")
    for i in items:
        i["label_verified"] = bool(i["label_verified"])
    return success(items, "Products retrieved", meta={**meta, "safety_note": SAFETY_NOTE})


@bp.get("/pesticide-products/<int:product_id>")
@jwt_required
@permission_required("pest_disease.view")
def get_product(product_id):
    """GET /api/v1/pesticide-products/{id}"""
    return success(_product(product_id), "Product retrieved")


@bp.post("/pesticide-products")
@jwt_required
@permission_required("advisory.manage")
def create_product():
    """POST /api/v1/pesticide-products (OWNER) - values must be transcribed from the registered label (dose text, PHI, re-entry, PPE). label_verified=true records who checked them."""
    d = validate(get_json_body(), PROD_SCHEMA)
    if fetch_one("SELECT 1 AS x FROM pesticide_products WHERE product_name = %s AND active_ingredient = %s", (d["product_name"], d["active_ingredient"])):
        raise Conflict("That product is already registered")
    ver = d.pop("label_verified", False)
    with transaction():
        cols = list(d)
        execute(f"INSERT INTO pesticide_products ({', '.join(cols)}{', label_verified_by, label_verified_at' if ver else ''}) VALUES ({', '.join(['%s'] * len(cols))}{', %s, NOW()' if ver else ''})",
                [d[c] for c in cols] + ([g.current_user["user_id"]] if ver else []))
        pid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", "pesticide_products", pid, new=d)
    return created(_product(pid), "Product registered")


@bp.put("/pesticide-products/<int:product_id>")
@jwt_required
@permission_required("advisory.manage")
def update_product(product_id):
    """PUT /api/v1/pesticide-products/{id} (OWNER). Changing label data clears the verification unless label_verified=true is sent."""
    old = _product(product_id)
    d = validate(get_json_body(), PROD_SCHEMA, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    ver = d.pop("label_verified", None)
    sets, params = [f"{c} = %s" for c in d], list(d.values())
    label_cols = ("label_dosage_text", "pre_harvest_interval_days", "re_entry_interval_hours", "safety_precautions", "ppe_required", "active_ingredient")
    if ver is True:
        sets += ["label_verified_by = %s", "label_verified_at = NOW()"]; params.append(g.current_user["user_id"])
    elif ver is False or any(c in d and d[c] != old.get(c) for c in label_cols):
        sets += ["label_verified_by = NULL", "label_verified_at = NULL"]
    with transaction():
        if sets:
            execute(f"UPDATE pesticide_products SET {', '.join(sets)} WHERE product_id = %s", params + [product_id])
        log_audit("UPDATE", "pesticide_products", product_id, previous={c: old.get(c) for c in d}, new=d)
    return success(_product(product_id), "Product updated")


# ====================================================================== treatments
T_TYPES = ["CULTURAL", "MECHANICAL", "BIOLOGICAL", "CHEMICAL", "OTHER"]
TREAT_SCHEMA = {
    "cycle_id": {"type": "uuid", "required": True}, "scouting_id": {"type": "uuid"}, "production_record_id": {"type": "uuid"}, "treatment_date": {"type": "date", "required": True},
    "treatment_type": {"type": "enum", "required": True, "choices": T_TYPES}, "product_id": {"type": "int", "min": 1}, "product_name": {"type": "str", "max": 150}, "active_ingredient": {"type": "str", "max": 200},
    "dosage": {"type": "decimal", "gt": 0, "max": 100000000, "places": 4}, "application_unit": {"type": "str", "max": 30}, "water_volume": {"type": "decimal", "gt": 0, "max": 100000000, "places": 2},
    "water_volume_unit": {"type": "str", "max": 10}, "target_pest_or_disease": {"type": "str", "max": 150}, "pre_harvest_interval_days": {"type": "int", "min": 0, "max": 365},
    "label_followed": {"type": "bool"}, "ppe_used": {"type": "str", "max": 255}, "remarks": {"type": "str", "max": 5000},
}
_TREAT_SELECT = ("SELECT t.treatment_id, t.scouting_id, t.cycle_id, c.cycle_name, t.farm_id, cr.crop_name, t.production_record_id, t.treatment_date, t.treatment_type, t.product_id, t.product_name, "
                 "t.active_ingredient, t.dosage, t.application_unit, t.water_volume, t.water_volume_unit, t.target_pest_or_disease, t.pre_harvest_interval_days, t.earliest_harvest_date AS harvest_safe_from, "
                 "(t.earliest_harvest_date IS NOT NULL AND t.earliest_harvest_date > CURDATE()) AS interval_running, t.label_followed, t.ppe_used, t.applied_by, u.full_name AS applied_by_name, t.remarks, t.created_at "
                 "FROM crop_treatments t JOIN production_cycles c ON c.cycle_id = t.cycle_id JOIN crops cr ON cr.crop_id = c.crop_id JOIN users u ON u.user_id = t.applied_by ")


@bp.post("/treatments")
@jwt_required
def create_treatment():
    """POST /api/v1/treatments (AGRONOMIST)
    Records what was ACTUALLY applied. CHEMICAL treatments must state product (register id or name), active ingredient, dosage + unit as on the label, and the pre-harvest interval
    (taken from the register when product_id is used). `label_followed: false` needs an explanation in remarks. Withdrawn/inactive register products are refused.
    The earliest safe harvest date is calculated, and harvests inside the interval are refused. Repeated use of one active ingredient produces a resistance warning."""
    d = validate(get_json_body(), TREAT_SCHEMA)
    farm_id = require_entity_permission("cycle", d["cycle_id"], "treatments.create")
    cyc = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s", (d["cycle_id"],))
    if cyc["cycle_status"] not in ("ACTIVE", "HARVESTING"):
        raise Conflict(f"Treatments can only be recorded for ACTIVE or HARVESTING cycles (this one is {cyc['cycle_status']})")
    if not (cyc["planting_date"] <= d["treatment_date"] <= nairobi_today()):
        vfail("treatment_date", "Must be between the planting date and today")
    if d.get("scouting_id") and not fetch_one("SELECT 1 AS x FROM crop_scouting_records WHERE scouting_id = %s AND cycle_id = %s AND deleted_at IS NULL", (d["scouting_id"], d["cycle_id"])):
        vfail("scouting_id", "Scouting record not found in this cycle")
    if d.get("production_record_id") and not fetch_one("SELECT 1 AS x FROM production_records WHERE record_id = %s AND cycle_id = %s AND deleted_at IS NULL", (d["production_record_id"], d["cycle_id"])):
        vfail("production_record_id", "Production record not found in this cycle")
    prod = None
    if d.get("product_id"):
        prod = fetch_one("SELECT * FROM pesticide_products WHERE product_id = %s", (d["product_id"],))
        if not prod:
            vfail("product_id", "Unknown product")
        if prod["status"] != "ACTIVE":
            vfail("product_id", f"This product is {prod['status']} and cannot be used")
        if not d.get("product_name"):
            d["product_name"] = prod["product_name"]
        if not d.get("active_ingredient"):
            d["active_ingredient"] = prod["active_ingredient"]
        if d.get("pre_harvest_interval_days") is None and prod["pre_harvest_interval_days"] is not None:
            d["pre_harvest_interval_days"] = prod["pre_harvest_interval_days"]
    label_followed = d.get("label_followed", True)
    if d["treatment_type"] == "CHEMICAL":
        errs = []
        if not d.get("product_name"):
            errs.append({"field": "product_name", "message": "Name the product (or choose it from the register)"})
        if not d.get("active_ingredient"):
            errs.append({"field": "active_ingredient", "message": "Required for chemical treatments"})
        if d.get("dosage") is None or not d.get("application_unit"):
            errs.append({"field": "dosage", "message": "State the dosage and its unit exactly as on the product label (e.g. 50 and 'ml per 20 L')"})
        if d.get("pre_harvest_interval_days") is None:
            errs.append({"field": "pre_harvest_interval_days", "message": "Required: take the pre-harvest interval from the product label"})
        if not label_followed and not d.get("remarks"):
            errs.append({"field": "remarks", "message": "Explain why the label instructions were not followed"})
        if errs:
            raise ValidationError("Validation failed", errs)
    tid = new_uuid()
    with transaction():
        execute("INSERT INTO crop_treatments (treatment_id, scouting_id, cycle_id, farm_id, production_record_id, treatment_date, treatment_type, product_id, product_name, active_ingredient, dosage, "
                "application_unit, water_volume, water_volume_unit, target_pest_or_disease, pre_harvest_interval_days, label_followed, ppe_used, applied_by, remarks) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (tid, d.get("scouting_id"), d["cycle_id"], farm_id, d.get("production_record_id"), d["treatment_date"], d["treatment_type"], d.get("product_id"), d.get("product_name"),
                 d.get("active_ingredient"), d.get("dosage"), d.get("application_unit"), d.get("water_volume"), d.get("water_volume_unit") or "L", d.get("target_pest_or_disease"),
                 d.get("pre_harvest_interval_days"), 1 if label_followed else 0, d.get("ppe_used"), g.current_user["user_id"], d.get("remarks")))
        log_audit("CREATE", "crop_treatments", tid, new=d, farm_id=farm_id)
    warnings = []
    t = fetch_one("SELECT earliest_harvest_date FROM crop_treatments WHERE treatment_id = %s", (tid,))
    if t["earliest_harvest_date"]:
        early = fetch_all("SELECT harvest_date FROM harvest_records WHERE cycle_id = %s AND deleted_at IS NULL AND harvest_date >= %s AND harvest_date < %s", (d["cycle_id"], d["treatment_date"], t["earliest_harvest_date"]))
        if early:
            warnings.append(f"A harvest recorded on {early[0]['harvest_date']} falls inside this treatment's pre-harvest interval (safe from {t['earliest_harvest_date']}). Check the produce before sale.")
    limit = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'resistance_warning_after'")
    limit = int(limit["setting_value"]) if limit else 3
    if d["treatment_type"] == "CHEMICAL":
        n = ch.resistance_count(d["cycle_id"], d.get("active_ingredient"))
        if n >= limit:
            warnings.append(f"{d['active_ingredient']} has now been applied {n} times in this cycle. Rotate to a product with a different mode of action to delay resistance.")
    if not label_followed:
        warnings.append("The label instructions were not followed. This is recorded in the audit trail.")
    out = fetch_one(_TREAT_SELECT + "WHERE t.treatment_id = %s", (tid,))
    out["interval_running"], out["label_followed"] = bool(out["interval_running"]), bool(out["label_followed"])
    out["safety_note"] = SAFETY_NOTE
    if warnings:
        out["warnings"] = warnings
    return created(out, "Treatment recorded")


@bp.get("/treatments")
@jwt_required
def list_treatments():
    """GET /api/v1/treatments?farm_id=&cycle_id=&scouting_id=&type=&interval_running=true&date_from=&date_to=&page=&per_page=&sort_by=treatment_date|created_at"""
    marks, ids = in_clause(requested_farm_scope("treatments.view"))
    where, params = [f"t.farm_id IN ({marks})", "t.deleted_at IS NULL"], list(ids)
    for arg, col in (("cycle_id", "t.cycle_id"), ("scouting_id", "t.scouting_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("type"):
        where.append("t.treatment_type = %s"); params.append(parse_enum_arg("type", T_TYPES))
    if request.args.get("interval_running", "").lower() == "true":
        where.append("t.earliest_harvest_date > CURDATE()")
    if parse_date_arg("date_from"):
        where.append("t.treatment_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("t.treatment_date <= %s"); params.append(parse_date_arg("date_to"))
    items, meta = paginate(_TREAT_SELECT + "WHERE " + " AND ".join(where), params, {"treatment_date": "t.treatment_date", "created_at": "t.created_at"}, "treatment_date", "t.treatment_id", default_dir="desc")
    for i in items:
        i["interval_running"], i["label_followed"] = bool(i["interval_running"]), bool(i["label_followed"])
    return success(items, "Treatments retrieved", meta=meta)


@bp.get("/treatments/<treatment_id>")
@jwt_required
def get_treatment(treatment_id):
    """GET /api/v1/treatments/{treatment_id}"""
    tid = validate_uuid_arg(treatment_id, "treatment_id")
    require_entity_permission("treatment", tid, "treatments.view")
    out = fetch_one(_TREAT_SELECT + "WHERE t.treatment_id = %s AND t.deleted_at IS NULL", (tid,))
    out["interval_running"], out["label_followed"] = bool(out["interval_running"]), bool(out["label_followed"])
    return success(out, "Treatment retrieved")


# scouting photos use the shared upload endpoint
from app.routes.upload_routes import IMG, register_entity_rule          # noqa: E402
register_entity_rule("SCOUTING", dict(farm_sql="SELECT farm_id FROM crop_scouting_records WHERE scouting_id = %s AND deleted_at IS NULL", perms=("scouting.create", "scouting.update"),
                                      photo=("crop_scouting_records", "scouting_id", "photograph"), allowed=IMG))
