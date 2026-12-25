from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

VOWELS = "aeiou"
BANNED_CHARS = set("xq")
BANNED_SUBSTRINGS = ("sex", "porn", "crypto", "coin", "token", "chain", "bot", "app", "ai", "web", "dev")
# Rolling technical/brand collision and baggage families from prior naming passes.
DEFAULT_EXCLUSIONS = {
    "ailor", "arilo", "sevron", "ledora", "solion", "sophar", "ignara", "stellon", "altaro",
    "altion", "preton", "silvon", "verien", "magora", "nexien", "perelan", "norstra", "veronis",
    "fortiva", "avelor", "nelor", "varen", "telor", "kiro", "riloren", "salren", "falren",
    "malren", "seloran", "welor", "weren", "zelorin", "alverin", "belren", "zorlan",
    "tyc hus", "lornyx", "tynelx", "oxviel", "cravor", "vaxnor", "telynx", "zyvex",
}
DEFAULT_EXCLUSIONS = {item.replace(" ", "") for item in DEFAULT_EXCLUSIONS}


# These are phonetic building blocks, not labels to ship directly.
BUILTIN = {
    "operations": {
        "prefixes": ["ar", "bel", "bor", "cal", "cor", "dal", "del", "dor", "el", "fer", "gal", "gar", "gor", "hal", "har", "hav", "iver", "jar", "jor", "kel", "kor", "lar", "lem", "mar", "mel", "mer", "mor", "nav", "nor", "ol", "or", "par", "pel", "rel", "sal", "ser", "tal", "tor", "val", "vel", "vor"],
        "middles": ["a", "e", "i", "o", "ra", "re", "la", "lo", "va", "ve", "ma", "na", "ri", "ro"],
        "suffixes": ["ren", "ran", "ven", "var", "rel", "ron", "len", "mar", "ner", "lor", "don", "ver", "lan", "lin", "sen", "mer"],
    },
    "latinate": {
        "prefixes": ["au", "ca", "de", "fe", "lu", "me", "na", "or", "sa", "te", "ve"],
        "middles": ["la", "le", "ra", "re", "ro", "va", "ve"],
        "suffixes": ["ran", "ren", "ron", "var", "vel", "ran", "mor", "lan", "rel"],
    },
    "surname": {
        "prefixes": ["bal", "cal", "del", "fal", "gal", "hal", "jal", "kel", "mal", "nel", "pel", "ral", "sel", "tal", "val"],
        "middles": ["a", "e", "i", "o"],
        "suffixes": ["ren", "ran", "len", "lin", "lor", "ner", "ver", "rel", "don"],
    },
}


def normalize(value: str) -> str:
    return re.sub(r"[^a-z]", "", value.lower())


def sound_key(value: str) -> str:
    """Small, deterministic phonetic key used only to reject obvious variants."""
    value = normalize(value)
    value = re.sub(r"[aeiou]+", "a", value)
    value = value.replace("ph", "f").replace("ck", "k")
    value = re.sub(r"(.)\1+", r"\1", value)
    return value


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for ca in a:
        current = [previous[0] + 1]
        for j, cb in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def load_labels(path: Path | None) -> set[str]:
    if not path:
        return set()
    if not path.is_file():
        raise FileNotFoundError(f"Seed/exclude file not found: {path}")
    return {normalize(line) for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if normalize(line)}


def chunks_from_seeds(seeds: set[str]) -> tuple[list[str], list[str]]:
    prefixes: set[str] = set()
    suffixes: set[str] = set()
    for seed in seeds:
        if not 5 <= len(seed) <= 12:
            continue
        for cut in range(2, min(5, len(seed) - 2) + 1):
            left, right = seed[:cut], seed[cut:]
            if left[-1] not in VOWELS and right[0] in VOWELS:
                prefixes.add(left)
                suffixes.add(right)
    return sorted(prefixes), sorted(suffixes)


def vowel_count(name: str) -> int:
    return sum(ch in VOWELS for ch in name)


def syllable_groups(name: str) -> int:
    """Conservative English-oriented vowel-group proxy for the phone-test gate."""
    return len(re.findall(r"[aeiou]+", normalize(name)))


