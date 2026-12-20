"""Headless unit tests for FontManager weights, cache lifetime, and GLFont.preload."""

import gc
from types import SimpleNamespace

import pytest

from psychopy.tools import fontmanager
from psychopy.tools.fontmanager import FontInfo, FontManager, GLFont


@pytest.fixture(autouse=True)
def restore_fontmanager_class_state():
    """Snapshot and restore FontManager class-level caches around each test."""
    saved_infos = {
        family: {style: list(infos) for style, infos in styles.items()}
        for family, styles in FontManager._fontInfos.items()
    }
    saved_gl_fonts = dict(FontManager._glFonts)
    saved_styles = list(FontManager.fontStyles)

    FontManager._fontInfos.clear()
    FontManager._glFonts.clear()
    FontManager.fontStyles[:] = []

    yield

    FontManager._fontInfos.clear()
    FontManager._fontInfos.update(saved_infos)
    FontManager._glFonts.clear()
    FontManager._glFonts.update(saved_gl_fonts)
    FontManager.fontStyles[:] = saved_styles


def test_get_fonts_matching_accepts_capitalized_and_padded_weight_names():
    """getFontsMatching normalizes capitalized and whitespace-padded weight names."""
    fm = FontManager.__new__(FontManager)
    reg_info = SimpleNamespace(path='reg.ttf')
    semi_info = SimpleNamespace(path='semi.ttf')
    bold_info = SimpleNamespace(path='bold.ttf')
    FontManager._fontInfos[b'TestFont'] = {
        b'Regular': [reg_info],
        b'SemiBold': [semi_info],
        b'Bold': [bold_info],
    }

    assert fm.getFontsMatching('TestFont', bold='Bold', fallback=False) == [bold_info]
    assert fm.getFontsMatching('TestFont', bold='Regular', fallback=False) == [reg_info]
    assert fm.getFontsMatching('TestFont', bold=' bold ', fallback=False) == [bold_info]
    assert fm.getFontsMatching('TestFont', bold='SemiBold', fallback=False) == [semi_info]
    assert fm.getFontsMatching('TestFont', bold='UnknownWeight', fallback=False) == [reg_info]


@pytest.mark.parametrize(
    'style_name,expected',
    [
        ('SemiBold', (600, False)),
        ('DemiBold', (600, False)),
        ('SemiBold Italic', (600, True)),
        ('ExtraLight', (200, False)),
        ('UltraLight', (200, False)),
        ('ExtraLight Oblique', (200, True)),
        ('ExtraBold', (800, False)),
        ('UltraBold', (800, False)),
        ('ExtraBlack', (950, False)),
        ('UltraBlack', (950, False)),
        ('Bold', (700, False)),
        ('Light', (300, False)),
        ('Regular', (400, False)),
        (b'SemiBold', (600, False)),
    ],
)
def test_booleans_from_style_name_matches_compound_weights(style_name, expected):
    """Compound weight names must match longest-first and not fall back to substrings."""
    fm = FontManager.__new__(FontManager)
    assert fm.booleansFromStyleName(style_name) == expected


def test_get_font_styles_for_family_accepts_str_and_bytes_keys():
    """getFontStylesForFamily resolves filesystem-encoded bytes keys for str inputs."""
    fm = FontManager.__new__(FontManager)
    FontManager._fontInfos[b'Noto Sans'] = {
        b'Regular': ['reg'],
        b'Bold': ['bold'],
    }
    FontManager._fontInfos['RawStrFamily'] = {'Italic': ['ital']}

    assert fm.getFontStylesForFamily('Noto Sans') == [b'Regular', b'Bold']
    assert fm.getFontStylesForFamily(b'Noto Sans') == [b'Regular', b'Bold']
    assert fm.getFontStylesForFamily('RawStrFamily') == ['Italic']
    assert fm.getFontStylesForFamily('NonExistentFamily') is None


def test_fontmanager_del_preserves_shared_class_caches():
    """Deleting a FontManager instance must not clear shared class-level caches."""
    FontManager._glFonts['shared_font'] = object()
    FontManager._fontInfos[b'SharedFamily'] = {b'Regular': ['info']}

    temp_fm = FontManager.__new__(FontManager)
    del temp_fm
    gc.collect()

    assert 'shared_font' in FontManager._glFonts
    assert b'SharedFamily' in FontManager._fontInfos

    # Instance-owned caches are still cleared on deletion without harming class caches
    own_gl = {'local_font': object()}
    own_info = {b'LocalFamily': {b'Regular': ['local']}}
    custom_fm = FontManager.__new__(FontManager)
    custom_fm._glFonts = own_gl
    custom_fm._fontInfos = own_info
    del custom_fm
    gc.collect()

    assert own_gl == {}
    assert own_info == {}
    assert 'shared_font' in FontManager._glFonts
    assert b'SharedFamily' in FontManager._fontInfos


def test_glfont_preload_passes_unicode_charcodes_to_fetch(monkeypatch):
    """GLFont.preload extracts Unicode charcode c[0], not glyph index c[1]."""
    class _FakeFace:
        def __init__(self, path):
            self.path = path

        def get_chars(self):
            return [
                (ord('A'), 36),
                (ord('B'), 37),
                (0x00E9, 99),
            ]

    monkeypatch.setattr(fontmanager.ft, 'Face', _FakeFace)

    glf = object.__new__(GLFont)
    glf.filename = 'dummy.ttf'
    glf.info = 'DummyFont'
    glf._size = 24
    glf.rasterScale = 1.0

    fetched = []
    glf.fetch = lambda charcodes, face=None: fetched.append(list(charcodes))

    glf.preload()
    assert fetched[-1] == ['A', 'B', '\u00e9']

    glf.preload(nMax=2)
    assert fetched[-1] == ['A', 'B']


def test_add_font_files_returns_added_font_infos(monkeypatch, tmp_path):
    """addFontFiles collects and returns FontInfo objects for loaded files."""
    f1 = tmp_path / 'alpha.ttf'
    f2 = tmp_path / 'beta.ttf'
    missing = tmp_path / 'missing.ttf'
    f1.write_bytes(b'dummy')
    f2.write_bytes(b'dummy')

    class _FakeFace:
        def __init__(self, path):
            stem = 'Alpha' if 'alpha' in path else 'Beta'
            self.family_name = stem.encode('utf-8')
            self.style_name = b'Regular'
            self.charmaps = [SimpleNamespace(encoding_name='FT_ENCODING_UNICODE')]
            self.num_faces = 1
            self.num_glyphs = 100
            self.units_per_EM = 1000
            self.is_fixed_width = False
            self.charmap = SimpleNamespace(index=0)

    monkeypatch.setattr(fontmanager.ft, 'Face', _FakeFace)

    fm = FontManager.__new__(FontManager)
    added = fm.addFontFiles([f1, missing, f2])

    assert len(added) == 2
    assert all(isinstance(info, FontInfo) for info in added)
    assert {info.family for info in added} == {'Alpha', 'Beta'}
    assert {info.path for info in added} == {f1, f2}
