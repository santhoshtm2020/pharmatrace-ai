import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from database import get_conn, init_db
from gs1_verifier import parse_gs1_element_string
from snm_engine import SerialNumberRange
from master_data import get_all_products, add_product
from epcis_processor import PackagingHierarchy
from epcis_exporter import generate_epcis_12_xml, generate_single_event_xml
from epcis_parser import parse_epcis_xml

app = FastAPI(title="PharmaTrace AI")

# Initialize SQLite database (mirrors SAP ATTP core tables)
init_db()

# Initialize engines
snm_range = SerialNumberRange(range_id="RNG-US-001", gtin="07501200000027")
hierarchy = PackagingHierarchy()

EVENTS_FILE = Path("attp_events.json")
event_log_store: dict = {}

# In-memory index populated by uploaded EPCIS XML files
serial_index_store: dict = {}
ingested_products_store: list = []

ALLOWED_COCKPIT_TABLES = {
    "md_business_partner",
    "md_location",
    "md_trade_item",
    "md_system",
    "snr_profile",
    "snr_range_def",
    "snr_range",
    "snr_serial",
    "repo_lot",
    "repo_object",
    "repo_event",
    "repo_event_object",
    "repo_reporting_event",
    "repo_biz_transaction",
    "repo_auth_request",
}


def load_events():
    global event_log_store
    if EVENTS_FILE.exists():
        try:
            event_log_store = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            event_log_store = {}


def save_events():
    EVENTS_FILE.write_text(json.dumps(event_log_store, indent=2), encoding="utf-8")


load_events()


def log_repo_event(event_id: str, event_type: str, action: str, biz_step: str, disposition: str, read_point: str = "urn:epc:id:sgln:0750120.00001.0"):
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO repo_event
            (event_id, event_type, action, event_time_utc, biz_step, disposition, read_point, biz_location, source_dest)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                event_type,
                action,
                datetime.now(timezone.utc).isoformat(),
                biz_step,
                disposition,
                read_point,
                read_point,
                "",
            ),
        )
        conn.commit()
    finally:
        conn.close()


# WebSocket Connection Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        event_id = uuid4().hex[:8].upper()
        message["event_id"] = event_id
        event_log_store[event_id] = message
        save_events()
        for connection in self.active_connections:
            await connection.send_json(message)


manager = ConnectionManager()


# Request Models
class VerifyRequest(BaseModel):
    barcode: str


class GenerateRequest(BaseModel):
    quantity: int = 5
    mode: str = "randomized"


class ProductRequest(BaseModel):
    gtin: str
    name: str
    country: str


class PackRequest(BaseModel):
    parent_sscc: str
    child_serials: List[str]


class DecommissionRequest(BaseModel):
    serial: str
    reason: str
    note: str = ""


class ShipRequest(BaseModel):
    sscc: str
    destination: str
    delivery_no: str


# Routes
@app.get("/")
def serve_dashboard():
    return FileResponse("dashboard.html")


@app.get("/api/events")
def list_events():
    return {"events": list(event_log_store.values())}


# Generic SAP ATTP Data Cockpit Table Viewer
@app.get("/api/cockpit/{table_name}")
def get_cockpit_table(table_name: str):
    if table_name not in ALLOWED_COCKPIT_TABLES:
        raise HTTPException(status_code=400, detail="Invalid cockpit table name")
    conn = get_conn()
    try:
        rows = conn.execute(f"SELECT * FROM {table_name} LIMIT 200").fetchall()
        return {"table": table_name, "count": len(rows), "rows": [dict(r) for r in rows]}
    finally:
        conn.close()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.post("/api/verify")
async def verify_barcode(req: VerifyRequest):
    result = parse_gs1_element_string(req.barcode)
    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

    # Save VRS Authentication Request in SQLite
    auth_id = uuid4().hex[:8].upper()
    conn = get_conn()
    try:
        is_valid = 1 if result.get("valid", True) else 0
        conn.execute(
            """
            INSERT INTO repo_auth_request (auth_id, auth_time, sys_name, object_code, sgtin_ok, lgtin_ok, exp_ok, result)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (auth_id, datetime.now(timezone.utc).isoformat(), "LINE_01", req.barcode, is_valid, is_valid, is_valid, "OK" if is_valid else "NOT_OK"),
        )
        conn.commit()
    finally:
        conn.close()

    await manager.broadcast({
        "type": "VERIFY_BARCODE",
        "result": result,
        "timestamp": timestamp,
    })
    return result


@app.post("/api/snm/generate")
async def generate_serials(req: GenerateRequest):
    result = snm_range.generate(quantity=req.quantity, mode=req.mode)
    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    now_iso = datetime.now(timezone.utc).isoformat()

    # Persist generated serials to snr_serial
    conn = get_conn()
    try:
        for sn in result.get("serials", []):
            conn.execute(
                """
                INSERT OR IGNORE INTO snr_serial (serial, range_id, gtin, gcp, sys_name, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sn, result.get("range_id", "RNG-US-001"), "07501200000027", "0750120", "LINE_01", 1, now_iso),
            )
        conn.execute(
            "UPDATE snr_range SET sent_count = sent_count + ?, fill_pct = ? WHERE range_id = ?",
            (result.get("count", 0), result.get("fill_pct", 0.0), result.get("range_id", "RNG-US-001")),
        )
        conn.commit()
    finally:
        conn.close()

    await manager.broadcast({
        "type": "SNM_GENERATE",
        "result": result,
        "timestamp": timestamp,
    })
    return result


