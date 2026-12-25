from pathlib import Path

import pytest

from name_gen.cli import parser
from name_gen.dns import DnsCell, classify_posture, write_screen
from name_gen.generator import generate, is_phone_testable, sound_key, syllable_groups


def cell(ns=None, a=None):
    return DnsCell(name="sample", tld="com", fqdn="sample.com", has_dns=bool(ns or a), a=a or [], ns=ns or [], status="RESOLVES")


def test_phone_gate_rejects_bad_letters_and_clusters():
    assert is_phone_testable("Feravo")
    assert not is_phone_testable("Lornyx")
    assert not is_phone_testable("Qwor")
    assert not is_phone_testable("Brttan")
    assert syllable_groups("Avelarian") == 4
    assert not is_phone_testable("Avelarian")


def test_generator_respects_excluded_variant_family_and_builtin_kills():
    candidates = generate(12, seed=7, exclusions={"westatic", "spectron"})
    assert len(candidates) == 12
    banned = {sound_key("westatic"), sound_key("spectron"), sound_key("falren")}
    assert all(sound_key(c.name) not in banned for c in candidates)


def test_posture_classifies_broker_before_http_success():
    bucket, _ = classify_posture(cell(ns=["ns1.afternic.com"]), "https://sample.com", 200, "", None)
    assert bucket == "FOR SALE / PARKED"


def test_posture_classifies_placeholder_and_dead():
    bucket, _ = classify_posture(cell(a=["192.0.2.1"]), "https://sample.com", 200, "Coming soon", None)
    assert bucket == "PLACEHOLDER"
    empty = DnsCell(name="x", tld="com", fqdn="x.com", has_dns=False, a=[], ns=[], status="NO_DNS")
    bucket, _ = classify_posture(empty, "", None, "", None)
    assert bucket == "DEAD"


def test_indeterminate_dns_is_never_classified_as_dead():
    uncertain = DnsCell(name="sample", tld="com", fqdn="sample.com", has_dns=True, a=[], ns=[], status="INDETERMINATE")
    bucket, note = classify_posture(uncertain, "", None, "", None)
    assert bucket == "INDETERMINATE"
    assert "do not infer" in note


def test_write_screen_supports_multi_label_tld(tmp_path: Path):
    item = DnsCell(name="sample", tld="co.uk", fqdn="sample.co.uk", has_dns=False, a=[], ns=[], status="NO_DNS")
    write_screen(tmp_path, [item], ["co.uk"], None)
    assert "NO_DNS" in (tmp_path / "dns_matrix.csv").read_text()
    assert (tmp_path / "dns_clear.txt").read_text() == "Sample\n"


@pytest.mark.parametrize("argv", [
    ["generate", "--count", "0", "--output", "/tmp/x"],
    ["screen", "--input", "/tmp/x", "--output-dir", "/tmp/y", "--concurrency", "0"],
    ["screen", "--input", "/tmp/x", "--output-dir", "/tmp/y", "--posture-concurrency", "-1"],
])
def test_cli_rejects_invalid_numeric_values(argv: list[str]):
    with pytest.raises(SystemExit) as raised:
        parser().parse_args(argv)
    assert raised.value.code == 2
