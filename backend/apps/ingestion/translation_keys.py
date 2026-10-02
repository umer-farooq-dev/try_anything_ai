"""Ingestion labels for the console: one key per enum value (`ingestion.<enum>.<VALUE>`)."""

from . import enums

_ENUMS = {
    "source_type": enums.SourceType,
    "source_status": enums.SourceStatus,
    "ship_scope": enums.ShipScope,
    "run_kind": enums.RunKind,
    "run_status": enums.RunStatus,
    "dead_letter_reason": enums.DeadLetterReason,
    "dead_letter_status": enums.DeadLetterStatus,
    "alert_kind": enums.AlertKind,
}

KEYS = {f"ingestion.{name}.{value}": str(label) for name, choices in _ENUMS.items() for value, label in choices.choices}
KEYS["ingestion.adapter.google_feed"] = "Google Merchant feed (CSV, TSV, XML)"
KEYS |= {  # website spiders (scrapers/spiders), offered on the source form
    "ingestion.spider.jsonld": "Website with schema.org JSON-LD",
    "ingestion.spider.microdata": "Website with schema.org microdata / RDFa",
    "ingestion.spider.shopify": "Shopify store",
}
