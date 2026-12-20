from datetime import datetime, timezone
from uuid import uuid4
from xml.sax.saxutils import escape


def _build_master_data_xml(
    company_prefix: str = "030378",
    item_ref: str = "0003201",
    ndc: str = "00378003201",
    manufacturer: str = "Mylan",
    product_name: str = "Metoprolol Tartrate 50mg T 100s",
    dosage_form: str = "Tablet",
    strength: str = "50 mg",
    net_content: str = "100",
    destination: str = "McKesson Corporation",
) -> str:
    return f"""    <SAPHeaderExtension>
      <SAPQueueMessageSender>PAR_US_{escape(company_prefix)}0000025</SAPQueueMessageSender>
    </SAPHeaderExtension>
    <extension>
      <EPCISMasterData>
        <VocabularyList>
          <Vocabulary type="urn:epcglobal:epcis:vtype:EPCClass">
            <VocabularyElementList>
              <VocabularyElement id="urn:epc:idpat:sgtin:{escape(company_prefix)}.{escape(item_ref)}.*">
                <attribute id="urn:epcglobal:cbv:mda#additionalTradeItemIdentificationTypeCode">FDA_NDC_11</attribute>
                <attribute id="urn:epcglobal:cbv:mda#additionalTradeItemIdentification">{escape(ndc)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#manufacturerOfTradeItemPartyName">{escape(manufacturer)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#regulatedProductName">{escape(product_name)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#dosageFormType">{escape(dosage_form)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#strengthDescription">{escape(strength)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#netContentDescription">{escape(net_content)}</attribute>
              </VocabularyElement>
            </VocabularyElementList>
          </Vocabulary>
          <Vocabulary type="urn:epcglobal:epcis:vtype:Location">
            <VocabularyElementList>
              <VocabularyElement id="urn:epc:id:sgln:{escape(company_prefix)}.000002.0">
                <attribute id="urn:epcglobal:cbv:mda#name">Mylan Distribution Center Greensboro DC</attribute>
                <attribute id="urn:epcglobal:cbv:mda#streetAddressOne">2898 Manufacturers Rd</attribute>
                <attribute id="urn:epcglobal:cbv:mda#city">Greensboro</attribute>
                <attribute id="urn:epcglobal:cbv:mda#state">NC</attribute>
                <attribute id="urn:epcglobal:cbv:mda#postalCode">27406-4600</attribute>
                <attribute id="urn:epcglobal:cbv:mda#countryCode">US</attribute>
              </VocabularyElement>
              <VocabularyElement id="urn:epc:id:sgln:0010939.00000.0">
                <attribute id="urn:epcglobal:cbv:mda#name">{escape(destination)}</attribute>
                <attribute id="urn:epcglobal:cbv:mda#streetAddressOne">Accounts Payable Dept.</attribute>
                <attribute id="urn:epcglobal:cbv:mda#city">San Francisco</attribute>
                <attribute id="urn:epcglobal:cbv:mda#state">CA</attribute>
                <attribute id="urn:epcglobal:cbv:mda#postalCode">94104-5203</attribute>
                <attribute id="urn:epcglobal:cbv:mda#countryCode">US</attribute>
              </VocabularyElement>
            </VocabularyElementList>
          </Vocabulary>
        </VocabularyList>
      </EPCISMasterData>
    </extension>"""


