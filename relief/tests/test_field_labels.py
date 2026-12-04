from importlib import resources

import pytest

from relief.align import FIELD_LABELS, _field_labels, field_label


@pytest.mark.parametrize("param, expected", [
    ("birth_place", "birth place"),             # underscores
    ("honorific-prefix", "honorific prefix"),   # hyphens
    ("clubs2", "clubs"),                        # numbered fields
    ("nationalteam1", "national team"),         # numbered + table
    ("managerclubs3", "clubs managed"),
    ("majorwins", "major wins"),                # run together
    ("medaltemplates", "medals"),               # template-internal name
    ("usopenresult", "US Open result"),
    ("spouse(s)", "spouse"),
    ("jr/sr1", "junior/senior"),
    ("Spouse", "Spouse"),                       # not in the table: unchanged
    ("occupation", "occupation"),
    ("1", "1"),                                 # a purely numeric name stays
])
def test_field_label(param, expected):
    assert field_label(param) == expected


def test_table_is_well_formed():
    text = resources.files("relief.resources").joinpath(FIELD_LABELS).read_text(encoding="utf-8")
    rows = [line.split("\t") for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert rows[0] == ["field", "label"] and all(len(r) == 2 and r[1].strip() for r in rows[1:])
    keys = [r[0] for r in rows[1:]]
    assert len(keys) == len(set(keys)) == len(_field_labels())
    # keys are in rule form, so the lookup can find them (minister1pfo keeps its inner digit)
    for key in keys:
        assert key == key.lower() and "_" not in key and "-" not in key and not key[-1].isdigit(), key
