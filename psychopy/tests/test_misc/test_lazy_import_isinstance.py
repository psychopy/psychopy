"""Tests for isinstance and issubclass on lazy-imported classes (issue #2064)."""

import inspect
import sys
from importlib.machinery import ModuleSpec

from psychopy.contrib.lazy_import import ScopeReplacer, lazy_import


def _make_dummy_module(monkeypatch, mod_name="_dummy_lazy_mod_2064"):
    """Register a synthetic module factory in sys.meta_path to verify lazy loading."""
    # Counts exec_module calls, so tests can tell whether the module was loaded.
    loaded = {"count": 0}

    class DummyLoader:
        @staticmethod
        def create_module(spec):
            return None

        @staticmethod
        def exec_module(module):
            loaded["count"] += 1

            # Two-level hierarchy, used to test isinstance and issubclass
            # against a parent class and a subclass.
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

    # Put the finder first so it resolves mod_name. monkeypatch restores
    # sys.meta_path after the test.
    monkeypatch.setattr(sys, "meta_path", [DummyFinder(), *sys.meta_path])
    # Remove any cached copy so the module is loaded again for this test.
    sys.modules.pop(mod_name, None)
    return mod_name, loaded


def test_lazy_import_defers_until_used_and_supports_isinstance(monkeypatch):
    """Calling a lazy-imported class and checking isinstance(inst, LazyCls) returns True."""
    mod_name, loaded = _make_dummy_module(monkeypatch, "_dummy_lazy_isinstance_2064")
    # pkg_scope stands in for a module namespace. lazy_import() puts
    # placeholders (ScopeReplacer objects) into it instead of the real classes.
    pkg_scope = {}
    lazy_import(pkg_scope, f"from {mod_name} import BaseStim, ChildStim")

    caller_BaseStim = pkg_scope["BaseStim"]
    caller_ChildStim = pkg_scope["ChildStim"]
    # Before first use the names are placeholders and nothing is imported.
    # __class__ is read via object.__getattribute__ to bypass the proxy,
    # which would otherwise trigger the import.
    assert object.__getattribute__(caller_BaseStim, "__class__").__bases__ == (
        ScopeReplacer,
    )
    assert loaded["count"] == 0
    assert mod_name not in sys.modules

    # Calling the placeholder loads the module once and builds a real instance.
    inst = caller_BaseStim("stim1")
    assert loaded["count"] == 1
    assert inst.label == "stim1"
    # isinstance accepts the placeholder as the class argument. The tuple form
    # is checked as well, because isinstance handles tuples separately.
    assert isinstance(inst, caller_BaseStim)
    assert isinstance(inst, (int, caller_BaseStim))
    # An unrelated object must still be rejected.
    assert not isinstance("not-a-stim", caller_BaseStim)

    # An instance created directly from the real module (bypassing the
    # placeholder) must match the placeholders of its class and parent class.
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

    # Import the real module explicitly, without instantiating any class, so
    # issubclass is tested before the placeholders have been called.
    import importlib

    mod = importlib.import_module(mod_name)
    assert loaded["count"] == 1
    # The real subclass is a subclass of the placeholder for its parent class,
    # also when the placeholder is one entry of a tuple.
    assert issubclass(mod.ChildStim, LazyBase)
    assert issubclass(mod.ChildStim, (str, LazyBase))
    # A builtin type that is unrelated to the class must be rejected.
    assert not issubclass(int, LazyChild)
    # inspect.isclass must report True for the placeholder.
    assert inspect.isclass(LazyBase)
