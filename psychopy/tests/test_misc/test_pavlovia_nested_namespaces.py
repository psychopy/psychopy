# -*- coding: utf-8 -*-
"""Tests for nested Pavlovia/GitLab namespace handling (GitHub issue #5408)."""
import io
from types import SimpleNamespace

import pytest

pavlovia = pytest.importorskip("psychopy.projects.pavlovia")


class _DummyDialog:
    lastMessage = None
    returnValue = None

    def __init__(self, parent, message="", style=0):
        type(self).lastMessage = message

    def ShowModal(self):
        return type(self).returnValue


@pytest.mark.parametrize(
    "remoteUrl, expected",
    [
        (
            "https://gitlab.pavlovia.org/st-andrews/aleslab/stepTrack2022.git\n",
            "st-andrews/aleslab/stepTrack2022",
        ),
        (
            "https://gitlab.pavlovia.org/user-name/sub.group/my-proj.v1.git\n",
            "user-name/sub.group/my-proj.v1",
        ),
        (
            "https://gitlab.pavlovia.org/st-andrews/aleslab/my.git.study.git\n",
            "st-andrews/aleslab/my.git.study",
        ),
        (
            "git@gitlab.pavlovia.org:st-andrews/aleslab/stepTrack2022.git\n",
            "st-andrews/aleslab/stepTrack2022",
        ),
        (
            "https://oauth2:token@gitlab.pavlovia.org/st-andrews/aleslab/stepTrack2022.git\n",
            "st-andrews/aleslab/stepTrack2022",
        ),
        (
            "https://gitlab.pavlovia.org/simple/project.git\n",
            "simple/project",
        ),
        (
            "https://github.com/st-andrews/aleslab/stepTrack2022.git\n",
            None,
        ),
        (
            "git@github.com:st-andrews/aleslab/stepTrack2022.git\n",
            None,
        ),
        (
            "https://gitlab.pavlovia.org/group/.git\n",
            None,
        ),
        (
            "https://gitlab.pavlovia.org/group//repo.git\n",
            None,
        ),
        ("", None),
    ],
)
def test_getNameWithNamespace_parses_nested_and_scp_urls(
    monkeypatch, tmp_path, remoteUrl, expected
):
    class _FakePopen:
        def __init__(self, *args, **kwargs):
            pass

        def communicate(self):
            return remoteUrl, ""

    monkeypatch.setattr(pavlovia, "haveGit", True)
    monkeypatch.setattr(pavlovia.subprocess, "Popen", _FakePopen)

    assert pavlovia.getNameWithNamespace(tmp_path) == expected


def test_getNamespace_nested_prefers_exact_full_path():
    searchCalls = []
    otherSpace = SimpleNamespace(id=1, path="aleslab", full_path="other-uni/aleslab")
    targetSpace = SimpleNamespace(id=2, path="aleslab", full_path="st-andrews/aleslab")
    topLevelSpace = SimpleNamespace(id=3, path="aleslab", full_path="aleslab")

    class _FakeNamespaces:
        def list(self, search=None):
            searchCalls.append(search)
            return [otherSpace, targetSpace, topLevelSpace]

    session = object.__new__(pavlovia.PavloviaSession)
    session.doRefreshToken = lambda: None
    session.__dict__["gitlab"] = SimpleNamespace(namespaces=_FakeNamespaces())

    matchedNested = session.getNamespace("st-andrews/aleslab")
    assert matchedNested is targetSpace
    assert searchCalls[-1] == "aleslab"

    matchedTop = session.getNamespace("aleslab")
    assert matchedTop is topLevelSpace
    assert searchCalls[-1] == "aleslab"

    assert session.getNamespace("nonexistent/aleslab") is None

    # A subgroup with the same leaf path must not match a top-level query
    session.__dict__["gitlab"] = SimpleNamespace(
        namespaces=SimpleNamespace(list=lambda search=None: [otherSpace])
    )
    assert session.getNamespace("aleslab") is None


def test_getNamespace_falls_back_to_path_without_full_path():
    legacySpace = SimpleNamespace(id=7, path="mygroup")

    class _FakeNamespaces:
        def list(self, search=None):
            return [legacySpace]

    session = object.__new__(pavlovia.PavloviaSession)
    session.doRefreshToken = lambda: None
    session.__dict__["gitlab"] = SimpleNamespace(namespaces=_FakeNamespaces())

    assert session.getNamespace("mygroup") is legacySpace


def test_createProject_already_taken_uses_target_namespace(monkeypatch, tmp_path):
    requestedGets = []

    class _FakeRemoteProject:
        def repository_tree(self):
            raise pavlovia.gitlab.exceptions.GitlabGetError("404 Tree Not Found")

        def get_id(self):
            return 4242

    class _FakeProjects:
        def create(self, projDict):
            raise pavlovia.gitlab.exceptions.GitlabCreateError(
                "Name has already been taken"
            )

        def get(self, projectPath):
            requestedGets.append(projectPath)
            return _FakeRemoteProject()

    createdCalls = []

    def _fakePavloviaProject(projId, localRoot=""):
        createdCalls.append((projId, localRoot))
        return SimpleNamespace(id=projId, localRoot=localRoot)

    monkeypatch.setattr(pavlovia, "PavloviaProject", _fakePavloviaProject)

    session = object.__new__(pavlovia.PavloviaSession)
    session.doRefreshToken = lambda: None
    session.username = "alice"
    session._user = {"username": "alice"}
    session.gitlab = SimpleNamespace(projects=_FakeProjects())
    session.getNamespace = lambda ns: SimpleNamespace(id=99)

    session.createProject(
        name="stepTrack2022",
        namespace="st-andrews/aleslab",
        localRoot=str(tmp_path),
    )
    assert requestedGets[-1] == "st-andrews/aleslab/stepTrack2022"
    assert createdCalls[-1] == (4242, str(tmp_path))

    session.createProject(
        name="soloExp",
        namespace="",
        localRoot=str(tmp_path),
    )
    assert requestedGets[-1] == "alice/soloExp"


