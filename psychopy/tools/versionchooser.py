#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Part of the PsychoPy library
# Copyright (C) 2002-2018 Jonathan Peirce (C) 2019-2025 Open Science Tools Ltd.
# Distributed under the terms of the GNU General Public License (GPL).
"""PsychoPy Version Chooser to specify version within experiment scripts.
"""

import os
import sys
import re
import subprocess  # for git commandline invocation
from collections import OrderedDict
from subprocess import CalledProcessError
import psychopy  # for currently loaded version
from psychopy import prefs
# the following will all have been imported so import here and reload later
from psychopy import logging, tools, web, constants, preferences, __version__
from importlib import reload
from packaging.version import Version, InvalidVersion, VERSION_PATTERN

USERDIR = prefs.paths['userPrefsDir']
VER_SUBDIR = 'versions'
VERSIONSDIR = os.path.join(USERDIR, VER_SUBDIR)

# cache because checking github for remote version tags can be slow
_localVersionsCache = []
_remoteVersionsCache = []

# define ranges of PsychoPy versions which support each Python version
versionMap = OrderedDict({
    Version('2.7'): (Version("0.0"), Version("2020.2.0")),
    Version('3.6'): (Version("1.9"), Version("2022.1.0")),
    Version('3.8'): (Version("2022.1.0"), Version("2025.2.0")),
    Version('3.10'): (Version("2023.2.0"), None),
    Version('3.11'): (Version("2026.2.0"), None),
    Version('3.14'): (Version("2027.1.0"), None)
})
# fill out intermediate versions
for n in range(16):
    v = Version(f"3.{n}")
    av = max([key for key in versionMap if key <= v])
    versionMap[v] = versionMap[av]
# parse current psychopy version
psychopyVersion = Version(__version__)
_versionPatternRe = re.compile(r"^\s*" + VERSION_PATTERN + r"\s*$", re.VERBOSE | re.IGNORECASE)


def parseVersionSafely(version, fallback=Version("0")):
    """
    Wrapper around packaging.version.parse which avoids raising an InvalidVersionError, making it
    safer to use on potentially inconsistent version strings.

    Checks for valid version string before parsing, then tries:
    - With all but numbers, dots and keywords removed
    - With all but numbers and dots removed
    Finally, if the version number is still invalid, will return whatever is supplied as
    `fallback` rather than raising an error.

    Parameters
    ----------
    version : str
        Version string to parse
    fallback : Version
        Value to return if version fails to parse

    Returns
    -------
    Version
        Parsed version string
    """
    # if version is already parsed, return unchanged
    if isinstance(version, Version):
        return version
    # if not a string, make into a string
    if not isinstance(version, str):
        version = str(version)
    # if version is already valid, do normal parsing
    if _versionPatternRe.fullmatch(version):
        return Version(version)
    # if dev number, use value up to it
    if "dev" in version:
        version = version[:version.find("dev")].rstrip(".")
    # try stripping all but numbers, dots and keywords
    cleaned = "".join(
        re.findall(
            r"\d|\.|(?<![a-zA-Z])(?:alpha|beta|preview|pre|post|rev|rc|dev|[abcr])(?![a-zA-Z])",
            version,
            re.IGNORECASE,
        )
    )
    if _versionPatternRe.fullmatch(cleaned):
        return Version(cleaned)
    # try stripping all but numbers and dots
    cleaned = "".join(
        re.findall(r"\d|\.", version)
    )
    if _versionPatternRe.fullmatch(cleaned):
        return Version(cleaned)
    # finally, try just in case and return fallback on fail
    try:
        return Version(cleaned)
    except InvalidVersion:
        return fallback


