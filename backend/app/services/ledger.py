import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LedgerEntry

GENESIS_PREVIOUS_HASH = "0" * 64


def canonical_payload_bytes(
    *,
    sequence_id: int,
    timestamp_utc: str,
    community_id: str,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    action_type: str,
    target_objects: dict[str, Any],
    policy_version_id: str,
    rationale: str,
    previous_hash: str,
) -> bytes:
    payload = {
        "action_type": action_type,
        "actor_id": actor_id,
        "actor_name": actor_name,
        "actor_role": actor_role,
        "community_id": community_id,
        "policy_version_id": policy_version_id,
        "previous_hash": previous_hash,
        "rationale": rationale,
        "sequence_id": sequence_id,
        "target_objects": target_objects,
        "timestamp_utc": timestamp_utc,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


class KeyManager:
    def __init__(self, keys_dir: str | None = None):
        self.keys_dir = Path(keys_dir or get_settings().ledger_keys_dir)
        self.private_key_path = self.keys_dir / "ed25519_private.pem"
        self.public_key_path = self.keys_dir / "ed25519_public.pem"

    def ensure_keypair(self) -> tuple[Ed25519PrivateKey, str]:
        self.keys_dir.mkdir(parents=True, exist_ok=True)
        if self.private_key_path.exists() and self.public_key_path.exists():
            private_key = serialization.load_pem_private_key(
                self.private_key_path.read_bytes(),
                password=None,
            )
            assert isinstance(private_key, Ed25519PrivateKey)
            public_pem = self.public_key_path.read_text(encoding="utf-8")
            return private_key, public_pem

        private_key = Ed25519PrivateKey.generate()
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        public_pem = (
            private_key.public_key()
            .public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode("utf-8")
        )
        self.private_key_path.write_bytes(private_pem)
        self.public_key_path.write_text(public_pem, encoding="utf-8")
        return private_key, public_pem


def append_ledger_entry(
    db: Session,
    *,
    community_id: str,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    action_type: str,
    target_objects: dict[str, Any],
    policy_version_id: str,
    rationale: str = "",
    keys_dir: str | None = None,
) -> LedgerEntry:
    last_entry = db.scalar(select(LedgerEntry).order_by(LedgerEntry.sequence_id.desc()).limit(1))
    next_seq = 1 if last_entry is None else (last_entry.sequence_id + 1)
    previous_hash = GENESIS_PREVIOUS_HASH if last_entry is None else last_entry.entry_hash
    timestamp_utc = datetime.now(timezone.utc).isoformat()

    raw_bytes = canonical_payload_bytes(
        sequence_id=next_seq,
        timestamp_utc=timestamp_utc,
        community_id=community_id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type=action_type,
        target_objects=target_objects,
        policy_version_id=policy_version_id,
        rationale=rationale,
        previous_hash=previous_hash,
    )
    entry_hash = hashlib.sha256(raw_bytes).hexdigest()

    private_key, public_pem = KeyManager(keys_dir).ensure_keypair()
    signature_bytes = private_key.sign(entry_hash.encode("ascii"))
    signature_b64 = base64.b64encode(signature_bytes).decode("ascii")

    entry = LedgerEntry(
        sequence_id=next_seq,
        timestamp_utc=timestamp_utc,
        community_id=community_id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type=action_type,
        target_objects=target_objects,
        policy_version_id=policy_version_id,
        rationale=rationale,
        previous_hash=previous_hash,
        entry_hash=entry_hash,
        signature=signature_b64,
        public_key_pem=public_pem,
    )
    db.add(entry)
    db.flush()
    return entry


def serialize_ledger_entry(entry: LedgerEntry) -> dict[str, Any]:
    return {
        "sequence_id": entry.sequence_id,
        "timestamp_utc": entry.timestamp_utc,
        "community_id": entry.community_id,
        "actor_id": entry.actor_id,
        "actor_name": entry.actor_name,
        "actor_role": entry.actor_role,
        "action_type": entry.action_type,
        "target_objects": entry.target_objects,
        "policy_version_id": entry.policy_version_id,
        "rationale": entry.rationale,
        "previous_hash": entry.previous_hash,
        "entry_hash": entry.entry_hash,
        "signature": entry.signature,
        "public_key_pem": entry.public_key_pem,
    }


def verify_ledger_dicts(entries: list[dict[str, Any]], trusted_public_key_pem: str | None = None) -> dict[str, Any]:
    errors: list[str] = []
    first_invalid: int | None = None
    expected_prev = GENESIS_PREVIOUS_HASH

    for idx, item in enumerate(entries):
        seq = item["sequence_id"]
        expected_seq = idx + 1
        if seq != expected_seq:
            errors.append(f"Sequence gap at index {idx}: expected sequence_id={expected_seq}, got {seq}.")
            first_invalid = first_invalid or seq

        if item["previous_hash"] != expected_prev:
            errors.append(
                f"Broken hash chain at sequence_id={seq}: previous_hash={item['previous_hash'][:16]}... "
                f"!= expected {expected_prev[:16]}..."
            )
            first_invalid = first_invalid or seq

        recomputed_bytes = canonical_payload_bytes(
            sequence_id=seq,
            timestamp_utc=item["timestamp_utc"],
            community_id=item["community_id"],
            actor_id=item["actor_id"],
            actor_name=item["actor_name"],
            actor_role=item["actor_role"],
            action_type=item["action_type"],
            target_objects=item["target_objects"],
            policy_version_id=item["policy_version_id"],
            rationale=item["rationale"],
            previous_hash=item["previous_hash"],
        )
        recomputed_hash = hashlib.sha256(recomputed_bytes).hexdigest()
        if recomputed_hash != item["entry_hash"]:
            errors.append(
                f"Payload tampered at sequence_id={seq}: recomputed SHA-256 {recomputed_hash[:16]}... "
                f"!= stored entry_hash {item['entry_hash'][:16]}..."
            )
            first_invalid = first_invalid or seq

        pem_to_use = trusted_public_key_pem or item["public_key_pem"]
        try:
            pub_key = serialization.load_pem_public_key(pem_to_use.encode("utf-8"))
            assert isinstance(pub_key, Ed25519PublicKey)
            sig_bytes = base64.b64decode(item["signature"])
            pub_key.verify(sig_bytes, item["entry_hash"].encode("ascii"))
        except (InvalidSignature, ValueError, AssertionError) as exc:
            errors.append(f"Invalid Ed25519 signature at sequence_id={seq}: {exc.__class__.__name__}")
            first_invalid = first_invalid or seq

        expected_prev = item["entry_hash"]

    return {
        "valid": len(errors) == 0,
        "checked_count": len(entries),
        "head_hash": entries[-1]["entry_hash"] if entries else GENESIS_PREVIOUS_HASH,
        "first_invalid_sequence": first_invalid,
        "errors": errors,
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def verify_db_ledger(db: Session, trusted_public_key_pem: str | None = None) -> dict[str, Any]:
    rows = list(db.scalars(select(LedgerEntry).order_by(LedgerEntry.sequence_id.asc())).all())
    return verify_ledger_dicts([serialize_ledger_entry(r) for r in rows], trusted_public_key_pem)


def export_ledger_bundle(db: Session, community_name: str = "All Governed Communities") -> dict[str, Any]:
    rows = list(db.scalars(select(LedgerEntry).order_by(LedgerEntry.sequence_id.asc())).all())
    serialized = [serialize_ledger_entry(r) for r in rows]
    verification = verify_ledger_dicts(serialized)
    return {
        "repository": "Sovereign eDNA Data Repository (Reference PoC — Non-Adopted Demo)",
        "community_scope": community_name,
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "verification": verification,
        "entries": serialized,
    }


def generate_audit_pdf(bundle: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title="Sovereign eDNA Repository — Signed Governance & Access Audit Report",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AuditTitle",
        parent=styles["Heading1"],
        fontName="Times-Bold",
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#1B3124"),
        spaceAfter=6,
    )
    sub_style = ParagraphStyle(
        "AuditSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#4A5550"),
        spaceAfter=10,
    )
    notice_style = ParagraphStyle(
        "AuditNotice",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#5C3D1E"),
        backColor=colors.HexColor("#FAF4EA"),
        borderPadding=6,
        spaceAfter=12,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#1F2924"),
    )
    mono_style = ParagraphStyle(
        "MonoCell",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=7,
        leading=9,
        textColor=colors.HexColor("#243B2E"),
    )

    verification = bundle["verification"]
    status_label = "VERIFIED INTACT (Ed25519 + SHA-256 Chain Valid)" if verification["valid"] else "TAMPER DETECTED"

    story = [
        Paragraph("Sovereign eDNA Data Repository — Governance & Access Audit Report", title_style),
        Paragraph(
            f"<b>Scope:</b> {bundle['community_scope']} &nbsp;|&nbsp; "
            f"<b>Generated (UTC):</b> {bundle['exported_at_utc']} &nbsp;|&nbsp; "
            f"<b>Entries Checked:</b> {verification['checked_count']} &nbsp;|&nbsp; "
            f"<b>Integrity Status:</b> {status_label}",
            sub_style,
        ),
        Paragraph(
            "Reference Implementation Disclaimer: This report is generated by an un-adopted Proof of Concept "
            "modeled on the D4I Tribal Data Repository (Anderson, Tsosie et al., Nature Genetics 2025). "
            "The seed community and records shown here are fictional placeholders meant for co-design.",
            notice_style,
        ),
        Paragraph(
            f"<b>Ledger Head SHA-256:</b> <font name='Courier'>{verification['head_hash']}</font>",
            sub_style,
        ),
        Spacer(1, 6),
    ]

    table_rows = [
        [
            Paragraph("<b>#</b>", cell_style),
            Paragraph("<b>UTC Timestamp</b>", cell_style),
            Paragraph("<b>Actor &amp; Role</b>", cell_style),
            Paragraph("<b>Action</b>", cell_style),
            Paragraph("<b>Objects &amp; Rationale</b>", cell_style),
            Paragraph("<b>Policy / Chain Hash</b>", cell_style),
        ]
    ]

    for item in bundle["entries"]:
        target_summary = json.dumps(item["target_objects"], ensure_ascii=True)
        if len(target_summary) > 130:
            target_summary = target_summary[:127] + "..."
        rationale_txt = item["rationale"] or ""
        combined_detail = f"<b>Rationale:</b> {rationale_txt}<br/><font name='Courier' size='6.5'>{target_summary}</font>"
        hash_summary = (
            f"Pol: {item['policy_version_id']}<br/>"
            f"Prev: {item['previous_hash'][:12]}...<br/>"
            f"Hash: {item['entry_hash'][:12]}...<br/>"
            f"Sig: {item['signature'][:14]}..."
        )
        table_rows.append(
            [
                Paragraph(str(item["sequence_id"]), mono_style),
                Paragraph(item["timestamp_utc"][:19].replace("T", "<br/>"), mono_style),
                Paragraph(f"<b>{item['actor_name']}</b><br/>({item['actor_role']})", cell_style),
                Paragraph(f"<b>{item['action_type']}</b>", mono_style),
                Paragraph(combined_detail, cell_style),
                Paragraph(hash_summary, mono_style),
            ]
        )

    col_widths = [0.35 * inch, 0.95 * inch, 1.25 * inch, 1.35 * inch, 2.15 * inch, 1.25 * inch]
    tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A2D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7F5")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5CE")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(tbl)
    doc.build(story)
    return buf.getvalue()