def generate_epcis_12_xml(
    sscc: str,
    child_serials: list,
    destination: str,
    delivery_no: str,
    company_prefix: str = "030378",
    item_ref: str = "0003201",
    lot: str = "BATCH001",
    expiry: str = "2028-12-31",
) -> str:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    msg_id = uuid4().hex.upper()

    epc_tags = "\n".join(
        f"          <epc>urn:epc:id:sgtin:{company_prefix}.{item_ref}.{escape(sn)}</epc>"
        for sn in child_serials
    )
    master_data_xml = _build_master_data_xml(
        company_prefix=company_prefix,
        item_ref=item_ref,
        destination=destination,
    )

    return f"""<?xml version="1.0"?>
<n0:EPCISDocument schemaVersion="1.2" creationDate="{now_iso}"
    xmlns:n0="urn:epcglobal:epcis:xsd:1"
    xmlns:n1="http://www.unece.org/cefact/namespaces/StandardBusinessDocumentHeader">
  <EPCISHeader>
    <n1:StandardBusinessDocumentHeader>
      <n1:HeaderVersion>1.0</n1:HeaderVersion>
      <n1:Sender>
        <n1:Identifier Authority="SGLN">urn:epc:id:sgln:{company_prefix}.000002.0</n1:Identifier>
      </n1:Sender>
      <n1:Receiver>
        <n1:Identifier Authority="SGLN">urn:epc:id:sgln:0010939.00000.0</n1:Identifier>
      </n1:Receiver>
      <n1:DocumentIdentification>
        <n1:Standard>EPCglobal</n1:Standard>
        <n1:TypeVersion>1.0</n1:TypeVersion>
        <n1:InstanceIdentifier>{msg_id}</n1:InstanceIdentifier>
        <n1:Type>Events</n1:Type>
        <n1:CreationDateAndTime>{now_iso}</n1:CreationDateAndTime>
      </n1:DocumentIdentification>
    </n1:StandardBusinessDocumentHeader>
{master_data_xml}
    <gs1ushc:dscsaTransactionStatement xmlns:gs1ushc="http://epcis.gs1us.org/hc/ns">
      <gs1ushc:affirmTransactionStatement>true</gs1ushc:affirmTransactionStatement>
      <gs1ushc:legalNotice>Seller has complied with each applicable subsection of FDCA Sec. 581(27)(A)-(G).</gs1ushc:legalNotice>
    </gs1ushc:dscsaTransactionStatement>
  </EPCISHeader>
  <EPCISBody>
    <EventList>
      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
{epc_tags}
        </epcList>
        <action>ADD</action>
        <bizStep>urn:epcglobal:cbv:bizstep:commissioning</bizStep>
        <disposition>urn:epcglobal:cbv:disp:active</disposition>
        <extension>
          <ilmd>
            <cbvmda:lotNumber xmlns:cbvmda="urn:epcglobal:cbv:mda">{escape(lot)}</cbvmda:lotNumber>
            <cbvmda:itemExpirationDate xmlns:cbvmda="urn:epcglobal:cbv:mda">{escape(expiry)}</cbvmda:itemExpirationDate>
          </ilmd>
        </extension>
      </ObjectEvent>
      <AggregationEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <parentID>urn:epc:id:sscc:{escape(sscc)}</parentID>
        <childEPCs>
{epc_tags}
        </childEPCs>
        <action>ADD</action>
        <bizStep>urn:epcglobal:cbv:bizstep:packing</bizStep>
        <disposition>urn:epcglobal:cbv:disp:in_progress</disposition>
      </AggregationEvent>
      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
          <epc>urn:epc:id:sscc:{escape(sscc)}</epc>
        </epcList>
        <action>OBSERVE</action>
        <bizStep>urn:epcglobal:cbv:bizstep:shipping</bizStep>
        <disposition>urn:epcglobal:cbv:disp:in_transit</disposition>
        <bizTransactionList>
          <bizTransaction type="urn:epcglobal:cbv:btt:desadv">{escape(delivery_no)}</bizTransaction>
        </bizTransactionList>
        <destinationList>
          <destination type="urn:epcglobal:cbv:sdt:owning_party">{escape(destination)}</destination>
        </destinationList>
      </ObjectEvent>
    </EventList>
  </EPCISBody>
</n0:EPCISDocument>"""