# Master Data Endpoints (Phase A: Stage 1–3)
@app.get("/api/products")
def list_products():
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT gtin, description AS name, country, status FROM md_trade_item ORDER BY created_at DESC"
        ).fetchall()
        if rows:
            return {"products": [dict(r) for r in rows]}
    finally:
        conn.close()
    return {"products": get_all_products()}


@app.post("/api/products")
async def create_product(req: ProductRequest):
    product = add_product(req.gtin, req.name, req.country)
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO md_trade_item
            (gtin, description, country, serialization_type, snm_type, profile_key, range_def_id, status, created_at)
            VALUES (?, ?, ?, 'SERIALIZED_TRACED', 'X', 'PROF_US_SGTIN', 'RD-US-001', 'ACTIVE', ?)
            """,
            (req.gtin.strip(), req.name.strip(), req.country.strip().upper(), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    await manager.broadcast({
        "type": "PRODUCT_CREATED",
        "result": product,
        "timestamp": timestamp,
    })
    return product


# Aggregation Endpoints (Phase B: Stage 12)
@app.get("/api/aggregation")
def list_hierarchy():
    return {"hierarchy": hierarchy.get_all()}


@app.post("/api/aggregation/pack")
async def pack_serials(req: PackRequest):
    result = hierarchy.pack(req.parent_sscc, req.child_serials)
    now_iso = datetime.now(timezone.utc).isoformat()
    evt_id = uuid4().hex[:8].upper()
    parent_epc = f"urn:epc:id:sscc:{req.parent_sscc.strip()}"

    log_repo_event(evt_id, "AggregationEvent", "ADD", "packing", "active")

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO repo_object
            (epc_uri, gs1_string, obj_type, gtin, serial, lot_no, parent_epc, biz_location, pack_status, logistic_status, disposition, status, updated_at)
            VALUES (?, ?, 'SSCC', NULL, ?, NULL, NULL, 'PL01', 'PACKED', 'COMMISSIONED', 'active', 'ACTIVE', ?)
            """,
            (parent_epc, f"(00){req.parent_sscc.strip()}", req.parent_sscc.strip(), now_iso),
        )
        conn.execute(
            "INSERT OR IGNORE INTO repo_event_object (event_id, epc_uri, is_parent, native_flag) VALUES (?, ?, 1, 'X')",
            (evt_id, parent_epc),
        )
        for sn in req.child_serials:
            child_epc = f"urn:epc:id:sgtin:0750120.0000002.{sn.strip()}"
            conn.execute(
                """
                INSERT OR REPLACE INTO repo_object
                (epc_uri, gs1_string, obj_type, gtin, serial, lot_no, parent_epc, biz_location, pack_status, logistic_status, disposition, status, updated_at)
                VALUES (?, ?, 'SGTIN', '07501200000027', ?, NULL, ?, 'PL01', 'PACKED', 'COMMISSIONED', 'active', 'ACTIVE', ?)
                """,
                (child_epc, f"(01)07501200000027(21){sn.strip()}", sn.strip(), parent_epc, now_iso),
            )
            conn.execute(
                "INSERT OR IGNORE INTO repo_event_object (event_id, epc_uri, is_parent, native_flag) VALUES (?, ?, 0, 'X')",
                (evt_id, child_epc),
            )
            conn.execute("UPDATE snr_serial SET status = 2, updated_at = ? WHERE serial = ?", (now_iso, sn.strip()))
        conn.commit()
    finally:
        conn.close()

    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    await manager.broadcast({
        "type": "AGGREGATION_PACK",
        "result": result,
        "timestamp": timestamp,
    })
    return result


# Decommissioning Endpoints (Phase B: Stage 11)
@app.get("/api/decommission")
def list_decommissioned():
    return {"decommissioned": hierarchy.get_decommissioned()}