class VersionRange:
    def __init__(self, first=None, last=None):
        self.first = first
        self.last = last

    @property
    def first(self):
        return self._first

    @first.setter
    def first(self, value):
        self._first = value
        # Only parse non-Version inputs; Version(Version(...)) raises TypeError.
        if self._first is not None and not isinstance(self._first, Version):
            self._first = Version(self._first)

    @property
    def last(self):
        return self._last

    @last.setter
    def last(self, value):
        self._last = value
        # Only parse non-Version inputs; Version(Version(...)) raises TypeError.
        if self._last is not None and not isinstance(self._last, Version):
            self._last = Version(self._last)

    def __contains__(self, item):
        # enforce Version type
        if isinstance(item, str):
            item = Version(item)
        # if not less than or greater than, assume contains
        lt = self > item
        gt = self < item
        return not any((lt, gt))

    def __eq__(self, other):
        return other in self

    def __lt__(self, other):
        # if no first version, nothing is less than
        if self.last is None:
            return False
        # enforce Version type
        if isinstance(other, str):
            other = Version(other)
        # otherwise compare to first version
        return self.last < other

    def __le__(self, other):
        return self < other or other == self

    def __gt__(self, other):
        # if no last version, nothing is greater than
        if self.first is None:
            return False
        # enforce Version type
        if isinstance(other, str):
            other = Version(other)
        # otherwise compare to first version
        return self.first > other

    def __ge__(self, other):
        return self > other or other in self

    def __str__(self):
        first = self.first
        if first is None:
            first = "up"
        last = self.last
        if last is None:
            last = "latest"

        return _translate("{} to {}").format(first, last)


# ideally want localization for error messages
# but don't want to have the lib/ depend on app/, drat
# from psychopy.localization import _translate  # ideal
def _translate(string):
    """placeholder (non)function
    """
    return string


def getPsychoJSVersionStr(currentVersion, preferredVersion=''):
    """Get the PsychoJS version string for a given PsychoPy version
    taking into account:
    - the current/requested version
    - the fact that early PsychoJS versions did not include minor version
    - PsychoJS versions do not use rc1 or dev1 suffixes"""
    if preferredVersion == '':
        useVerStr = currentVersion
    elif preferredVersion == 'latest':
        useVerStr = latestVersion()
    else:
        useVerStr = fullVersion(preferredVersion)

    # do we shorten minor versions ('3.4.2' to '3.4')?
    # only from 3.2 onwards
    if (Version('3.2')) <= Version(useVerStr) < Version('2021') \
            and len(useVerStr.split('.')) > 2:
        # e.g. 2020.2 not 2021.2.5
        useVerStr = '.'.join(useVerStr.split('.')[:2])
    elif len(useVerStr.split('.')) > 3:
        # e.g. 2021.1.0 not 2021.1.0.dev3
        useVerStr = '.'.join(useVerStr.split('.')[:3])
    # PsychoJS doesn't have additional rc1 or dev1 releases
    for versionSuffix in ["rc", "dev", "post", "a", "b", "beta"]:
        if versionSuffix in useVerStr:
            useVerStr = useVerStr.split(versionSuffix)[0]

    return useVerStr


def useVersion(requestedVersion):
    """Manage paths and checkout psychopy libraries for requested versions
    of PsychoPy.

    requestedVersion :
        A string with the requested version of PsychoPy to be used.

        Can be major.minor.patch, e.g., '1.83.01', or a partial version,
        such as '1.81', or even '1'; uses the most
        recent version within that series.

        'latest' means the most recent release having a tag on github.

    returns:
        Returns the current (new) version if it was successfully loaded.
        Raises a RuntimeError if git is needed and not present, or if
        other PsychoPy modules have already been loaded. Raises a
        subprocess CalledProcessError if an invalid git tag/version was
        checked out.

    Usage (at the top of an experiment script):

        from psychopy import useVersion
        useVersion('1.80')
        from psychopy import visual, event, ...

    See also:
        ensureMinimal()
    """
    requestedVersion = str(requestedVersion)

    # Sanity Checks
    imported = _psychopyComponentsImported()
    if imported:
        msg = _translate("Please request a version before importing any "
                         "PsychoPy modules. (Found: {})")
        raise RuntimeError(msg.format(imported))

    # Expand 'latest' or a partial tag into a concrete version first so
    # Python compatibility is checked against the actual target release.
    reqdMajorMinorPatch = fullVersion(requestedVersion)
    logging.exp('Requested: useVersion({}) = {}'.format(requestedVersion,
                                                        reqdMajorMinorPatch))
    if not reqdMajorMinorPatch:
        msg = _translate('Unknown version `{}`')
        raise ValueError(msg.format(requestedVersion))

    # make sure PsychoPy and Python versions match
    ensurePythonCompatibility(reqdMajorMinorPatch)

    if not os.path.isdir(VERSIONSDIR):
        _clone(reqdMajorMinorPatch)  # Allow the versions subdirectory to be built

    if psychopy.__version__ != reqdMajorMinorPatch:
        # Switching required, so make sure `git` is available.
        if not _gitPresent():
            msg = _translate("Please install git; needed by useVersion()")
            raise RuntimeError(msg)

        # Setup Requested Version
        _switchToVersion(reqdMajorMinorPatch)

        # Reload!
        reload(psychopy)
        reload(preferences)
        reload(constants)
        reload(logging)
        reload(web)
        if _versionTuple(reqdMajorMinorPatch) >= (1, 80):
            reload(tools)  # because this file is within tools

        # TODO check for other submodules that have already been imported

    logging.exp('Version now set to: {}'.format(psychopy.__version__))
    return psychopy.__version__


