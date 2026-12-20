"""AST-based compatibility checks across all PsychoPy Coder demos."""

import ast
import time
from pathlib import Path

from psychopy import demos

_CODER_DEMOS_DIR = Path(demos.__file__).parent / 'coder'
_REMOVED_SOUND_ATTRS = frozenset(
    {'init', 'audioLib', 'audioDriver', 'pyoSndServer', 'pygame'}
)
_REMOVED_MPL_BACKENDS = frozenset({'qt4agg', 'qt4cairo', 'gtk', 'gtkagg', 'gtkcairo'})


def _iter_coder_demo_files():
    """Return sorted paths to all Python scripts under psychopy/demos/coder."""
    files = sorted(_CODER_DEMOS_DIR.rglob('*.py'))
    assert files, f'No coder demos found under {_CODER_DEMOS_DIR}'
    return files


def _parse_demo(path):
    """Parse a coder demo Python file into an AST."""
    source = path.read_text(encoding='utf-8')
    return ast.parse(source, filename=str(path))


def test_all_coder_demos_have_valid_python_syntax():
    """Every Coder demo must parse cleanly under the active Python version."""
    errors = []
    for path in _iter_coder_demo_files():
        try:
            _parse_demo(path)
        except SyntaxError as exc:
            rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()
            errors.append(f'{rel}:{exc.lineno}: {exc.msg}')
    assert not errors, 'Syntax errors in Coder demos:\n' + '\n'.join(errors)


def test_coder_demos_time_imports_exist():
    """All `from time import ...` names must exist in Python 3's time module."""
    errors = []
    for path in _iter_coder_demo_files():
        tree = _parse_demo(path)
        rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == 'time':
                for alias in node.names:
                    if alias.name != '*' and not hasattr(time, alias.name):
                        errors.append(f'{rel}:{node.lineno}: time.{alias.name}')
    assert not errors, 'Removed time imports in Coder demos:\n' + '\n'.join(errors)


def test_coder_demos_matplotlib_use_order_and_backends():
    """`matplotlib.use(...)` must use a supported backend before pylab/pyplot import."""
    errors = []
    for path in _iter_coder_demo_files():
        tree = _parse_demo(path)
        rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()

        first_pyplot_line = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in ('pylab', 'matplotlib.pyplot'):
                        if first_pyplot_line is None or node.lineno < first_pyplot_line:
                            first_pyplot_line = node.lineno
            elif isinstance(node, ast.ImportFrom):
                if node.module == 'pylab' or (
                    node.module == 'matplotlib'
                    and any(a.name == 'pyplot' for a in node.names)
                ) or node.module == 'matplotlib.pyplot':
                    if first_pyplot_line is None or node.lineno < first_pyplot_line:
                        first_pyplot_line = node.lineno

        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == 'matplotlib'
                and node.func.attr == 'use'
            ):
                if first_pyplot_line is not None and node.lineno > first_pyplot_line:
                    errors.append(
                        f'{rel}:{node.lineno}: matplotlib.use() called after '
                        f'pylab/pyplot import at line {first_pyplot_line}'
                    )
                if node.args and isinstance(node.args[0], ast.Constant):
                    backend = str(node.args[0].value)
                    if backend.lower() in _REMOVED_MPL_BACKENDS:
                        errors.append(
                            f'{rel}:{node.lineno}: removed matplotlib backend {backend!r}'
                        )
    assert not errors, 'Invalid matplotlib.use() calls in Coder demos:\n' + '\n'.join(errors)


def test_coder_demos_avoid_removed_sound_attributes():
    """Coder demos must not reference removed legacy psychopy.sound attributes."""
    errors = []
    for path in _iter_coder_demo_files():
        tree = _parse_demo(path)
        rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == 'sound'
                and node.attr in _REMOVED_SOUND_ATTRS
            ):
                errors.append(f'{rel}:{node.lineno}: sound.{node.attr}')
    assert not errors, 'Removed sound API usage in Coder demos:\n' + '\n'.join(errors)


def test_coder_demos_use_psychopy_hardware_labjacks():
    """Coder demos must import LabJack through psychopy.hardware.labjacks."""
    errors = []
    for path in _iter_coder_demo_files():
        tree = _parse_demo(path)
        rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == 'labjack':
                errors.append(f'{rel}:{node.lineno}: from labjack import ...')
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'labjack' or alias.name.startswith('labjack.'):
                        errors.append(f'{rel}:{node.lineno}: import {alias.name}')
    assert not errors, 'Bare labjack imports in Coder demos:\n' + '\n'.join(errors)


def test_iohub_coder_demos_avoid_patchstim():
    """ioHub Coder demos must not reference deprecated visual.PatchStim."""
    iohub_dir = _CODER_DEMOS_DIR / 'iohub'
    errors = []
    for path in sorted(iohub_dir.rglob('*.py')):
        tree = _parse_demo(path)
        rel = path.relative_to(_CODER_DEMOS_DIR).as_posix()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == 'visual'
                and node.attr == 'PatchStim'
            ):
                errors.append(f'{rel}:{node.lineno}: visual.PatchStim')
    assert not errors, 'Deprecated visual.PatchStim in iohub demos:\n' + '\n'.join(errors)