def is_phone_testable(name: str) -> bool:
    name = normalize(name)
    if not 5 <= len(name) <= 8 or any(ch in BANNED_CHARS for ch in name):
        return False
    if any(token in name for token in BANNED_SUBSTRINGS):
        return False
    if vowel_count(name) < 2 or vowel_count(name) > max(4, len(name) // 2 + 1):
        return False
    if syllable_groups(name) > 3:
        return False
    if re.search(r"[^aeiou]{3,}", name):
        return False
    if re.search(r"[aeiou]{3,}", name):
        return False
    if name.endswith(("ia", "io")) and len(name) > 7:
        return False
    return True


def score(name: str) -> int:
    """Heuristic only: high scores are phone-test candidates, not recommendations."""
    value = 50
    if len(name) in (5, 6, 7):
        value += 15
    if len(name) <= 6:
        value += 5
    if name[-2:] in {"or", "en", "el", "an", "on", "ar", "in"}:
        value += 12
    if name[0] not in "aeiou":
        value += 3
    if re.search(r"[aeiou][bcdfghjklmnprstvz][aeiou]", name):
        value += 5
    if name.count("r") <= 1:
        value += 2
    return value


@dataclass(frozen=True)
class Candidate:
    name: str
    score: int
    source: str


def generate(
    count: int,
    *,
    style: str = "combined",
    seed: int | None = None,
    seed_labels: set[str] | None = None,
    exclusions: set[str] | None = None,
) -> list[Candidate]:
    rng = random.Random(seed)
    exclusions = DEFAULT_EXCLUSIONS | (exclusions or set())
    seed_labels = seed_labels or set()
    styles = list(BUILTIN) if style == "combined" else [style]
    if any(item not in BUILTIN for item in styles):
        raise ValueError(f"Unknown style: {style}. Use combined, operations, latinate, or surname.")
    seed_prefixes, seed_suffixes = chunks_from_seeds(seed_labels)
    candidates: dict[str, Candidate] = {}
    candidate_sound_keys: set[str] = set()
    # Compare edit-distance only inside a local spelling family. The old global
    # O(attempts * generated_names) loop makes a 1,000-name bank impractical.
    # Sound-key dedupe remains global; family distance dedupe catches obvious
    # reshuffles without turning generation into quadratic work.
    families: dict[str, list[str]] = {}
    attempts = max(12000, count * 80)
    for _ in range(attempts):
        mode = rng.choice(styles)
        bank = BUILTIN[mode]
        if seed_prefixes and rng.random() < 0.28:
            prefix = rng.choice(seed_prefixes)
            suffix = rng.choice(seed_suffixes)
            raw = prefix + suffix
            source = "seed-recombination"
        else:
            prefix = rng.choice(bank["prefixes"])
            suffix = rng.choice(bank["suffixes"])
            raw = prefix + suffix if rng.random() < 0.65 else prefix + rng.choice(bank["middles"]) + suffix
            source = mode
        name = normalize(raw)
        if not is_phone_testable(name) or name in seed_labels:
            continue
        if any(name == item or sound_key(name) == sound_key(item) or levenshtein(name, item) <= 1 for item in exclusions):
            continue
        name_sound = sound_key(name)
        family = name[:2]
        if name_sound in candidate_sound_keys:
            continue
        if any(levenshtein(name, old) <= 1 for old in families.get(family, [])):
            continue
        candidates[name] = Candidate(name=name.title(), score=score(name), source=source)
        candidate_sound_keys.add(name_sound)
        families.setdefault(family, []).append(name)
        if len(candidates) >= count * 3:
            break
    output = sorted(candidates.values(), key=lambda x: (-x.score, len(x.name), x.name))[:count]
    if len(output) < count:
        raise RuntimeError(f"Only generated {len(output)} phone-testable candidates; relax exclusions or use another seed/style.")
    return output


def write_candidates(path: Path, candidates: list[Candidate]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(c.name for c in candidates) + "\n", encoding="utf-8")


def parse_candidate_file(path: Path) -> list[str]:
    labels = load_labels(path)
    return sorted(labels, key=lambda x: (len(x), x))
