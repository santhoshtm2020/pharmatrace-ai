import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("pharmatrace.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript("""
    -- 1. MASTER DATA
    CREATE TABLE IF NOT EXISTS md_business_partner (
        bp_number TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role_type TEXT NOT NULL,
        gln TEXT UNIQUE,
        gcp TEXT,
        status TEXT DEFAULT 'ACTIVE',
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS md_location (
        loc_number TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        loc_type TEXT NOT NULL,
        gln TEXT,
        gln_ext TEXT DEFAULT '0',
        sgln TEXT,
        bp_number TEXT,
        status TEXT DEFAULT 'ACTIVE',
        FOREIGN KEY (bp_number) REFERENCES md_business_partner(bp_number)
    );

    CREATE TABLE IF NOT EXISTS md_trade_item (
        gtin TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        country TEXT NOT NULL DEFAULT 'US',
        serialization_type TEXT DEFAULT 'SERIALIZED_TRACED',
        snm_type TEXT DEFAULT 'X',
        profile_key TEXT,
        range_def_id TEXT,
        status TEXT DEFAULT 'ACTIVE',
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS md_system (
        sys_name TEXT PRIMARY KEY,
        description TEXT,
        sys_type TEXT DEFAULT 'PACK_LINE',
        bp_number TEXT,
        comm_type TEXT DEFAULT 'WEB_SERVICE',
        max_per_request INTEGER DEFAULT 1000,
        allow_all_gtin INTEGER DEFAULT 1,
        status TEXT DEFAULT 'ACTIVE',
        FOREIGN KEY (bp_number) REFERENCES md_business_partner(bp_number)
    );

    -- 2. SERIAL NUMBER MANAGEMENT (SNM)
    CREATE TABLE IF NOT EXISTS snr_profile (
        profile_key TEXT PRIMARY KEY,
        sn_length INTEGER DEFAULT 12,
        sn_type TEXT DEFAULT 'ALNUM_UPPER',
        rand_mode TEXT DEFAULT '1:100',
        uniqueness_scope TEXT DEFAULT 'BY_GTIN',
        reuse_horizon INTEGER DEFAULT 5
    );

    CREATE TABLE IF NOT EXISTS snr_range_def (
        range_def_id TEXT PRIMARY KEY,
        version INTEGER DEFAULT 1,
        origin TEXT DEFAULT 'INTERNAL',
        profile_key TEXT,
        sn_from TEXT,
        sn_to TEXT,
        max_numbers INTEGER DEFAULT 1000000,
        status TEXT DEFAULT 'ACTIVE',
        expiry_date TEXT,
        FOREIGN KEY (profile_key) REFERENCES snr_profile(profile_key)
    );

    CREATE TABLE IF NOT EXISTS snr_range (
        range_id TEXT PRIMARY KEY,
        range_def_id TEXT NOT NULL,
        version INTEGER DEFAULT 1,
        sn_from TEXT,
        sn_to TEXT,
        range_type TEXT DEFAULT 'LIST',
        sent_count INTEGER DEFAULT 0,
        comm_count INTEGER DEFAULT 0,
        lost_count INTEGER DEFAULT 0,
        fill_pct REAL DEFAULT 0.0,
        alert_level INTEGER DEFAULT 80,
        status TEXT DEFAULT 'ACTIVE',
        FOREIGN KEY (range_def_id) REFERENCES snr_range_def(range_def_id)
    );

    CREATE TABLE IF NOT EXISTS snr_serial (
        serial TEXT PRIMARY KEY,
        range_id TEXT NOT NULL,
        gtin TEXT,
        gcp TEXT,
        sys_name TEXT,
        status INTEGER DEFAULT 0, -- 0=Created, 1=Assigned/Sent, 2=Commissioned, 3=Lost
        updated_at TEXT NOT NULL,
        FOREIGN KEY (range_id) REFERENCES snr_range(range_id)
    );

    -- 3. REPOSITORY BROWSER (OBJECTS, EVENTS, REPORTING, AUTH)
    CREATE TABLE IF NOT EXISTS repo_lot (
        lgtin_id TEXT PRIMARY KEY,
        gtin TEXT NOT NULL,
        lot_no TEXT NOT NULL,
        mfg_date TEXT,
        exp_date TEXT,
        disposition TEXT DEFAULT 'active',
        produced_qty INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS repo_object (
        epc_uri TEXT PRIMARY KEY,
        gs1_string TEXT,
        obj_type TEXT NOT NULL, -- SGTIN | SSCC
        gtin TEXT,
        serial TEXT,
        lot_no TEXT,
        parent_epc TEXT,
        biz_location TEXT,
        pack_status TEXT DEFAULT 'UNPACKED',
        logistic_status TEXT DEFAULT 'COMMISSIONED',
        disposition TEXT DEFAULT 'active',
        status TEXT DEFAULT 'ACTIVE',
        updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS repo_event (
        event_id TEXT PRIMARY KEY,
        event_type TEXT NOT NULL, -- ObjectEvent | AggregationEvent | TransactionEvent | TransformationEvent
        action TEXT,              -- ADD | DELETE | OBSERVE
        event_time_utc TEXT NOT NULL,
        biz_step TEXT,
        disposition TEXT,
        read_point TEXT,
        biz_location TEXT,
        source_dest TEXT
    );

    CREATE TABLE IF NOT EXISTS repo_event_object (
        event_id TEXT NOT NULL,
        epc_uri TEXT NOT NULL,
        is_parent INTEGER DEFAULT 0,
        native_flag TEXT DEFAULT 'X', -- X=Direct, ''=Inferred, L=Late
        PRIMARY KEY (event_id, epc_uri),
        FOREIGN KEY (event_id) REFERENCES repo_event(event_id),
        FOREIGN KEY (epc_uri) REFERENCES repo_object(epc_uri)
    );

    CREATE TABLE IF NOT EXISTS repo_reporting_event (
        rep_event_id TEXT PRIMARY KEY,
        event_id TEXT NOT NULL,
        rule_type TEXT NOT NULL,
        country_group TEXT DEFAULT 'US',
        status TEXT DEFAULT 'CREATED',
        wait_batch_release INTEGER DEFAULT 0,
        wait_user_approval INTEGER DEFAULT 0,
        xml_payload TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (event_id) REFERENCES repo_event(event_id)
    );

    CREATE TABLE IF NOT EXISTS repo_biz_transaction (
        trn_code TEXT PRIMARY KEY,
        trn_type TEXT NOT NULL,
        doc_no TEXT NOT NULL,
        gln TEXT,
        status TEXT DEFAULT 'INITIALLY_INTEGRATED',
        summary_status TEXT DEFAULT 'CREATED'
    );

    CREATE TABLE IF NOT EXISTS repo_auth_request (
        auth_id TEXT PRIMARY KEY,
        auth_time TEXT NOT NULL,
        sys_name TEXT,
        object_code TEXT NOT NULL,
        sgtin_ok INTEGER,
        lgtin_ok INTEGER,
        exp_ok INTEGER,
        result TEXT NOT NULL -- OK | NOT_OK
    );
    """)

    # Seed default SAP ATTP demo master data (runs only once if empty)
    now = datetime.now(timezone.utc).isoformat()
    cur.execute("SELECT COUNT(*) FROM md_business_partner")
    if cur.fetchone()[0] == 0:
        cur.execute(
            "INSERT INTO md_business_partner VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("BP-0001", "PharmaTrace Own Org", "OWN_ORG", "0750120000001", "0750120", "ACTIVE", now),
        )
        cur.execute(
            "INSERT INTO md_business_partner VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("BP-0002", "McKesson Corporation", "WHOLESALER", "0395372000001", "0395372", "ACTIVE", now),
        )
        cur.execute(
            "INSERT INTO md_location VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("PL01", "Bengaluru Mfg Plant 01", "PLANT", "0750120000001", "0", "urn:epc:id:sgln:0750120.00001.0", "BP-0001", "ACTIVE"),
        )
        cur.execute(
            "INSERT INTO md_system VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("LINE_01", "Packaging Line 01", "PACK_LINE", "BP-0001", "WEB_SERVICE", 1000, 1, "ACTIVE"),
        )
        cur.execute(
            "INSERT INTO snr_profile VALUES (?, ?, ?, ?, ?, ?)",
            ("PROF_US_SGTIN", 12, "ALNUM_UPPER", "1:100", "BY_GTIN", 5),
        )
        cur.execute(
            "INSERT INTO snr_range_def VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("RD-US-001", 1, "INTERNAL", "PROF_US_SGTIN", "000000000001", "999999999999", 1000000, "ACTIVE", "2027-12-31"),
        )
        cur.execute(
            "INSERT INTO snr_range VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("RNG-US-001", "RD-US-001", 1, "000000000001", "000000100000", "LIST", 0, 0, 0, 0.0, 80, "ACTIVE"),
        )
        cur.execute(
            "INSERT INTO md_trade_item VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("07501200000027", "Amoxicillin 500mg", "US", "SERIALIZED_TRACED", "X", "PROF_US_SGTIN", "RD-US-001", "ACTIVE", now),
        )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("SQLite database initialized: pharmatrace.db")