def generate_single_event_xml(event_type: str, result: dict, timestamp: str = "") -> str:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    msg_id = uuid4().hex.upper()
    company_prefix = "030378"
    item_ref = "0003201"
    dest = str(result.get("destination", "McKesson Corporation"))

    master_data_xml = _build_master_data_xml(
        company_prefix=company_prefix,
        item_ref=item_ref,
        destination=dest,
    )

    if event_type == "SNM_GENERATE":
        serials = result.get("serials", [])
        epc_tags = "\n".join(
            f"          <epc>urn:epc:id:sgtin:{company_prefix}.{item_ref}.{escape(sn)}</epc>"
            for sn in serials
        )
        event_body = f"""      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
{epc_tags}
        </epcList>
        <action>ADD</action>
        <bizStep>urn:epcglobal:cbv:bizstep:commissioning</bizStep>
        <disposition>urn:epcglobal:cbv:disp:active</disposition>
      </ObjectEvent>"""

    elif event_type == "AGGREGATION_PACK":
        sscc = str(result.get("parent_sscc", ""))
        children = result.get("children", [])
        epc_tags = "\n".join(
            f"          <epc>urn:epc:id:sgtin:{company_prefix}.{item_ref}.{escape(sn)}</epc>"
            for sn in children
        )
        event_body = f"""      <AggregationEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <parentID>urn:epc:id:sscc:{escape(sscc)}</parentID>
        <childEPCs>
{epc_tags}
        </childEPCs>
        <action>ADD</action>
        <bizStep>urn:epcglobal:cbv:bizstep:packing</bizStep>
        <disposition>urn:epcglobal:cbv:disp:in_progress</disposition>
      </AggregationEvent>"""

    elif event_type == "DECOMMISSION":
        sn = str(result.get("serial", ""))
        reason = str(result.get("reason", "DAMAGED"))
        event_body = f"""      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
          <epc>urn:epc:id:sgtin:{company_prefix}.{item_ref}.{escape(sn)}</epc>
        </epcList>
        <action>DELETE</action>
        <bizStep>urn:epcglobal:cbv:bizstep:decommissioning</bizStep>
        <disposition>urn:epcglobal:cbv:disp:destroyed</disposition>
        <extension>
          <reason>{escape(reason)}</reason>
        </extension>
      </ObjectEvent>"""

    elif event_type == "SHIPMENT_DISPATCHED":
        sscc = str(result.get("sscc", ""))
        deliv = str(result.get("delivery_no", "DEL-001"))
        event_body = f"""      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
          <epc>urn:epc:id:sscc:{escape(sscc)}</epc>
        </epcList>
        <action>OBSERVE</action>
        <bizStep>urn:epcglobal:cbv:bizstep:shipping</bizStep>
        <disposition>urn:epcglobal:cbv:disp:in_transit</disposition>
        <bizTransactionList>
          <bizTransaction type="urn:epcglobal:cbv:btt:desadv">{escape(deliv)}</bizTransaction>
        </bizTransactionList>
        <destinationList>
          <destination type="urn:epcglobal:cbv:sdt:owning_party">{escape(dest)}</destination>
        </destinationList>
      </ObjectEvent>"""

    else:
        sn = str(result.get("serial") or result.get("gtin") or "EVENT")
        event_body = f"""      <ObjectEvent>
        <eventTime>{now_iso}</eventTime>
        <eventTimeZoneOffset>+00:00</eventTimeZoneOffset>
        <epcList>
          <epc>urn:epc:id:sgtin:{company_prefix}.{item_ref}.{escape(sn)}</epc>
        </epcList>
        <action>OBSERVE</action>
        <bizStep>urn:epcglobal:cbv:bizstep:inspecting</bizStep>
        <disposition>urn:epcglobal:cbv:disp:active</disposition>
      </ObjectEvent>"""

    return f"""<?xml version="1.0"?>
<n0:EPCISDocument schemaVersion="1.2" creationDate="{now_iso}"
    xmlns:n0="urn:epcglobal:epcis:xsd:1"
    xmlns:n1="http://www.unece.org/cefact/namespaces/StandardBusinessDocumentHeader">
  <EPCISHeader>
    <n1:StandardBusinessDocumentHeader>
      <n1:HeaderVersion>1.0</n1:HeaderVersion>
      <n1:Sender>
        <n1:Identifier Authority="SGLN">urn:epc:id:sgln:{company_prefix}.000002.0</n1:Identifier>
      </n1:Sender>
      <n1:Receiver>
        <n1:Identifier Authority="SGLN">urn:epc:id:sgln:0010939.00000.0</n1:Identifier>
      </n1:Receiver>
      <n1:DocumentIdentification>
        <n1:Standard>EPCglobal</n1:Standard>
        <n1:TypeVersion>1.0</n1:TypeVersion>
        <n1:InstanceIdentifier>{msg_id}</n1:InstanceIdentifier>
        <n1:Type>Events</n1:Type>
        <n1:CreationDateAndTime>{now_iso}</n1:CreationDateAndTime>
      </n1:DocumentIdentification>
    </n1:StandardBusinessDocumentHeader>
{master_data_xml}
  </EPCISHeader>
  <EPCISBody>
    <EventList>
{event_body}
    </EventList>
  </EPCISBody>
</n0:EPCISDocument>"""