def ensurePythonCompatibility(requestedVersion):
    """
    Ensure that the requested version of PsychoPy is compatible with the currently running version of Python, raising
    an EnvironmentError if not.

    Parameters
    ----------
    requestedVersion : str
        PsychoPy version being requested (e.g. "2023.2.0")
    """
    # Expand special names like 'latest' before parsing, and accept Version instances directly.
    if requestedVersion in ('', 'latest', None):
        requestedVersion = latestVersion()
    if not isinstance(requestedVersion, Version):
        requestedVersion = Version(requestedVersion)

    # get Python version
    pyVersion = Version(".".join(
        [str(sys.version_info.major), str(sys.version_info.minor)]
    ))
    # get first and last PsychoPy version to support it
    if pyVersion in versionMap:
        firstVersion, lastVersion = versionMap[pyVersion]
    else:
        lowerKeys = [key for key in versionMap if key <= pyVersion]
        if lowerKeys:
            firstVersion, lastVersion = versionMap[max(lowerKeys)]
        else:
            firstVersion, lastVersion = (None, None)
    # check supported
    _msg = _translate(
        "Requested PsychoPy version {requested} does not support installed Python version {py}. The {mode} version "
        "of PsychoPy to support {py} was version {key}.\n"
        "\n"
        "Try either choosing a different version of PsychoPy or installing a different version of Python - some "
        "standalone PsychoPy releases include installers for multiple versions."
    ).format(requested=requestedVersion, py=pyVersion, mode="{mode}", key="{key}")
    if firstVersion is not None and firstVersion > requestedVersion:
        # if Python version is too new for PsychoPy...
        raise EnvironmentError(_msg.format(mode="first", key=firstVersion))

    if lastVersion is not None and lastVersion < requestedVersion:
        # if PsychoPy version is too new for Python...
        raise EnvironmentError(_msg.format(mode="last", key=lastVersion))


def ensureMinimal(requiredVersion):
    """Raise a RuntimeError if the current version < `requiredVersion`.

    See also: useVersion()
    """
    if _versionTuple(psychopy.__version__) < _versionTuple(requiredVersion):
        msg = _translate('Required minimal version `{}` not met ({}).')
        raise RuntimeError(msg.format(requiredVersion, psychopy.__version__))
    return psychopy.__version__


def _versionTuple(versionStr):
    """Returns a tuple of int's (1, 81, 3) from a string version '1.81.03'

    Tuples allow safe version comparisons (unlike strings).
    """
    try:
        v = (versionStr.strip('.') + '.0.0.0').split('.')[:3]
    except (AttributeError, ValueError):
        raise ValueError('Bad version string: `{}`'.format(versionStr))
    return int(v[0]), int(v[1]), int(v[2])


