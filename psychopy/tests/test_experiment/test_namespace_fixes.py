import builtins
import keyword

import pytest

from psychopy import experiment
from psychopy.experiment import utils as exp_utils
from psychopy.experiment.exports import NameSpace


@pytest.fixture(autouse=True)
def _isolate_script_target(monkeypatch):
    """Keep scriptTarget isolated across tests."""
    monkeypatch.setattr(exp_utils, "scriptTarget", "PsychoPy")


def test_namespace_keywords_contains_builtins_not_dict_methods():
    """NameSpace.keywords must include real Python builtins, not dict methods."""
    for builtin_name in ("len", "str", "int", "list", "dict", "open", "print", "range"):
        assert builtin_name in NameSpace.keywords
        assert builtin_name in dir(builtins)

    for kw in ("for", "def", "class", "return", "self"):
        assert kw in NameSpace.keywords
    assert set(keyword.kwlist).issubset(set(NameSpace.keywords))

    # Previously dir(__builtins__) inspected the dict class and leaked dict methods.
    for dict_method in ("keys", "values", "items", "get", "setdefault", "popitem", "fromkeys"):
        assert dict_method not in NameSpace.keywords


def test_namespace_exists_and_makevalid_for_builtins_and_dict_methods():
    """Builtins should collide as Python keywords while dict method names stay free."""
    ns = experiment.Experiment().namespace

    for builtin_name in ("len", "str", "int", "list", "open", "print", "range"):
        assert ns.exists(builtin_name) == "python keyword"
        renamed = ns.makeValid(builtin_name)
        assert renamed == f"{builtin_name}_2"
        assert ns.isValid(renamed)
        assert not ns.exists(renamed)

    for free_name in ("keys", "values", "items", "get"):
        assert ns.exists(free_name) is None
        assert ns.makeValid(free_name) == free_name


def test_makevalid_leading_underscore_numeric_suffix_collision():
    """Colliding names like '_1' must increment to '_2' instead of returning ''."""
    ns = experiment.Experiment().namespace

    assert ns.makeValid("_1") == "_1"
    ns.add("_1")

    next_name = ns.makeValid("_1")
    assert next_name == "_2"
    assert ns.isValid(next_name)
    assert not ns.exists(next_name)

    ns.add("_2")
    assert ns.makeValid("_1") == "_3"

    # Non-1 numeric suffixes with empty basename should also increment cleanly.
    ns.add("_5")
    assert ns.makeValid("_5") == "_6"


def test_makevalid_preserves_existing_stem_reuse_behavior():
    """Non-empty stems like 'trial_2' keep existing reuse and incrementing behavior."""
    ns = experiment.Experiment().namespace
    ns.add("item_2")

    # When 'item' itself is free, stripping '_2' reuses 'item'.
    assert ns.makeValid("item_2") == "item"

    # Once both 'item' and 'item_2' exist, incrementing advances to 'item_3'.
    ns.add("item")
    assert ns.makeValid("item_2") == "item_3"