def test_newRepo_nested_namespace_uses_leaf_folder_and_returns_repo(
    monkeypatch, tmp_path
):
    (tmp_path / "existing.txt").write_text("data", encoding="utf-8")

    fakeRepo = object()
    _DummyDialog.lastMessage = None
    _DummyDialog.returnValue = pavlovia.wx.ID_YES
    monkeypatch.setattr(pavlovia.wx, "MessageDialog", _DummyDialog)

    monkeypatch.setattr(pavlovia, "knownProjects", {})
    proj = dict.__new__(pavlovia.PavloviaProject)
    proj.stringId = "st-andrews/aleslab/stepTrack2022"
    proj.localRoot = str(tmp_path)
    proj._project = SimpleNamespace(repository_tree=lambda: [{"name": "README.md"}])

    cloneRoots = []

    def _fakeCloneRepo(infoStream=None):
        cloneRoots.append(proj.localRoot)
        return fakeRepo

    proj.cloneRepo = _fakeCloneRepo

    result = proj.newRepo(infoStream=io.StringIO())

    assert proj.localRoot == tmp_path / "stepTrack2022"
    assert cloneRoots == [tmp_path / "stepTrack2022"]
    assert "stepTrack2022" in _DummyDialog.lastMessage
    assert "aleslabstepTrack2022" not in _DummyDialog.lastMessage
    assert result is fakeRepo


def test_getProject_known_nested_project_logs_in_via_root_namespace(
    monkeypatch, tmp_path
):
    fullPath = "st-andrews/aleslab/stepTrack2022"
    loginCalls = []

    class _FakeResp:
        def json(self):
            return {"experiment": {"id": 123}}

    class _FakeHttpSession:
        def get(self, url):
            return _FakeResp()

    fakeSession = SimpleNamespace(user=None, session=_FakeHttpSession())

    def _fakeLogin(user, rememberMe=False):
        loginCalls.append((user, rememberMe))
        fakeSession.user = {"username": user}

    projectSentinel = SimpleNamespace(id=fullPath)

    monkeypatch.setattr(pavlovia, "haveGit", True)
    monkeypatch.setattr(pavlovia, "getGitRoot", lambda f: str(tmp_path))
    monkeypatch.setattr(pavlovia, "getNameWithNamespace", lambda f: fullPath)
    monkeypatch.setattr(pavlovia, "getCurrentSession", lambda: fakeSession)
    monkeypatch.setattr(
        pavlovia,
        "knownProjects",
        {fullPath: {"id": fullPath, "idNumber": 123}},
    )
    monkeypatch.setattr(pavlovia, "knownUsers", {"st-andrews": {"token": "abc"}})
    monkeypatch.setattr(pavlovia, "login", _fakeLogin)
    monkeypatch.setattr(
        pavlovia,
        "PavloviaProject",
        lambda projId, localRoot="": projectSentinel,
    )

    result = pavlovia.getProject(tmp_path / "exp.psyexp")

    assert result is projectSentinel
    assert loginCalls == [("st-andrews", True)]


@pytest.mark.parametrize(
    "remoteUrl, expectedPath",
    [
        (
            "https://gitlab.pavlovia.org/st-andrews/aleslab/my.git.study.git",
            "st-andrews/aleslab/my.git.study",
        ),
        (
            "git@gitlab.pavlovia.org:st-andrews/aleslab/stepTrack2022.git",
            "st-andrews/aleslab/stepTrack2022",
        ),
    ],
)
def test_getProject_untracked_nested_remote_strips_git_suffix_and_logs_in(
    monkeypatch, tmp_path, remoteUrl, expectedPath
):
    loginCalls = []
    getProjectCalls = []

    class _FakeSession:
        user = None

        def getProject(self, namespaceName, localRoot=""):
            getProjectCalls.append((namespaceName, localRoot))
            return SimpleNamespace(id=namespaceName, localRoot=localRoot)

    fakeSession = _FakeSession()

    def _fakeLogin(user, rememberMe=False):
        loginCalls.append((user, rememberMe))
        fakeSession.user = {"username": user}

    fakeRepo = SimpleNamespace(remotes=[SimpleNamespace(urls=[remoteUrl])])

    monkeypatch.setattr(pavlovia, "haveGit", True)
    monkeypatch.setattr(pavlovia, "getGitRoot", lambda f: str(tmp_path))
    monkeypatch.setattr(pavlovia, "getNameWithNamespace", lambda f: None)
    monkeypatch.setattr(pavlovia, "getCurrentSession", lambda: fakeSession)
    monkeypatch.setattr(pavlovia, "knownProjects", {})
    monkeypatch.setattr(pavlovia, "knownUsers", {"st-andrews": {"token": "abc"}})
    monkeypatch.setattr(pavlovia, "login", _fakeLogin)
    monkeypatch.setattr(
        pavlovia,
        "git",
        SimpleNamespace(Repo=lambda root: fakeRepo),
        raising=False,
    )

    result = pavlovia.getProject(tmp_path / "exp.psyexp")

    assert loginCalls == [("st-andrews", True)]
    assert getProjectCalls == [(expectedPath, str(tmp_path))]
    assert result.repo is fakeRepo
