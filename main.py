import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List
from uuid import uuid4
from fastapi.staticfiles
 import StaticFiles
from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from gs1_verifier import parse_gs1_element_string
from snm_engine import SerialNumberRange
from master_data import get_all_products, add_product
from epcis_processor import PackagingHierarchy
from epcis_exporter import generate_epcis_12_xml, generate_single_event_xml
from epcis_parser import parse_epcis_xml

app = FastAPI(title="PharmaTrace AI")

# Initialize engines
snm_range = SerialNumberRange(range_id="RNG-US-001", gtin="07501200000027")
hierarchy = PackagingHierarchy()

EVENTS_FILE = Path("attp_events.json")
event_log_store: dict = {}

# In-memory index populated by uploaded EPCIS XML files
serial_index_store: dict = {}
ingested_products_store: list = []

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
    await manager.broadcast({
        "type": "SNM_GENERATE",
        "result": result,
        "timestamp": timestamp,
    })
    return result

# Master Data Endpoints (Phase A: Stage 1–3)
@app.get("/api/products")
def list_products():
    return {"products": get_all_products()}

@app.post("/api/products")
async def create_product(req: ProductRequest):
    product = add_product(req.gtin, req.name, req.country)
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

    # Index all parsed serials and products in memory for fast VRS search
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

    from fastapi.staticfiles import StaticFiles

app.mount("/static", StaticFiles(directory="."), name="static")