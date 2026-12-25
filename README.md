# name-gen

**A Python application made to run on Linux for a Hermes Agent.** It generates strict, phone-testable B2B company-name candidates, DNS-screens them across multiple TLDs, and classifies every resolved domain as `REAL WEBSITE`, `FOR SALE / PARKED`, `PLACEHOLDER`, or `DEAD` — **without calling any registrar API**.

Registrar lookups (Namecheap or otherwise) are deliberately left to the final, small shortlist after DNS, posture, and human screening.

## What it does

1. **Generate** — combines curated B2B phonetic fragments from three lanes: `operations`, `latinate`, and `surname` (`combined` uses all three). Hard rejects: `x`, `q`, banned consumer/crypto/tech-generic substrings, consonant piles, and excluded exact / phonetic / one-edit variants. Optional `--seed-file` supplies extra phonetic fragments; seed labels themselves are never emitted unchanged.
2. **DNS screen** — queries `A` and `NS` through public resolvers for each name × TLD (`.com,.net,.dev,.io` by default). A no-DNS result is a **candidate for registrar verification**, never proof of availability.
3. **Posture check** — every resolved domain gets an HTTPS-then-HTTP probe and is bucketed so you can skip registrar calls on names that are obviously live businesses or parked for sale.

## Platform

- **Language:** Python application (Python 3.11+)
- **Operating system:** Linux
- **Built for:** a Hermes Agent — agent-owned local tooling; also runs standalone from any Linux shell
- **Interface:** command-line (`uv run name-gen` or the installed `name-gen` script)
- **Network:** DNS queries to public resolvers and HTTP(S) posture probes; no registrar API calls

## Requirements

- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) (recommended)
- Runtime dependencies: `dnspython`, `httpx`

No API keys or environment variables are required. The tool never calls a registrar and never sends credentials anywhere.

## Install

```bash
git clone https://github.com/krypterro/name_gen.git
cd name_gen
uv sync --group dev
uv run name-gen --help
```

Or install the console script into an environment:

```bash
uv pip install -e .
name-gen --help
```

## Commands

```text
name-gen generate  # candidates from the built-in lanes (+ optional seeds/exclusions)
name-gen screen    # DNS matrix + posture for an existing candidate file
name-gen pipeline  # generate → screen → posture in one run
```

### `generate`

| Option | Default | Description |
|--------|---------|-------------|
| `--count N` | `60` | Number of candidates to emit (must be ≥ 1) |
| `--output PATH` | required | Candidate text file (one Title-case name per line) |
| `--metadata PATH` | — | Optional CSV: `name,score,source` |
| `--style` | `combined` | `combined`, `operations`, `latinate`, or `surname` |
| `--seed N` | random | Deterministic RNG seed for a reproducible candidate set |
| `--seed-file PATH` | — | Extra phonetic fragments from a name list (sci-fi, expired domains, etc.) |
| `--exclude PATH` | — | Labels to reject: exact, phonetic-key, and one-edit variants |

### `screen`

| Option | Default | Description |
|--------|---------|-------------|
| `--input PATH` | required | Candidate names, one per line; blanks/`#` comments ignored, deduplicated, lowercased |
| `--output-dir DIR` | required | Directory for all screen outputs |
| `--tlds LIST` | `com,net,dev,io` | Comma-separated TLDs (multi-label like `co.uk` is supported) |
| `--concurrency N` | `48` | Max concurrent DNS FQDNs (worker threads capped at 128) |
| `--posture-concurrency N` | `10` | Max concurrent HTTP posture probes |
| `--no-posture` | off | DNS only; skip HTTPS/HTTP classification |
| `--limit N` | `0` | Only screen the first N names (`0` = all) |

### `pipeline`

Runs `generate` then `screen` into one `--output-dir`. Accepts the generation options (`--count`, `--style`, `--seed`, `--seed-file`, `--exclude`) plus the screen options (`--tlds`, `--concurrency`, `--posture-concurrency`, `--no-posture`). Defaults: `--count 60`, `--tlds com,net,dev,io`, `--concurrency 48`, `--posture-concurrency 10`.

## Usage examples

```bash
# Generate only
uv run name-gen generate \
  --count 80 \
  --style combined \
  --seed-file seeds.txt \
  --exclude excluded.txt \
  --seed 42 \
  --output candidates.txt \
  --metadata generation.csv

# DNS screen an existing list
uv run name-gen screen \
  --input candidates.txt \
  --output-dir screen-out \
  --tlds com,net,dev,io

# Full pipeline
uv run name-gen pipeline \
  --count 80 \
  --style operations \
  --seed-file seeds.txt \
  --exclude excluded.txt \
  --seed 42 \
  --output-dir run-01

# Fast smoke test: DNS only, 20 names
uv run name-gen screen --input candidates.txt --output-dir smoke --limit 20 --no-posture
```

## Phone-test gate

A candidate must pass every check in `is_phone_testable()`:

- 5–8 letters, lowercase `a–z` only
- no `x` or `q`
- no banned substrings: `sex`, `porn`, `crypto`, `coin`, `token`, `chain`, `bot`, `app`, `ai`, `web`, `dev`
- 2 to `max(4, len//2 + 1)` vowels
- at most **3 vowel groups** (conservative syllable proxy — rejects 4+ syllable names)
- no run of 3+ consecutive consonants and no run of 3+ consecutive vowels
- no 8-letter name ending in `ia` or `io` (longer than 7, hard to hear/spell)

