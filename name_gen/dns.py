from __future__ import annotations

import asyncio
import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import dns.exception
import dns.resolver
import httpx

NAMESERVERS = ["1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9"]
BROKER_TOKENS = ("afternic", "sedo", "dan.com", "brandbucket", "atom.com", "squadhelp", "hugedomains", "parkingcrew", "namefind", "bodis", "spaceship")
PLACEHOLDER_TOKENS = ("coming soon", "under construction", "test page", "default page", "apache2 ubuntu default", "future home", "dns resolution error", "site not found")
SALE_TOKENS = ("buy this domain", "domain is for sale", "make an offer", "premium domain", "for sale")


@dataclass(frozen=True)
class DnsCell:
    name: str
    tld: str
    fqdn: str
    has_dns: bool
    a: list[str]
    ns: list[str]
    status: str


def resolver() -> dns.resolver.Resolver:
    value = dns.resolver.Resolver(configure=False)
    value.nameservers = list(NAMESERVERS)
    value.timeout = 1.5
    value.lifetime = 3.0
    return value


def _query(fqdn: str, record: str) -> tuple[list[str], str]:
    try:
        ans = resolver().resolve(fqdn, record, raise_on_no_answer=False)
        return ([str(x).rstrip(".") for x in ans] if ans.rrset else []), "OK"
    except dns.resolver.NXDOMAIN:
        return [], "NXDOMAIN"
    except dns.resolver.NoAnswer:
        return [], "NOANSWER"
    except (dns.exception.Timeout, dns.resolver.LifetimeTimeout, dns.resolver.NoNameservers, OSError):
        return [], "TRANSIENT"
    except dns.exception.DNSException:
        return [], "ERROR"


def check_fqdn(fqdn: str, name: str | None = None, tld: str | None = None) -> DnsCell:
    """Check a FQDN while preserving the caller's label/TLD split.

    The explicit split matters for multi-label suffixes such as ``co.uk``.
    """
    a, a_status = _query(fqdn, "A")
    ns, ns_status = _query(fqdn, "NS")
    has_dns = bool(a or ns)
    # Never call an indeterminate resolver failure "clear".
    status = "RESOLVES" if has_dns else ("INDETERMINATE" if "TRANSIENT" in (a_status, ns_status) else "NO_DNS")
    if name is None or tld is None:
        name, tld = fqdn.rsplit(".", 1)
    return DnsCell(name=name, tld=tld, fqdn=fqdn, has_dns=has_dns or status == "INDETERMINATE", a=a, ns=ns, status=status)


async def dns_matrix(names: list[str], tlds: list[str], concurrency: int) -> list[DnsCell]:
    loop = asyncio.get_running_loop()
    items = [(name.lower(), tld, f"{name.lower()}.{tld}") for name in names for tld in tlds]
    workers = min(concurrency, 128)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="name-gen-dns") as pool:
        return list(await asyncio.gather(*(loop.run_in_executor(pool, check_fqdn, fqdn, name, tld) for name, tld, fqdn in items)))


def classify_posture(cell: DnsCell, final_url: str, http_status: int | None, text: str, error: str | None) -> tuple[str, str]:
    if cell.status == "INDETERMINATE":
        return "INDETERMINATE", "resolver failure; do not infer domain state"
    haystack = " ".join([final_url, text, " ".join(cell.ns)]).lower()
    if any(token in haystack for token in BROKER_TOKENS) or any(token in haystack for token in SALE_TOKENS):
        return "FOR SALE / PARKED", "broker/parking signal"
    if not cell.a and not cell.ns:
        return "DEAD", "no A or NS record"
    if any(token in haystack for token in PLACEHOLDER_TOKENS):
        return "PLACEHOLDER", "host/default/error stub"
    if http_status is None:
        return "DEAD", error or "DNS exists but HTTP(S) failed"
    if http_status >= 500:
        return "DEAD", f"HTTP {http_status}"
    if http_status in (401, 403, 429):
        return "REAL WEBSITE", f"HTTP {http_status}; possible WAF/access wall"
    if len(re.sub(r"\s+", "", text)) < 30:
        return "PLACEHOLDER", "near-empty response"
    return "REAL WEBSITE", f"HTTP {http_status}"


async def posture_one(cell: DnsCell, client: httpx.AsyncClient) -> dict:
    if cell.status == "INDETERMINATE":
        bucket, note = classify_posture(cell, "", None, "", None)
        return {**asdict(cell), "bucket": bucket, "note": note, "http_status": None, "final_url": "", "title": ""}
    if not cell.has_dns:
        bucket, note = classify_posture(cell, "", None, "", None)
        return {**asdict(cell), "bucket": bucket, "note": note, "http_status": None, "final_url": "", "title": ""}
    final_url = ""
    text = ""
    status: int | None = None
    error: str | None = None
    for url in (f"https://{cell.fqdn}", f"http://{cell.fqdn}"):
        try:
            response = await client.get(url)
            status, final_url, text = response.status_code, str(response.url), response.text[:6000]
            break
        except httpx.HTTPError as exc:
            error = type(exc).__name__
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = re.sub(r"\s+", " ", title_match.group(1)).strip()[:160] if title_match else ""
    visible = re.sub(r"<[^>]+>", " ", text)
    bucket, note = classify_posture(cell, final_url, status, visible, error)
    return {**asdict(cell), "bucket": bucket, "note": note, "http_status": status, "final_url": final_url, "title": title}


async def posture(cells: list[DnsCell], concurrency: int) -> list[dict]:
    limits = httpx.Limits(max_connections=max(2, concurrency), max_keepalive_connections=concurrency)
    headers = {"User-Agent": "name-gen/0.1 domain posture probe"}
    sem = asyncio.Semaphore(concurrency)
    # Do not chase arbitrary redirects: a hostile domain could redirect this
    # local scanner into loopback/private/metadata networks. TLS stays verified.
    async with httpx.AsyncClient(follow_redirects=False, timeout=10, headers=headers, limits=limits, verify=True) as client:
        async def one(cell: DnsCell) -> dict:
            async with sem:
                return await posture_one(cell, client)
        return list(await asyncio.gather(*(one(cell) for cell in cells)))


def write_screen(output_dir: Path, cells: list[DnsCell], tlds: list[str], posture_rows: list[dict] | None) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    by_name: dict[str, dict[str, DnsCell]] = {}
    for cell in cells:
        by_name.setdefault(cell.name, {})[cell.tld] = cell
    clear = sorted(name.title() for name, row in by_name.items() if all(not row[t].has_dns for t in tlds))
    resolved = sorted(name.title() for name, row in by_name.items() if any(row[t].has_dns for t in tlds))
    (output_dir / "dns_clear.txt").write_text("\n".join(clear) + ("\n" if clear else ""), encoding="utf-8")
    (output_dir / "dns_resolved.txt").write_text("\n".join(resolved) + ("\n" if resolved else ""), encoding="utf-8")
    with (output_dir / "dns_matrix.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["name", *tlds])
        writer.writeheader()
        for name in sorted(by_name, key=lambda n: (len(n), n)):
            writer.writerow({"name": name.title(), **{t: by_name[name][t].status for t in tlds}})
    (output_dir / "dns_raw.json").write_text(json.dumps([asdict(c) for c in cells], indent=2) + "\n", encoding="utf-8")
    if posture_rows is not None:
        (output_dir / "resolved_posture.json").write_text(json.dumps(posture_rows, indent=2) + "\n", encoding="utf-8")
