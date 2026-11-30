#!/usr/bin/env python3
"""
Standalone CLI for verifying the Sovereign eDNA Repository's Ed25519-signed,
SHA-256 hash-chained append-only governance ledger and exporting JSON / PDF audit reports.

Usage examples:
  python cli/verify_ledger.py --from-db
  python cli/verify_ledger.py --input docs/SAMPLE_LEDGER_EXPORT.json
  python cli/verify_ledger.py --from-db --export-json docs/SAMPLE_LEDGER_EXPORT.json --export-pdf docs/SAMPLE_AUDIT_REPORT.pdf
"""
import argparse
import json
from pathlib import Path
import sys

# Ensure backend root is importable when invoked from anywhere
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402

from app.database import Base, make_engine  # noqa: E402
from app.models import Community  # noqa: E402
from app.services.ledger import (  # noqa: E402
    export_ledger_bundle,
    generate_audit_pdf,
    verify_ledger_dicts,
)
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify Ed25519 signatures and SHA-256 hash chain of the Sovereign eDNA Ledger."
    )
    parser.add_argument(
        "--input",
        type=str,
        default=None,
        help="Path to an exported ledger JSON file to verify offline.",
    )
    parser.add_argument(
        "--from-db",
        action="store_true",
        help="Read ledger entries directly from DATABASE_URL.",
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="Optional override for DATABASE_URL when using --from-db.",
    )
    parser.add_argument(
        "--public-key",
        type=str,
        default=None,
        help="Optional path to trusted Ed25519 public key PEM file.",
    )
    parser.add_argument(
        "--export-json",
        type=str,
        default=None,
        help="Optional output path to save the verified JSON ledger bundle.",
    )
    parser.add_argument(
        "--export-pdf",
        type=str,
        default=None,
        help="Optional output path to save a human-readable PDF audit report.",
    )
    args = parser.parse_args(argv)

    trusted_pem = Path(args.public_key).read_text(encoding="utf-8") if args.public_key else None

    if args.input:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        entries = raw["entries"] if isinstance(raw, dict) and "entries" in raw else raw
        community_scope = (
            raw.get("community_scope", "Offline Ledger Export")
            if isinstance(raw, dict)
            else "Offline Ledger Export"
        )
        result = verify_ledger_dicts(entries, trusted_public_key_pem=trusted_pem)
        bundle = {
            "repository": "Sovereign eDNA Data Repository (Reference PoC — Non-Adopted Demo)",
            "community_scope": community_scope,
            "exported_at_utc": result["verified_at_utc"],
            "verification": result,
            "entries": entries,
        }
    elif args.from_db:
        eng = make_engine(args.database_url)
        Base.metadata.create_all(bind=eng)
        SessionCls = sessionmaker(bind=eng)
        with SessionCls() as db:
            comm = db.scalar(select(Community).limit(1))
            scope = comm.name if comm else "Sovereign eDNA Repository"
            bundle = export_ledger_bundle(db, community_name=scope)
            if trusted_pem:
                bundle["verification"] = verify_ledger_dicts(bundle["entries"], trusted_public_key_pem=trusted_pem)
            result = bundle["verification"]
    else:
        parser.error("Specify either --input <ledger.json> or --from-db.")
        return 2

    if args.export_json:
        out_json = Path(args.export_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        print(f"[export] Wrote JSON ledger bundle -> {out_json}")

    if args.export_pdf:
        out_pdf = Path(args.export_pdf)
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        out_pdf.write_bytes(generate_audit_pdf(bundle))
        print(f"[export] Wrote PDF audit report   -> {out_pdf}")

    if result["valid"]:
        print(
            f"[VERIFIED] Ledger intact: {result['checked_count']} entries checked | "
            f"Head SHA-256: {result['head_hash']}"
        )
        return 0

    print(
        f"[TAMPER DETECTED] Ledger verification FAILED at sequence_id={result['first_invalid_sequence']}!",
        file=sys.stderr,
    )
    for err in result["errors"]:
        print(f"  - {err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
