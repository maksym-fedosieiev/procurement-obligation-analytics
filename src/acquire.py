"""Freeze an official projected prime-contract export and matched publisher controls."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import ssl
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.usaspending.gov/api/v2/"
MIB = 1024 * 1024
FIELDS = (
    "contract_transaction_unique_key",
    "contract_award_unique_key",
    "action_date",
    "action_date_fiscal_year",
    "federal_action_obligation",
    "awarding_agency_name",
    "awarding_sub_agency_name",
    "product_or_service_code",
    "product_or_service_code_description",
    "recipient_uei",
    "recipient_parent_uei",
    "award_type_code",
)


def config() -> dict:
    return json.loads((ROOT / "config/study.json").read_bytes())


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return sha256_file(source)


def sha256_file(source) -> str:
    value = sha256()
    for block in iter(lambda: source.read(MIB), b""):
        value.update(block)
    return value.hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def scope_filters(study: dict, bounds: dict) -> dict:
    return {
        "award_type_codes": study["award_type_codes"],
        "time_period": [{"start_date": bounds["start"], "end_date": bounds["end"]}],
        "agencies": [{
            "type": "awarding",
            "tier": "subtier",
            "name": study["awarding_subagency"],
            "toptier_name": study["awarding_agency"],
        }],
    }


def official_url(reference: str) -> str:
    url = urljoin(API, reference)
    target = urlsplit(url)
    if (
        target.scheme != "https"
        or not target.hostname
        or not target.hostname.endswith(".usaspending.gov")
        or target.username is not None
        or target.port not in (None, 443)
    ):
        raise ValueError("Expected an official HTTPS USAspending URL")
    return url


class TreasuryRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, official_url(newurl))


def fetch(opener, uri, path, *, payload=None, limit=MIB, submit=False) -> dict:
    """Keep original bytes after a bounded transfer; never retry job submission."""
    url = official_url(uri)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data, {"Content-Type": "application/json", "User-Agent": "ProcurementPortfolio/1.0"})
    for attempt in range(1 if submit else 3):
        started = utc_now()
        try:
            with opener.open(request, timeout=50) as response:
                origin = official_url(response.geturl())
                size = 0
                declared = response.headers.get("Content-Length")
                if declared is not None and int(declared) > limit:
                    raise ValueError(f"{path.name}: response exceeds {limit} bytes")
                with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                    temp = Path(stream.name)
                    try:
                        for block in iter(lambda: response.read(MIB), b""):
                            size += len(block)
                            if size > limit:
                                raise ValueError(f"{path.name}: response exceeds {limit} bytes")
                            stream.write(block)
                        if declared is not None and size != int(declared):
                            raise OSError(f"{path.name}: incomplete HTTP transfer")
                    except BaseException:
                        stream.close()
                        temp.unlink(missing_ok=True)
                        raise
                try:
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
                return {
                    "file": path.name, "bytes": size, "sha256": digest(path),
                    "started_utc": started, "completed_utc": utc_now(),
                    "http_status": response.status, "method": request.get_method(),
                    "source_url": url, "resolved_url": origin, "request_json": payload,
                    "publisher_etag": response.headers.get("ETag"),
                    "publisher_last_modified": response.headers.get("Last-Modified"),
                }
        except HTTPError as error:
            if submit or attempt == 2 or error.code not in (408, 429, 500, 502, 503, 504):
                detail = error.read(650).decode("utf-8", errors="replace")
                raise ValueError(f"{path.name}: Treasury HTTP {error.code}: {detail}") from error
        except (URLError, TimeoutError, ConnectionError):
            if submit or attempt == 2:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError("Request attempts exhausted")


def poll_export(opener, launch: dict, output: Path) -> tuple[dict, list]:
    status_url = official_url(launch["status_url"])
    timeline = []
    for _ in range(48):
        fetch(opener, status_url, output / "export-status.json")
        latest = json.loads((output / "export-status.json").read_bytes())
        state = str(latest.get("status", "")).lower()
        timeline.append({"utc": utc_now(), "status": state})
        write_json(output / "export-timeline.json", timeline)
        if state == "finished":
            return latest, timeline
        if state in {"failed", "error", "expired"}:
            raise ValueError(f"Treasury export ended with state {state}")
        if state not in {"ready", "running", "queued", "pending", "processing", "starting"}:
            raise ValueError(f"Unrecognized Treasury export state {state!r}")
        time.sleep(5)
    raise TimeoutError("Export still pending. Use --resume with the same snapshot to continue.")


def acquisition(opener, output: Path, resume: bool) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    job = output / "export-job.json"
    journal = output / "request-receipts.json"
    manifest = output / "manifest.json"
    if manifest.exists() or (not resume and any(output.iterdir())):
        raise ValueError("Use an empty directory for a new frozen snapshot")
    if resume and not (job.is_file() and journal.is_file()):
        raise ValueError("The requested snapshot has no resumable job")

    study = config()
    filters = scope_filters(study, study["comparison"])
    request = {"filters": filters, "columns": list(FIELDS), "file_format": "csv"}
    if resume:
        records = json.loads(journal.read_bytes())
        if records[1]["request_json"] != request:
            raise ValueError("Resume requires the original export scope and projection")
        for record in records:
            if digest(output / record["file"]) != record["sha256"]:
                raise ValueError(f"Existing receipt hash differs for {record['file']}")
    else:
        records = [
            fetch(opener, "awards/last_updated/", output / "source-vintage-start.json"),
            fetch(opener, "download/transactions/", job, payload=request, submit=True),
        ]
        write_json(journal, records)
        print("Treasury export requested", flush=True)

    def retain(uri, filename, payload=None, limit=MIB):
        if not any(row["file"] == filename for row in records):
            records.append(fetch(opener, uri, output / filename, payload=payload, limit=limit))
            write_json(journal, records)

    for group in ("fiscal_year", "month"):
        retain("search/spending_over_time/", f"publisher-{group}.json",
               {"filters": filters, "group": group, "spending_level": "transactions"})
    checkpoint = scope_filters(study, study["checkpoint"])
    retain("search/spending_over_time/", "publisher-checkpoint.json",
           {"filters": checkpoint, "group": "fiscal_year", "spending_level": "transactions"})
    retain("search/spending_by_transaction_count/", "publisher-counts.json", {"filters": filters})
    retain("search/spending_by_transaction_count/", "publisher-checkpoint-counts.json", {"filters": checkpoint})

    launch = json.loads(job.read_bytes())
    status, timeline = poll_export(opener, launch, output)
    retain(status.get("file_url") or launch["file_url"], "contract-actions.zip", limit=125 * MIB)
    retain("awards/last_updated/", "source-vintage-end.json")
    archive = output / "contract-actions.zip"
    with ZipFile(archive) as package:
        members = [item for item in package.infolist() if not item.is_dir()]
        if not members or sum(item.file_size for item in members) > 400 * MIB:
            raise ValueError("Empty or excessive contract export")
        if package.testzip() is not None:
            raise ValueError("Contract export failed ZIP integrity check")
    facts = {
        "publisher": "U.S. Department of the Treasury · USAspending.gov",
        "download_completed_utc": next(r["completed_utc"] for r in records if r["file"] == archive.name),
        "scope": filters, "columns": list(FIELDS),
        "publisher_vintage_start": json.loads((output / "source-vintage-start.json").read_bytes())["last_updated"],
        "publisher_vintage_end": json.loads((output / "source-vintage-end.json").read_bytes())["last_updated"],
        "archive_members": [{"name": item.filename, "bytes": item.file_size} for item in members],
        "records": records, "export_status_checks": len(timeline),
    }
    write_json(manifest, facts)
    return facts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--ca-file", type=Path, help="Optional trusted CA bundle for HTTPS")
    args = parser.parse_args()
    try:
        context = ssl.create_default_context(cafile=args.ca_file)
        result = acquisition(build_opener(HTTPSHandler(context=context), TreasuryRedirect()), args.snapshot, args.resume)
    except (ValueError, KeyError, OSError, TimeoutError) as error:
        sys.exit(f"Acquisition held: {error}")
    print(f"Frozen Treasury export; {len(result['archive_members'])} files")


if __name__ == "__main__":
    main()