Generation also rejects names that collide with the built-in exclusion list or `--exclude` file by exact match, phonetic key, or Levenshtein distance ≤ 1, and suppresses phonetic duplicates and near-duplicates within the same two-letter spelling family.

`score` in `generation.csv` is a heuristic (length, common endings `or/en/el/an/on/ar/in`, non-vowel start, simple CVC pattern, few `r`s). It is only for ordering candidates — not a recommendation.

Seed recombination splits seed labels (5–12 letters) only at consonant→vowel boundaries into prefixes and suffixes, and is used for a minority (28%) of generated attempts. Seed labels themselves can never be emitted.

## Output

`pipeline` writes candidates first, then screen/ posture into the same `--output-dir`:

| File | Written by | Meaning |
|------|-----------|---------|
| `candidates.txt` | generate / pipeline | Generated names, one per line, Title case, sorted by score |
| `generation.csv` | generate / pipeline | `name,score,source` — source is the lane or `seed-recombination` |
| `dns_clear.txt` | screen / pipeline | Names with **no observed DNS on every requested TLD** — send these to the registrar pass |
| `dns_resolved.txt` | screen / pipeline | Names with one or more DNS-resolved TLDs |
| `dns_matrix.csv` | screen / pipeline | One row per name; each TLD column is `RESOLVES`, `NO_DNS`, or `INDETERMINATE` |
| `dns_raw.json` | screen / pipeline | Full DNS evidence per name/TLD: `fqdn`, `has_dns`, `a`, `ns`, `status` |
| `resolved_posture.json` | screen / pipeline (unless `--no-posture`) | Posture classification for resolved / indeterminate domains |

`dns_clear.txt` and `dns_resolved.txt` are sorted alphabetically, Title case.

## How DNS and posture are decided

### DNS matrix

- Resolvers: `1.1.1.1`, `1.0.0.1`, `8.8.8.8`, `8.8.4.4`, `9.9.9.9` (system resolv.conf is ignored). Timeout 1.5 s, lifetime 3.0 s.
- Per FQDN: query `A`, then `NS`.
- `RESOLVES` if either returns records.
- `NO_DNS` only when the resolver answered negatively.
- `INDETERMINATE` on transient resolver failure. `INDETERMINATE` is **never** counted as clear: `dns_clear.txt` requires `NO_DNS` on every requested TLD, and an indeterminate domain is included in the posture set and labeled `INDETERMINATE`.

### Posture buckets

Resolved/indeterminate cells are probed over `https://<fqdn>` then `http://<fqdn>` (10 s timeout, TLS verified, **redirects not followed** — prevents a hostile domain from redirecting the local scanner toward loopback/private/metadata addresses).

Classification order:

| Bucket | Trigger |
|--------|---------|
| `INDETERMINATE` | DNS lookup failed transiently; domain state is not inferred |
| `FOR SALE / PARKED` | Broker/parking nameservers or page text (`afternic`, `sedo`, `dan.com`, `brandbucket`, `atom.com`, `squadhelp`, `hugedomains`, `parkingcrew`, `namefind`, `bodis`, `spaceship`) or sale phrases (`buy this domain`, `domain is for sale`, `make an offer`, `premium domain`, `for sale`) |
| `DEAD` | No `A` and no `NS`; or HTTP(S) unreachable; or HTTP ≥ 500 |
| `PLACEHOLDER` | Placeholder text (`coming soon`, `under construction`, `test page`, `default page`, `apache2 ubuntu default`, `future home`, `dns resolution error`, `site not found`); or fewer than 30 non-whitespace visible characters |
| `REAL WEBSITE` | HTTP 401/403/429 (possible WAF/access wall) or any other successful, non-trivial response |

Each posture row includes: `name`, `tld`, `fqdn`, `has_dns`, `a`, `ns`, `status`, `bucket`, `note`, `http_status`, `final_url`, `title`.

## Limits and sequence

- **DNS is not registration availability.** A `NO_DNS` name can still be registered, parked, or pending delete; registrar data is the only authority.
- **HTTP posture is not trademark clearance.** A dead or parked site can still represent historic or enforceable brand use.
- **Nothing here is legal clearance.**
- Recommended sequence:
  1. `name-gen pipeline` (or `generate` then `screen`)
  2. Human phone test on `dns_clear.txt` — say it once, can someone spell it?
  3. Registrar availability check (Namecheap / RDAP) on that shortlist only
  4. Collision, trademark, GitHub, and social-handle research on the finalists

Do not send thousands of candidates to a registrar API. The DNS screen exists to make the registrar step small.

## Test

```bash
uv sync --group dev
uv run pytest -q
```

The suite covers the phone-test gate, exclusion/family dedupe, posture classification (broker, placeholder, dead, indeterminate), multi-label TLD output, and CLI argument validation.

## Project layout

```text
name_gen/
├── cli.py        # generate / screen / pipeline argparse commands
├── generator.py  # phonetic lanes, phone-test gate, exclusions, scoring
└── dns.py        # resolver matrix, posture probing/classification, output writers
tests/test_core.py
```

## License

No license file is included in this repository.
