# -*- coding: utf-8 -*-
"""Regression tests for bug fixes in psychopy.plugins."""

import hashlib
import importlib.metadata
import sys
import types

import pytest

import psychopy
from psychopy import logging
import psychopy.plugins as plugins
from psychopy.preferences import prefs


@pytest.mark.parametrize('method,hash_fn', [
    ('sha256', hashlib.sha256),
    ('md5', hashlib.md5),
])
def test_computeChecksum_includes_first_chunk(tmp_path, method, hash_fn):
    """Verify computeChecksum() hashes the entire file including the first 4096 bytes."""
    payloads = [
        b"",
        b"short plugin payload",
        b"x" * 4096,
        b"A" * 4096 + b"B" * 2048 + b"C" * 5000,
    ]
    for idx, data in enumerate(payloads):
        fpath = tmp_path / f"sample_{idx}.bin"
        fpath.write_bytes(data)
        expected = hash_fn(data).hexdigest()
        assert plugins.computeChecksum(str(fpath), method=method) == expected

    # Mutating only the first byte of a multi-chunk file must change the checksum
    fpathA = tmp_path / "large_a.bin"
    fpathB = tmp_path / "large_b.bin"
    fpathA.write_bytes(b"1" + b"Z" * 8192)
    fpathB.write_bytes(b"2" + b"Z" * 8192)
    assert (
        plugins.computeChecksum(str(fpathA), method=method)
        != plugins.computeChecksum(str(fpathB), method=method)
    )


def test_listPlugins_unloaded(monkeypatch):
    """Verify listPlugins(which='unloaded') returns installed plugins not yet loaded."""
    monkeypatch.setattr(
        plugins,
        '_installed_plugins_',
        {'plugin-a': {}, 'plugin-b': {}, 'plugin-c': {}},
    )
    monkeypatch.setattr(plugins, '_loaded_plugins_', {'plugin-a': {}})

    assert plugins.listPlugins('all') == ['plugin-a', 'plugin-b', 'plugin-c']
    assert plugins.listPlugins('loaded') == ['plugin-a']
    assert plugins.listPlugins('unloaded') == ['plugin-b', 'plugin-c']

    # None loaded -> all installed plugins are unloaded
    monkeypatch.setattr(plugins, '_loaded_plugins_', {})
    assert plugins.listPlugins('unloaded') == ['plugin-a', 'plugin-b', 'plugin-c']

    # All loaded -> no unloaded plugins
    monkeypatch.setattr(
        plugins,
        '_loaded_plugins_',
        {'plugin-a': {}, 'plugin-b': {}, 'plugin-c': {}},
    )
    assert plugins.listPlugins('unloaded') == []


def test_loadPlugin_clears_previously_failed_plugin(monkeypatch):
    """Verify loadPlugin() removes a plugin from _failed_plugins_ once it loads."""
    monkeypatch.setattr(plugins, '_installed_plugins_', {})
    monkeypatch.setattr(plugins, '_loaded_plugins_', {})
    monkeypatch.setattr(plugins, '_failed_plugins_', [])

    pluginName = 'demo-recoverable-plugin'
    assert plugins.loadPlugin(pluginName) is False
    assert pluginName in plugins.listPlugins('failed')

    # Register a valid entry point targeting a temporary namespace under psychopy
    target = types.SimpleNamespace()
    monkeypatch.setattr(psychopy, '_test_plugin_target', target, raising=False)
    ep = importlib.metadata.EntryPoint(
        name='bound_attr',
        value='psychopy.logging:LogFile',
        group='psychopy._test_plugin_target',
    )
    plugins._installed_plugins_[pluginName] = {
        'psychopy._test_plugin_target': {'bound_attr': ep}
    }

    assert plugins.loadPlugin(pluginName) is True
    assert plugins.isPluginLoaded(pluginName) is True
    assert pluginName not in plugins.listPlugins('failed')
    assert target.bound_attr is logging.LogFile


def test_loadPlugin_keeps_plugin_in_failed_when_entry_point_fails(monkeypatch):
    """Verify loadPlugin() keeps a plugin in _failed_plugins_ if an entry point fails to load."""
    monkeypatch.setattr(plugins, '_installed_plugins_', {})
    monkeypatch.setattr(plugins, '_loaded_plugins_', {})
    monkeypatch.setattr(plugins, '_failed_plugins_', [])

    pluginName = 'broken-ep-plugin'
    target = types.SimpleNamespace()
    monkeypatch.setattr(psychopy, '_test_broken_plugin_target', target, raising=False)
    ep = importlib.metadata.EntryPoint(
        name='missing_attr',
        value='psychopy.logging:NonExistentSymbolForTest',
        group='psychopy._test_broken_plugin_target',
    )
    plugins._installed_plugins_[pluginName] = {
        'psychopy._test_broken_plugin_target': {'missing_attr': ep}
    }

    assert plugins.loadPlugin(pluginName) is True
    assert pluginName in plugins.listPlugins('failed')


def test_refreshBundlePaths_discovers_valid_bundles(tmp_path, monkeypatch):
    """Verify refreshBundlePaths() scans full bundle subdirectories and adds valid ones."""
    # Valid bundle whose dist name matches its directory name
    validDir = tmp_path / 'my_bundle'
    validMeta = validDir / 'my_bundle-1.0.dist-info'
    validMeta.mkdir(parents=True)
    (validMeta / 'METADATA').write_text(
        "Metadata-Version: 2.1\nName: my_bundle\nVersion: 1.0\n",
        encoding='utf-8',
    )

    # Mismatched bundle whose dist name does not match its directory name
    mismatchDir = tmp_path / 'wrong_dir'
    mismatchMeta = mismatchDir / 'other_pkg-1.0.dist-info'
    mismatchMeta.mkdir(parents=True)
    (mismatchMeta / 'METADATA').write_text(
        "Metadata-Version: 2.1\nName: other_pkg\nVersion: 1.0\n",
        encoding='utf-8',
    )

    # Empty directory and regular file should be skipped cleanly
    (tmp_path / 'empty_dir').mkdir()
    (tmp_path / 'notes.txt').write_text("not a bundle", encoding='utf-8')

    monkeypatch.setitem(prefs.paths, 'packages', str(tmp_path))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(plugins, '_installed_plugins_', {})

    found = plugins.refreshBundlePaths()

    assert found == ['my_bundle']
    assert str(validDir) in sys.path
    assert str(mismatchDir) not in sys.path
