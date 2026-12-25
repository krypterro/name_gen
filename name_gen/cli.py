from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from .dns import dns_matrix, posture, write_screen
from .generator import generate, load_labels, parse_candidate_file, write_candidates

DEFAULT_TLDS = ["com", "net", "dev", "io"]


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def nonnegative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def path(value: str) -> Path:
    return Path(value).expanduser()


def generate_cmd(args: argparse.Namespace) -> int:
    seed_labels = load_labels(args.seed_file)
    exclusions = load_labels(args.exclude)
    candidates = generate(args.count, style=args.style, seed=args.seed, seed_labels=seed_labels, exclusions=exclusions)
    write_candidates(args.output, candidates)
    print(f"Wrote {len(candidates)} phone-test candidates: {args.output}")
    if args.metadata:
        args.metadata.parent.mkdir(parents=True, exist_ok=True)
        args.metadata.write_text("name,score,source\n" + "\n".join(f"{c.name},{c.score},{c.source}" for c in candidates) + "\n", encoding="utf-8")
        print(f"Wrote generation metadata: {args.metadata}")
    return 0


def screen_cmd(args: argparse.Namespace) -> int:
    names = parse_candidate_file(args.input)
    if args.limit:
        names = names[:args.limit]
    if not names:
        raise SystemExit("No names found in input file.")
    tlds = [part.strip().lstrip(".") for part in args.tlds.split(",") if part.strip()]
    if not tlds:
        raise SystemExit("At least one TLD is required.")
    print(f"DNS screening {len(names)} names x {','.join(tlds)}; no registrar API will be called.")
    cells = asyncio.run(dns_matrix(names, tlds, args.concurrency))
    resolved = [cell for cell in cells if cell.has_dns]
    posture_rows = None
    if not args.no_posture:
        print(f"Posture-checking {len(resolved)} resolved/indeterminate domains via DNS + HTTPS/HTTP.")
        posture_rows = asyncio.run(posture(resolved, args.posture_concurrency))
    write_screen(args.output_dir, cells, tlds, posture_rows)
    clear = sum(1 for name in set(c.name for c in cells) if all(not c.has_dns for c in cells if c.name == name))
    print(f"Complete: {clear} no-DNS names; outputs: {args.output_dir}")
    return 0


def pipeline_cmd(args: argparse.Namespace) -> int:
    generated = args.output_dir / "candidates.txt"
    gen_args = argparse.Namespace(count=args.count, style=args.style, seed=args.seed, seed_file=args.seed_file, exclude=args.exclude, output=generated, metadata=args.output_dir / "generation.csv")
    generate_cmd(gen_args)
    screen_args = argparse.Namespace(input=generated, output_dir=args.output_dir, tlds=args.tlds, concurrency=args.concurrency, posture_concurrency=args.posture_concurrency, no_posture=args.no_posture, limit=0)
    return screen_cmd(screen_args)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="name-gen", description="Generate phone-testable B2B names, DNS-screen them, and posture resolved domains without Namecheap.")
    sub = p.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--seed-file", type=path, help="Optional sci-fi/expired/plain seed file; used only for fragments, never output unchanged")
    common.add_argument("--exclude", type=path, help="Excluded labels; exact, phonetic, and one-edit variants are rejected")
    common.add_argument("--style", choices=["combined", "operations", "latinate", "surname"], default="combined")
    common.add_argument("--seed", type=int, help="Deterministic RNG seed")

    g = sub.add_parser("generate", parents=[common], help="Generate a phone-testable candidate text file")
    g.add_argument("--count", type=positive_int, default=60)
    g.add_argument("--output", type=path, required=True)
    g.add_argument("--metadata", type=path, help="Optional CSV of score/source")
    g.set_defaults(func=generate_cmd)

    s = sub.add_parser("screen", help="DNS screen an existing candidate file; no registrar API")
    s.add_argument("--input", type=path, required=True)
    s.add_argument("--output-dir", type=path, required=True)
    s.add_argument("--tlds", default=",".join(DEFAULT_TLDS))
    s.add_argument("--concurrency", type=positive_int, default=48)
    s.add_argument("--posture-concurrency", type=positive_int, default=10)
    s.add_argument("--no-posture", action="store_true", help="Write DNS data only; skip HTTPS/HTTP posture classification")
    s.add_argument("--limit", type=nonnegative_int, default=0)
    s.set_defaults(func=screen_cmd)

    pipe = sub.add_parser("pipeline", parents=[common], help="Generate candidates then DNS-screen/posture in one command")
    pipe.add_argument("--count", type=positive_int, default=60)
    pipe.add_argument("--output-dir", type=path, required=True)
    pipe.add_argument("--tlds", default=",".join(DEFAULT_TLDS))
    pipe.add_argument("--concurrency", type=positive_int, default=48)
    pipe.add_argument("--posture-concurrency", type=positive_int, default=10)
    pipe.add_argument("--no-posture", action="store_true")
    pipe.set_defaults(func=pipeline_cmd)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