def _switchToVersion(requestedVersion):
    """Checkout (or clone then checkout) the requested version, set sys.path
    so that the new version will be found when import is called. Upon exit,
    the checked out version remains checked out, but the sys.path reverts.

    NB When installed with pip/easy_install PsychoPy will live in
    a site-packages directory, which should *not* be removed as it may
    contain other relevant and needed packages.
    """

    if not os.path.exists(prefs.paths['userPrefsDir']):
        os.mkdir(prefs.paths['userPrefsDir'])
    try:
        if os.path.exists(VERSIONSDIR):
            _checkout(requestedVersion)
        else:
            _clone(requestedVersion)
    except (CalledProcessError, OSError) as e:
        if 'did not match any file(s) known to git' in str(e):
            msg = _translate("'{}' is not a valid PsychoPy version.").format(requestedVersion)
            logging.error(msg)
            raise RuntimeError(msg)
        else:
            raise

    # make sure the checked-out version comes first on the python path:
    sys.path = [VERSIONSDIR] + sys.path
    logging.exp('Prepended `{}` to sys.path'.format(VERSIONSDIR))


def versionOptions(local=True):
    """Available major.minor versions suitable for a drop-down list.

    local=True is fast to search (local only);
        False is slower and variable duration (queries github)

    Returns major.minor versions e.g. 1.83, major e.g., 1., and 'latest'.
    To get patch level versions, use availableVersions().
    """
    majorMinor = sorted(
        list({'.'.join(v.split('.')[:2])
              for v in availableVersions(local=local)}),
        key=Version, 
        reverse=True)
    major = sorted(list({v.split('.')[0] for v in majorMinor}), key=Version, reverse=True)
    special = ['latest']
    return special + major + majorMinor


def _localVersions(forceCheck=False):
    global _localVersionsCache
    if forceCheck or not _localVersionsCache:
        if not os.path.isdir(VERSIONSDIR):
            return [psychopy.__version__]
        else:
            cmd = 'git tag'
            tagInfo = subprocess.check_output(cmd.split(), cwd=VERSIONSDIR,
                                              env=constants.ENVIRON).decode('UTF-8')
            allTags = tagInfo.splitlines()
            _localVersionsCache = sorted(allTags, key=Version, reverse=True)
    return _localVersionsCache


def _remoteVersions(forceCheck=False):
    global _remoteVersionsCache
    if forceCheck or not _remoteVersionsCache:
        try:
            cmd = 'git ls-remote --tags https://github.com/psychopy/versions'
            tagInfo = subprocess.check_output(cmd.split(),
                                              env=constants.ENVIRON,
                                              stderr=subprocess.PIPE)
        except (CalledProcessError, OSError):
            pass
        else:
            allTags = [line.split('refs/tags/')[1]
                       for line in tagInfo.decode().splitlines()
                       if '^{}' not in line]
            # ensure most recent (i.e., highest) first
            _remoteVersionsCache = sorted(allTags, key=Version, reverse=True)
    return _remoteVersionsCache


def _versionFilter(versions, wxVersion):
    """Returns all versions that are compatible with the Python and WX running PsychoPy

    Parameters
    ----------
    versions: list
        All available (valid) selections for the version to be chosen

    Returns
    -------
    list
        All valid selections for the version to be chosen that are compatible with Python version used
    """

    # msg = _translate("Filtering versions of PsychoPy only compatible with Python 3.")
    # logging.info(msg)
    versions = [ver for ver in versions
                if ver == 'latest'
                or Version(ver) >= Version('1.90')
                and len(ver) > 1]

    # Get WX Compatibility
    compatibleWX = '4.0'
    if wxVersion is not None and Version(wxVersion) >= Version(compatibleWX):
        # msg = _translate("wx version: {}. Filtering versions of "
        #                  "PsychoPy only compatible with wx >= version {}".format(wxVersion,
        #                                                                       compatibleWX))
        # logging.info(msg)
        return [ver for ver in versions
                if ver == 'latest'
                or Version(ver) > Version('1.85.04')
                and len(ver) > 1]
    return versions