@app.post("/api/decommission")
async def decommission_serial(req: DecommissionRequest):
    result = hierarchy.decommission(req.serial, req.reason, req.note)
    now_iso = datetime.now(timezone.utc).isoformat()
    evt_id = uuid4().hex[:8].upper()
    epc = f"urn:epc:id:sgtin:0750120.0000002.{req.serial.strip()}"

    log_repo_event(evt_id, "ObjectEvent", "DELETE", "decommissioning", "inactive")

    conn = get_conn()
    try:
        conn.execute(
            "UPDATE repo_object SET disposition = 'inactive', status = 'INVALIDATED', parent_epc = NULL, pack_status = 'UNPACKED', updated_at = ? WHERE serial = ?",
            (now_iso, req.serial.strip()),
        )
        conn.execute(
            "UPDATE snr_serial SET status = 3, updated_at = ? WHERE serial = ?",
            (now_iso, req.serial.strip()),
        )
        conn.commit()
    finally:
        conn.close()

    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    await manager.broadcast({
        "type": "DECOMMISSION",
        "result": result,
        "timestamp": timestamp,
    })
    return result


# Warehouse Shipping Endpoints (Phase D: Stage 23–24)
@app.get("/api/shipments")
def list_shipments():
    return {"shipments": hierarchy.get_shipments()}


@app.post("/api/ship")
async def ship_case(req: ShipRequest):
    result = hierarchy.ship(req.sscc, req.destination, req.delivery_no)
    now_iso = datetime.now(timezone.utc).isoformat()
    evt_id = uuid4().hex[:8].upper()
    parent_epc = f"urn:epc:id:sscc:{req.sscc.strip()}"

    log_repo_event(evt_id, "ObjectEvent", "OBSERVE", "shipping", "in_transit")

    conn = get_conn()
    try:
        conn.execute(
            "UPDATE repo_object SET logistic_status = 'SHIPPED', disposition = 'in_transit', updated_at = ? WHERE epc_uri = ? OR parent_epc = ?",
            (now_iso, parent_epc, parent_epc),
        )
        conn.execute(
            "INSERT OR IGNORE INTO repo_biz_transaction (trn_code, trn_type, doc_no, gln, status, summary_status) VALUES (?, 'DELIVERY', ?, '0750120000001', 'CLOSED', 'CLOSED')",
            (f"urn:epcglobal:cbv:bt:0750120000001:{req.delivery_no.strip()}", req.delivery_no.strip()),
        )
        conn.commit()
    finally:
        conn.close()

    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    await manager.broadcast({
        "type": "SHIPMENT_DISPATCHED",
        "result": result,
        "timestamp": timestamp,
    })
    return result


# EPCIS 1.2 XML Upload, Auto-Index & Parser Endpoint
@app.post("/api/epcis/upload")
async def upload_epcis_xml(file: UploadFile = File(...)):
    xml_bytes = await file.read()
    parsed = parse_epcis_xml(xml_bytes)

    new_serials = parsed.pop("serial_index", {})
    all_products = parsed.pop("all_products", [])
    serial_index_store.update(new_serials)
    ingested_products_store.clear()
    ingested_products_store.extend(all_products)

    parsed["filename"] = file.filename or "uploaded.xml"
    parsed["indexed_serials_total"] = len(serial_index_store)

    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    await manager.broadcast({
        "type": "EPCIS_UPLOADED",
        "result": parsed,
        "timestamp": timestamp,
    })
    return parsed


# VRS-Style Serial Lookup across uploaded XMLs & local decommissioned list
@app.get("/api/epcis/search/{serial}")
def search_serial(serial: str):
    sn = serial.strip()
    decommissioned = hierarchy.get_decommissioned()

    if sn in decommissioned:
        return {
            "found": True,
            "serial": sn,
            "status": "DECOMMISSIONED",
            "details": decommissioned[sn],
        }

    if sn in serial_index_store:
        return {
            "found": True,
            "serial": sn,
            "status": "VERIFIED",
            "details": serial_index_store[sn],
        }

    return {
        "found": False,
        "serial": sn,
        "status": "UNKNOWN",
        "details": None,
    }


# EPCIS 1.2 XML Export — Full Shipment
@app.get("/api/epcis/export")
def export_epcis_xml(
    sscc: str,
    destination: str = "McKesson",
    delivery_no: str = "DEL-2026-001",
):
    child_serials = hierarchy.get_all().get(sscc.strip(), [])
    xml_content = generate_epcis_12_xml(
        sscc=sscc.strip(),
        child_serials=child_serials,
        destination=destination,
        delivery_no=delivery_no,
    )
    filename = f"EPCIS_{delivery_no}.xml"
    return Response(
        content=xml_content,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# EPCIS 1.2 XML Export — Single Event from Live Activity Log
@app.get("/api/epcis/export/event/{event_id}")
def export_single_event_xml(event_id: str):
    event = event_log_store.get(event_id.upper())
    if not event:
        return Response(
            content="<error>Event not found</error>",
            media_type="application/xml",
            status_code=404,
        )

    xml_content = generate_single_event_xml(
        event_type=event.get("type", ""),
        result=event.get("result", {}),
        timestamp=event.get("timestamp", ""),
    )
    filename = f"EPCIS_{event.get('type', 'EVENT')}_{event_id}.xml"
    return Response(
        content=xml_content,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Serve static assets (including bg.png)
app.mount("/static", StaticFiles(directory="."), name="static")