import xml.etree.ElementTree as ET
from typing import Dict, List


def _local_name(tag: str) -> str:
    """Strip XML namespace prefix like {urn:epcglobal:...}ObjectEvent -> ObjectEvent."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_epcis_xml(xml_bytes: bytes) -> Dict[str, object]:
    root = ET.fromstring(xml_bytes)

    sender = ""
    receiver = ""
    instance_id = ""
    products: List[Dict[str, str]] = []
    locations: List[Dict[str, str]] = []
    total_events = 0
    total_serials = 0
    sample_serials: List[str] = []
    event_summary: Dict[str, int] = {}
    serial_index: Dict[str, Dict[str, str]] = {}

    for elem in root.iter():
        name = _local_name(elem.tag)

        if name == "Sender":
            for child in elem.iter():
                if _local_name(child.tag) == "Identifier" and child.text:
                    sender = child.text.strip()
        elif name == "Receiver":
            for child in elem.iter():
                if _local_name(child.tag) == "Identifier" and child.text:
                    receiver = child.text.strip()
        elif name == "InstanceIdentifier" and elem.text and not instance_id:
            instance_id = elem.text.strip()

        # Master Data Vocabularies
        elif name == "VocabularyElement":
            ve_id = elem.attrib.get("id", "")
            attrs: Dict[str, str] = {}
            for attr in elem:
                if _local_name(attr.tag) == "attribute":
                    key = attr.attrib.get("id", "").split("#")[-1]
                    if key and attr.text:
                        attrs[key] = attr.text.strip()

            if "regulatedProductName" in attrs:
                products.append({
                    "id": ve_id,
                    "name": attrs.get("regulatedProductName", ""),
                    "ndc": attrs.get("additionalTradeItemIdentification", ""),
                    "manufacturer": attrs.get("manufacturerOfTradeItemPartyName", ""),
                })
            elif "city" in attrs and "name" in attrs:
                locations.append({
                    "id": ve_id,
                    "name": attrs.get("name", ""),
                    "city": attrs.get("city", ""),
                    "state": attrs.get("state", ""),
                })

        # Events
        elif name in ("ObjectEvent", "AggregationEvent", "TransactionEvent"):
            total_events += 1
            event_summary[name] = event_summary.get(name, 0) + 1

            parent_id = ""
            biz_step = ""
            event_time = ""

            for sub in elem:
                sub_name = _local_name(sub.tag)
                if sub_name == "parentID" and sub.text:
                    parent_id = sub.text.strip().split(":")[-1]
                elif sub_name == "bizStep" and sub.text:
                    biz_step = sub.text.strip().split(":")[-1]
                elif sub_name == "eventTime" and sub.text:
                    event_time = sub.text.strip()

            for sub in elem.iter():
                if _local_name(sub.tag) == "epc" and sub.text:
                    epc = sub.text.strip()
                    sn = epc.split(".")[-1]
                    total_serials += 1
                    if len(sample_serials) < 6:
                        sample_serials.append(sn)

                    serial_index[sn] = {
                        "epc": epc,
                        "event_type": name,
                        "biz_step": biz_step or "unknown",
                        "parent_sscc": parent_id,
                        "event_time": event_time,
                    }

    return {
        "instance_id": instance_id,
        "sender": sender,
        "receiver": receiver,
        "product_count": len(products),
        "location_count": len(locations),
        "products_preview": products[:5],
        "all_products": products,
        "locations_preview": locations[:4],
        "total_events": total_events,
        "event_summary": event_summary,
        "total_serials": total_serials,
        "sample_serials": sample_serials,
        "serial_index": serial_index,
    }