def availableVersions(local=True, forceCheck=False):
    """Return all available (valid) selections for the version to be chosen.
    Use local=False to obtain those only available via download
    (i.e., not yet local but could be).

    Everything returned has the form Major.minor.patchLevel, as strings.
    """
    try:
        if local:
            return _localVersions(forceCheck)
        else:
            return sorted(
                list(set([psychopy.__version__] + _localVersions(forceCheck) + _remoteVersions(
                    forceCheck))),
                key=Version,
                reverse=True)
    except subprocess.CalledProcessError:
        return []

def fullVersion(partial):
    """Expands a special name or a partial tag to the highest patch level
    in that series, e.g., '1.81' -> '1.81.03'; '1.' -> '1.83.01'
    'latest' -> '1.83.01' (whatever is most recent). Returns '' if no match.

    Idea: 'dev' could mean 'upstream master'.
    """
    # expects availableVersions() return a reverse-sorted list
    if partial in ('', 'latest', None):
        return latestVersion()
    for tag in availableVersions(local=False):
        if tag.startswith(partial):
            return tag
    return ''


def latestVersion():
    """Returns the most recent version available on github
    (or locally if can't access github)
    """
    return availableVersions()[0]


def currentTag():
    """Returns the current tag name from the version repository
    """
    cmd = 'git describe --always --tag'.split()
    tag = subprocess.check_output(cmd, cwd=VERSIONSDIR,
                                  env=constants.ENVIRON).decode('UTF-8').split('-')[0]
    return tag


def _checkout(requestedVersion):
    """Look for a Maj.min.patch requested version, download (fetch) if needed.
    """
    # Check tag of repo
    if currentTag() == requestedVersion:
        return requestedVersion

    # See if the tag already exists in repos
    if requestedVersion not in _localVersions(forceCheck=True):
        # Grab new tags
        msg = _translate("Couldn't find version {} locally. Trying github...")
        logging.info(msg.format(requestedVersion))

        out, stdout, stderr = _call_process(f"git fetch github --tags")

        # check error code
        if out.returncode != 0:
            logging.error(stderr)
            raise ChildProcessError(
                'Error: process exited with code {}, check log for '
                'output.'.format(out.returncode))

        # is requested here now? forceCheck to refresh cache
        if requestedVersion not in _localVersions(forceCheck=True):
            msg = _translate("{} is not currently available.")
            logging.error(msg.format(requestedVersion))
            return ''

    # Checkout the requested tag
    out, stdout, stderr = _call_process(f"git reset --hard") # in case of any accidental local changes
    out, stdout, stderr = _call_process(f"git checkout {requestedVersion}") #

    # check error code
    if out.returncode != 0:
        logging.error(stderr)
        raise ChildProcessError(
            'Error: process exited with code {}, check log for '
            'output.'.format(out.returncode))

    logging.exp(f"Success:  git checkout {requestedVersion}")

    return requestedVersion


def _clone(requestedVersion):
    """Download (clone) all versions, then checkout the requested version.
    """
    assert not os.path.exists(VERSIONSDIR), 'use `git fetch` not `git clone`'
    print(_translate('Downloading the PsychoPy Library from Github '
                     '(may take a while)'))
    cmd = ('git clone -o github https://github.com/psychopy/versions ' +
           VER_SUBDIR)
    print(cmd)
    subprocess.check_output(cmd.split(), cwd=USERDIR,
                            env=constants.ENVIRON).decode('UTF-8')

    return _checkout(requestedVersion)


def _gitPresent():
    """Check for git on command-line, return bool.
    """
    try:
        gitvers = subprocess.check_output('git --version'.split(),
                                          stderr=subprocess.PIPE,
                                          env=constants.ENVIRON).decode('UTF-8')
    except (CalledProcessError, OSError):
        gitvers = ''
    return bool(gitvers.startswith('git version'))


def _psychopyComponentsImported():
    return [name for name in globals() if name in psychopy.__all__]

def _call_process(cmd, log=True):
    """Convenience call to open subprocess, and pipe stdout to debug"""
    if type(cmd) in [str, bytes]:
        cmd = cmd.split()
    out = subprocess.Popen(
        cmd,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        cwd=VERSIONSDIR,
        env=constants.ENVIRON)
    stdout, stderr = out.communicate()
    if log:
        logging.debug(stdout)

    return out, stdout, stderr