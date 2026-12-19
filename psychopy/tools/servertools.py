import sys
import time
from urllib.parse import urlencode
import webbrowser
import requests
from pathlib import Path
from subprocess import Popen, PIPE
from psychopy import logging
from psychopy import __version__ as currentVersion
from psychopy.tools import versionchooser


class Server:
    """
    Object representing a command-line HTTP server.
    """

    instances = {}

    def __new__(cls, cwd, port=9002):
        # if server already open at this port, return it instead
        if port in cls.instances:
            return cls.instances[port]
        # Create an uninitialized instance; __init__ registers it only after
        # the subprocess starts successfully so failed launches do not poison
        # the instances cache.
        instance = super(Server, cls).__new__(cls)
        instance._initialized = False

        return instance

    def __init__(self, cwd, port=9002):
        # Python always invokes __init__ after __new__ returns an instance of
        # this class, so skip re-initialization for cached server instances.
        if getattr(self, "_initialized", False):
            return
        # store details
        self.cwd = Path(cwd)
        self.port = port
        # construct command
        self.command = [sys.executable, "-m", "http.server", str(port)]
        # start process
        self.process = Popen(
            self.command,
            bufsize=1,
            cwd=cwd,
            stdout=PIPE,
            stderr=PIPE,
            shell=False,
            universal_newlines=True,
        )
        type(self).instances[port] = self
        self._initialized = True
        time.sleep(.1)
        # log server start
        logging.info(f"Local server started on port {port} in directory {cwd}")

    def kill(self):
        """
        Close this server by terminating its subprocess.
        """
        # Only stop if this exact instance is still the active server for its
        # port, preventing an already-killed instance from closing a newer one.
        if not hasattr(self, "port") or type(self).instances.get(self.port) is not self:
            return
        # kill subprocess
        self.process.terminate()
        time.sleep(.1)
        # log server stopped
        logging.info(f"Local server on port {self.port} stopped")
        # remove reference to process
        del type(self).instances[self.port]
        self._initialized = False

    def openInBrowser(self, params=None):
        """
        Open this server's landing page in browser

        Parameters
        ----------
        params : dict
            Parameters to append to the URL
        """
        # construct url
        url = f"http://localhost:{self.port}"
        # append params
        if params:
            url += f"?{urlencode(params)}"
        # open
        webbrowser.open(url)
    
    def __del__(self):
        self.kill()


def getPsychoJS(cwd, useVersion=''):
    """
    Download and save the current version of the PsychoJS library.

    Useful for debugging, amending scripts.
    """
    ver = versionchooser.getPsychoJSVersionStr(currentVersion, useVersion)
    # pathify lib path
    libPath = Path(cwd) / "lib"
    # make sure lib path exists
    if not libPath.is_dir():
        libPath.mkdir(parents=True)
    # iterate through allowed extensions
    for ext in ['css', 'iife.js', 'iife.js.map', 'js', 'js.LEGAL.txt', 'js.map']:
        # work out final path to write to
        file = libPath / ("psychojs-{}.{}".format(ver, ext))
        # skip if it already exists
        if file.exists():
            continue
        # otherwise, get from url
        req = requests.get(f"https://lib.pavlovia.org/psychojs-{ver}.{ext}")
        # write to file
        file.write_bytes(req.content)

    print("##### PsychoJS libs downloaded to {} #####\n".format(libPath))