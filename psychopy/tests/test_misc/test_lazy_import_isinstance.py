"""Tests for isinstance and issubclass on lazy-imported classes (issue #2064)."""

import inspect
import sys
from importlib.machinery import ModuleSpec

from psychopy.contrib.lazy_import import ScopeReplacer, lazy_import


def _make_dummy_module(monkeypatch, mod_name="_dummy_lazy_mod_2064"):
    """Register a synthetic module factory in sys.meta_path to verify lazy loading."""
    loaded = {"count": 0}

    class DummyLoader:
        @staticmethod
        def create_module(spec):
            return None

        @staticmethod
        def exec_module(module):
            loaded["count"] += 1

            class BaseStim:
                def __init__(self, label="ok"):
                    self.label = label

            class ChildStim(BaseStim):
                pass

            module.BaseStim = BaseStim
            module.ChildStim = ChildStim

    class DummyFinder:
        @staticmethod
        def find_spec(fullname, path, target=None):
            if fullname == mod_name:
                return ModuleSpec(fullname, DummyLoader())
            return None

    monkeypatch.setattr(sys, "meta_path", [DummyFinder(), *sys.meta_path])
    sys.modules.pop(mod_name, None)
    return mod_name, loaded


def test_lazy_import_defers_until_used_and_supports_isinstance(monkeypatch):
    """Calling a lazy-imported class and checking isinstance(inst, LazyCls) returns True."""
    mod_name, loaded = _make_dummy_module(monkeypatch, "_dummy_lazy_isinstance_2064")
    pkg_scope = {}
    lazy_import(pkg_scope, f"from {mod_name} import BaseStim, ChildStim")

    caller_BaseStim = pkg_scope["BaseStim"]
    caller_ChildStim = pkg_scope["ChildStim"]
    assert object.__getattribute__(caller_BaseStim, "__class__").__bases__ == (
        ScopeReplacer,
    )
    assert loaded["count"] == 0
    assert mod_name not in sys.modules

    inst = caller_BaseStim("stim1")
    assert loaded["count"] == 1
    assert inst.label == "stim1"
    assert isinstance(inst, caller_BaseStim)
    assert isinstance(inst, (int, caller_BaseStim))
    assert not isinstance("not-a-stim", caller_BaseStim)

    real_child = sys.modules[mod_name].ChildStim("child1")
    assert isinstance(real_child, caller_ChildStim)
    assert isinstance(real_child, caller_BaseStim)


def test_lazy_import_supports_issubclass_and_isclass(monkeypatch):
    """Lazy-imported classes support issubclass(..., LazyCls) and inspect.isclass."""
    mod_name, loaded = _make_dummy_module(monkeypatch, "_dummy_lazy_subclass_2064")
    pkg_scope = {}
    lazy_import(pkg_scope, f"from {mod_name} import BaseStim, ChildStim")

    LazyBase = pkg_scope["BaseStim"]
    LazyChild = pkg_scope["ChildStim"]
    assert loaded["count"] == 0

    # First check via issubclass before any explicit instantiation
    import importlib

    mod = importlib.import_module(mod_name)
    assert loaded["count"] == 1
    assert issubclass(mod.ChildStim, LazyBase)
    assert issubclass(mod.ChildStim, (str, LazyBase))
    assert not issubclass(int, LazyChild)
    assert inspect.isclass(LazyBase)
