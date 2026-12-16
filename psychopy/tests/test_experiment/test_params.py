import re
import inspect
from pathlib import Path
from ..utils import _q, _lb, _rb, _d, _sl
from psychopy import experiment
from psychopy.experiment import Param, utils as exputils


class TestStyle:
    """
    Tests for grammar, spelling, case conventions & PsychoPy-isms in user-facing
    strings
    """

    keywords = {
        # PsychoPy keywords
        'routine': "Routine",
        'component': "Component",
        'param': "Param",
        'parameter': "Parameter",
        'standalone routine': "Standalone Routine",
        'Standalone routine': "Standalone Routine",
        # our brand names
        'psychopy': "PsychoPy",
        'psychojs': "PsychoJS",
        'pavlovia': "Pavlovia",
        'surveyjs': "SurveyJS",
        # other brand names
        'python': "Python",
        'py': "Py",
        'excel': "Excel",
        'gazepoint': "GazePoint",
        'eyelink': "EyeLink",
        'opengl': "OpenGL",
        # initialisms
        'json': "JSON",
        'rtl': "RTL",
        'ltr': "LTR",
        'url': "URL",
        'html': "HTML",
        'js': "JS",
        'ip': "IP",
        'rt': "RT"
    }
    # add sentence start versions
    for kw in keywords.copy():
        keywords[kw.capitalize()] = keywords[kw]

    def setup_class(self):
        # dummy experiment to dump class instances in
        exp = experiment.Experiment()
        # list of dicts:
        # - 'name': element name
        # - 'instance': element instance
        # - 'class': element class
        # - 'file': def file
        self.cases = []
        # populate cases list
        for name, cls in experiment.getAllElements().items():
            # create basic instance of class
            try:
                emt = cls(exp=exp)
            except TypeError:
                emt = cls(exp=exp, parentName="")
            # get file in which class was defined
            file = Path(inspect.getfile(cls))
            # append to cases
            self.cases.append({
                'name': name,
                'instance': emt,
                'class': cls,
                'file': file
            })

    @staticmethod
    def capitalizeKeywords(phrase):
        """
        Appropriately capitalize any uses of keywords (e.g. PsychoPy rather
        than psychopy) in a given phrase

        Parameters
        ----------
        phrase : str, re.Match
            Phrase to process. If called from `re.sub`, will extract first match.
        """
        # if being called from re.sub, use the first match
        if isinstance(phrase, re.Match):
            phrase = phrase[1]

        for pattern, repl in TestStyle.keywords.items():
            # replace any keywords which are an entire word
            phrase = re.sub(pattern=(
                "(?:"
                f"(?<= )({pattern})(?= )"  # space before and after
                f"|(?<= )({pattern})$"  # space before and line end after
                f"|(?<= )({pattern})(?=[^\\w\\s]+)"  # space before and punctuation after
                f"|(?<=[^\\w\\s/])({pattern})(?=[^\\w\\s]+)"  # punctuation before and punctuation after
                f"|^({pattern})(?= )"  # line start before and space after
                f"|^({pattern})(?=[^\\w\\s]+)"  # line start before and punctuation after
                f"|^({pattern})$"  # line start before and line end after
                ")"
                r"(?=(?:[^`]*`[^`]*`)*[^`]*$)"  # even number of backticks after, i.e. not `quoted`
            ), string=phrase, repl=repl)

        return phrase

    def test_case(self):
        """
        Labels should all be in `Sentence case` - first word (and first word after
        full stop) capitalized, the rest lower. Apart from keywords.
        """
        def _validate(compName, paramName, value, sanitized):
            # # uncomment this and comment the assertion to make substitutions now
            # content = case['file'].read_text()
            # content = re.sub(
            #     pattern=(
            #         r"(?<=_translate\()[\"']"
            #         + re.escape(value) +
            #         r"[\"'](?=\))"
            #     ),
            #     string=content,
            #     repl='"' + sanitized + '"'
            # )
            # case['file'].write_text(content)
            # check value
            assert value == sanitized, (
                f"Found incorrect case in label/hint for param {paramName} "
                f"of {compName}: wanted '{sanitized}', got '{value}'."
            )
        for case in self.cases:
            # iterate through params from instance
            for paramName, param in case['instance'].params.items():
                # check that hint has keywords capitalized
                sanitizedHint = self.capitalizeKeywords(param.hint)
                _validate(
                    compName=case['name'],
                    paramName=paramName,
                    value=param.hint,
                    sanitized=sanitizedHint,
                )
                # check that label is in sentence case with keywords capitalized
                sanitizedLabel = self.capitalizeKeywords(param.label.capitalize())
                _validate(
                    compName=case['name'],
                    paramName=paramName,
                    value=param.label,
                    sanitized=sanitizedLabel,
                )

    def test_localized_deprecation(self):
        """
        Make sure that new components are using _translate rather than _localized
        """
        for case in self.cases:
            # get file contents
            content = case['file'].read_text()
            # look for _localized
            isLocalized = re.compile(
                r"(_localized\[)"
                r"([^\]]*)"
                r"(\])"
            )
            # make sure we don't use _localize
            assert not re.findall(
                pattern=isLocalized,
                string=content
            ), "Use of _localized found in %(file)s." % case


def test_param_str():
    """
    Test that params convert to str as expected in both Python and JS
    """
    sl = "\\"
    cases = [
        # Regular string
        {"obj": Param("Hello there", "str"),
         "py": f"{_q}Hello there{_q}",
         "js": f"{_q}Hello there{_q}"},
        # Enforced string
        {"obj": Param("\\, | or /", "str", canBePath=False),
         "py": f"{_q}{_sl}, \\| or /{_q}",
         "js": f"{_q}{_sl}, \\| or /{_q}"},
        # Dollar string
        {"obj": Param("$win.color", "str"),
         "py": f"win.color",
         "js": f"psychoJS.window.color"},
        # Integer
        {"obj": Param("1", "int"),
         "py": f"1",
         "js": f"1"},
        # Float
        {"obj": Param("1", "num"),
         "py": f"1.0",
         "js": f"1.0"},
        # File path
        {"obj": Param("C:/Downloads/file.ext", "file"),
         "py": f"{_q}C:/Downloads/file.ext{_q}",
         "js": f"{_q}C:/Downloads/file.ext{_q}"},
        # Table path
        {"obj": Param("C:/Downloads/file.csv", "table"),
         "py": f"{_q}C:/Downloads/file.csv{_q}",
         "js": f"{_q}C:/Downloads/file.csv{_q}"},
        # Color
        {"obj": Param("red", "color"),
         "py": f"{_q}red{_q}",
         "js": f"{_q}red{_q}"},
        # RGB Color
        {"obj": Param("0.7, 0.7, 0.7", "color"),
         "py": f"{_lb}0.7, 0.7, 0.7{_rb}",
         "js": f"{_lb}0.7, 0.7, 0.7{_rb}"},
        # Code
        {"obj": Param("win.color", "code"),
         "py": f"win.color",
         "js": f"psychoJS.window.color"},
        # Extended code
        {"obj": Param("for x in y:\n\tprint(y)", "extendedCode"),
         "py": f"for x in y:\n\tprint{_lb}y{_rb}",
         "js": f"for x in y:\n\tprint{_lb}y{_rb}"},  # this will change when snipped2js is fully working
        # List
        {"obj": Param("1, 2, 3", "list"),
         "py": f"{_lb}1, 2, 3{_rb}",
         "js": f"{_lb}1, 2, 3{_rb}"},
        # Extant file path marked as str
        {"obj": Param(__file__, "str"),
         "py": f"{_q}{__file__.replace(sl, '/')}{_q}",
         "js": f"{_q}{__file__.replace(sl, '/')}{_q}"},
        # Nonexistent file path marked as str
        {"obj": Param("C:\\\\Downloads\\file.csv", "str"),
         "py": f"{_q}C:/Downloads/file.csv{_q}",
         "js": f"{_q}C:/Downloads/file.csv{_q}"},
        # Underscored file path marked as str
        {"obj": Param("C:\\\\Downloads\\_file.csv", "str"),
         "py": f"{_q}C:/Downloads/_file.csv{_q}",
         "js": f"{_q}C:/Downloads/_file.csv{_q}"},
        # Escaped $ in str
        {"obj": Param("This costs \\$4.20", "str"),
         "py": f"{_q}This costs {_d}4.20{_q}",
         "js": f"{_q}This costs {_d}4.20{_q}"},
        # Unescaped \ in str
        {"obj": Param("This \\ that", "str"),
         "py": f"{_q}This {_sl} that{_q}",
         "js": f"{_q}This {_sl} that{_q}"},
        # Name containing "var" (should no longer return blank as of #4336)
        {"obj": Param("variableName", "code"),
         "py": f"variableName",
         "js": f"variableName"},
        # Color param with a $
        {"obj": Param("$letterColor", "color"),
         "py": f"letterColor",
         "js": f"letterColor"},
        # Double quotes naked list
        {'obj': Param("\"left\", \"down\", \"right\"", "list"),
         'py': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}",
         'js': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}"},
        # Single quotes naked list
        {'obj': Param("\'left\', \'down\', \'right\'", "list"),
         'py': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}",
         'js': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}"},
        # Single quotes tuple syntax
        {'obj': Param("(\'left\', \'down\', \'right\')", "list"),
         'py': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}",
         'js': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}"},
        # Single quotes list syntax
        {'obj': Param("[\'left\', \'down\', \'right\']", "list"),
         'py': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}",
         'js': f"{_lb}{_q}left{_q}, {_q}down{_q}, {_q}right{_q}{_rb}"},
        # Single value
        {'obj': Param("\"left\"", "list"),
         'py': f"{_lb}{_q}left{_q}{_rb}"},
        # Single value list syntax
        {'obj': Param("[\"left\"]", "list"),
         'py': f"{_lb}{_q}left{_q}{_rb}"},
        # Variable name
        {'obj': Param("$left", "list"),
         'py': r"left",
         'js': r"left"},
        # f strings as code with a newline (GitHub issue #3476)
        # (uncomment when JS resolves as described below)
        # {'obj': Param("$f\"I would like a \\n line break here\"", "str"), 
        #  'py': r"f\"I would like a \\n line break here\"",
        #  'js': r"`I would like a \\n line break here`"},
        # backslash in file path (GitHub issue #3734)
        {'obj': Param("path\\to\\resource", "str", canBePath=True),
         'py': r"'path/to/resource'",
         'js': r"'path/to/resource'"},
        # dollar sign in string (GitHub issue #4259)
        {'obj': Param("$Math.E+'$'", "str"),
         'py': r"Math\.E\+'\$'",
         'js': r"\(Math.E \+ \"\$\"\)"},
    ]

    # Take note of what the script target started as
    initTarget = exputils.scriptTarget
    # Try each case
    for case in cases:
        # Test Python
        if "py" in case:
            exputils.scriptTarget = "PsychoPy"
            assert re.fullmatch(case['py'], str(case['obj'])), \
                f"`{repr(case['obj'])}` should match the regex `{case['py']}`, but it was `{case['obj']}`"
        # Test JS
        if "js" in case:
            exputils.scriptTarget = "PsychoJS"
            assert re.fullmatch(case['js'], str(case['obj'])), \
                f"`{repr(case['obj'])}` should match the regex `{case['js']}`, but it was `{case['obj']}`"
    # Set script target back to init
    exputils.scriptTarget = initTarget


def test_param_str_by_type():
    """
    Test that params convert to str as expected in both Python and JS, for a variety of
    combinations of valType and inputType
    """
    cases = [
        # --- str ---
        # Plain string
        {
            'val': "Hello there",
            'valType': "str", 'inputType': "single",
            'py': f"{_q}Hello there{_q}", 'js': f"{_q}Hello there{_q}"
        },
        # Empty string
        {
            'val': "",
            'valType': "str", 'inputType': "single",
            'py': f"{_q}{_q}", 'js': f"{_q}{_q}"
        },
        # Dollar string
        {
            'val': "$win.color",
            'valType': "str", 'inputType': "single",
            'py': r"win\.color", 'js': r"psychoJS\.window\.color"
        },
        # Dollar string from a multi-line input
        {
            'val': "$myText",
            'valType': "str", 'inputType': "multi",
            'py': r"myText", 'js': r"myText"
        },
        # String from a dropdown
        {
            'val': "center",
            'valType': "str", 'inputType': "choice",
            'py': f"{_q}center{_q}", 'js': f"{_q}center{_q}"
        },
        # String from a font picker
        {
            'val': "Arial",
            'valType': "str", 'inputType': "font",
            'py': f"{_q}Arial{_q}", 'js': f"{_q}Arial{_q}"
        },
        # --- extendedStr ---
        # Multi-line string (line break should be escaped)
        {
            'val': "Line one\nLine two",
            'valType': "extendedStr", 'inputType': "multi",
            'py': rf"{_q}Line one\\nLine two{_q}", 'js': rf"{_q}Line one\\nLine two{_q}"
        },
        # Multi-line dollar string (line break should be kept)
        {
            'val': "$x = 1\ny = 2",
            'valType': "extendedStr", 'inputType': "multi",
            'py': "x = 1\ny = 2", 'js': "x = 1\ny = 2"
        },
        # --- file ---
        # File path
        {
            'val': "stimuli/face.png",
            'valType': "file", 'inputType': "file",
            'py': rf"{_q}stimuli/face\.png{_q}", 'js': rf"{_q}stimuli/face\.png{_q}"
        },
        # File path with backslash (should become forward slash)
        {
            'val': "stimuli\\face.png",
            'valType': "file", 'inputType': "file",
            'py': rf"{_q}stimuli/face\.png{_q}", 'js': rf"{_q}stimuli/face\.png{_q}"
        },
        # File path as a variable
        {
            'val': "$myImage",
            'valType': "file", 'inputType': "file",
            'py': r"myImage", 'js': r"myImage"
        },
        # Conditions file
        {
            'val': "conditions.xlsx",
            'valType': "file", 'inputType': "conditions",
            'py': rf"{_q}conditions\.xlsx{_q}", 'js': rf"{_q}conditions\.xlsx{_q}"
        },
        # Sound file
        {
            'val': "sound.wav",
            'valType': "file", 'inputType': "soundFile",
            'py': rf"{_q}sound\.wav{_q}", 'js': rf"{_q}sound\.wav{_q}"
        },
        # --- table ---
        # Table path
        {
            'val': "conditions.xlsx",
            'valType': "table", 'inputType': "table",
            'py': rf"{_q}conditions\.xlsx{_q}", 'js': rf"{_q}conditions\.xlsx{_q}"
        },
        # --- device ---
        # Device name
        {
            'val': "default",
            'valType': "device", 'inputType': "device",
            'py': f"{_q}default{_q}", 'js': f"{_q}default{_q}"
        },
        # --- num ---
        # Float from a str
        {
            'val': "1.5",
            'valType': "num", 'inputType': "single",
            'py': r"1\.5", 'js': r"1\.5"
        },
        # Int from a spinner (should become float)
        {
            'val': 2,
            'valType': "num", 'inputType': "spin",
            'py': r"2\.0", 'js': r"2\.0"
        },
        # Blank
        {
            'val': "",
            'valType': "num", 'inputType': "single",
            'py': r"None"
        },
        # --- int ---
        # Int from a str
        {
            'val': "3",
            'valType': "int", 'inputType': "spin",
            'py': r"3", 'js': r"3"
        },
        # Int from a float (should truncate)
        {
            'val': 3.7,
            'valType': "int", 'inputType': "single",
            'py': r"3", 'js': r"3"
        },
        # --- color ---
        # Named color
        {
            'val': "red",
            'valType': "color", 'inputType': "color",
            'py': f"{_q}red{_q}", 'js': f"{_q}red{_q}"
        },
        # RGB color
        {
            'val': "0.5, 0.5, 0.5",
            'valType': "color", 'inputType': "color",
            'py': f"{_lb}0\\.5, 0\\.5, 0\\.5{_rb}", 'js': f"{_lb}0\\.5, 0\\.5, 0\\.5{_rb}"
        },
        # Color as a variable
        {
            'val': "$myColor",
            'valType': "color", 'inputType': "color",
            'py': r"myColor", 'js': r"myColor"
        },
        # --- code ---
        # Code without a $
        {
            'val': "myVar",
            'valType': "code", 'inputType': "single",
            'py': r"myVar", 'js': r"myVar"
        },
        # Code with a redundant $
        {
            'val': "$myVar",
            'valType': "code", 'inputType': "single",
            'py': r"myVar", 'js': r"myVar"
        },
        # Code with an escaped $
        {
            'val': "\\$myVar",
            'valType': "code", 'inputType': "single",
            'py': r"\$myVar", 'js': r"\$myVar"
        },
        # Code from a tuple (should become an array in JS)
        {
            'val': (1, 2),
            'valType': "code", 'inputType': "single",
            'py': r"\(1, 2\)", 'js': r"\[1, 2\]"
        },
        # --- extendedCode ---
        # Multi-line code
        {
            'val': "x = 1\nprint(x)",
            'valType': "extendedCode", 'inputType': "multi",
            'py': r"x = 1\nprint\(x\)", 'js': r"x = 1\nprint\(x\)"
        },
        # --- list (no $, values are literals) ---
        # Naked list of numbers
        {
            'val': "1, 2, 3",
            'valType': "list", 'inputType': "single",
            'py': r"\[1, 2, 3\]", 'js': r"\[1, 2, 3\]"
        },
        # Tuple syntax (should become a list)
        {
            'val': "(1, 2)",
            'valType': "list", 'inputType': "single",
            'py': r"\[1, 2\]", 'js': r"\[1, 2\]"
        },
        # List syntax
        {
            'val': "[1, 2]",
            'valType': "list", 'inputType': "single",
            'py': r"\[1, 2\]", 'js': r"\[1, 2\]"
        },
        # Single number (should be wrapped)
        {
            'val': "5",
            'valType': "list", 'inputType': "single",
            'py': r"\[5\]", 'js': r"\[5\]"
        },
        # Naked list of quoted strings
        {
            'val': "'y', 'n'",
            'valType': "list", 'inputType': "single",
            'py': rf"\[{_q}y{_q}, {_q}n{_q}\]", 'js': rf"\[{_q}y{_q}, {_q}n{_q}\]"
        },
        # Single quoted string (should be wrapped)
        {
            'val': "\"left\"",
            'valType': "list", 'inputType': "single",
            'py': rf"\[{_q}left{_q}\]", 'js': rf"\[{_q}left{_q}\]"
        },
        # Naked list of unquoted strings (should be quoted)
        {
            'val': "a, b",
            'valType': "list", 'inputType': "single",
            'py': rf"\[{_q}a{_q}, {_q}b{_q}\]", 'js': rf"\[{_q}a{_q}, {_q}b{_q}\]"
        },
        # Single unquoted string (should be quoted and wrapped)
        {
            'val': "variableName",
            'valType': "list", 'inputType': "single",
            'py': rf"\[{_q}variableName{_q}\]", 'js': rf"\[{_q}variableName{_q}\]"
        },
        # Unquoted string with a space
        {
            'val': "variable name",
            'valType': "list", 'inputType': "single",
            'py': rf"\[{_q}variable name{_q}\]", 'js': rf"\[{_q}variable name{_q}\]"
        },
        # Python constants (should be translated in JS)
        {
            'val': "True, None",
            'valType': "list", 'inputType': "single",
            'py': r"\[True, None\]", 'js': r"\[true, null\]"
        },
        # Blank (should be an empty list)
        {
            'val': "",
            'valType': "list", 'inputType': "single",
            'py': r"\[\]", 'js': r"\[\]"
        },
        # Actual list rather than a str
        {
            'val': [1, 2],
            'valType': "list", 'inputType': "single",
            'py': r"\[1, 2\]", 'js': r"\[1, 2\]"
        },
        # Actual tuple rather than a str (should become a list)
        {
            'val': (1, 2),
            'valType': "list", 'inputType': "single",
            'py': r"\[1, 2\]", 'js': r"\[1, 2\]"
        },
        # --- list (with $, values are code) ---
        # Variable name (should not be wrapped)
        {
            'val': "$variableName",
            'valType': "list", 'inputType': "single",
            'py': r"variableName", 'js': r"variableName"
        },
        # Naked list of variables (should be wrapped)
        {
            'val': "$x, y",
            'valType': "list", 'inputType': "single",
            'py': r"\[x, y\]", 'js': r"\[x, y\]"
        },
        # List syntax of variables
        {
            'val': "$[x, y]",
            'valType': "list", 'inputType': "single",
            'py': r"\[x, y\]", 'js': r"\[x, y\]"
        },
        # Tuple syntax (should become an array in JS)
        {
            'val': "$(1, 2)",
            'valType': "list", 'inputType': "single",
            'py': r"\(1, 2\)", 'js': r"\[1, 2\]"
        },
        # --- list (fileList) ---
        # Naked list of file paths (each should be quoted)
        {
            'val': "a.png, b.png",
            'valType': "list", 'inputType': "fileList",
            'py': rf"\[{_q}a\.png{_q}, ?{_q}b\.png{_q}\]", 'js': rf"\[{_q}a\.png{_q}, ?{_q}b\.png{_q}\]"
        },
        # List syntax of file paths
        {
            'val': "['a.png', 'b.png']",
            'valType': "list", 'inputType': "fileList",
            'py': rf"\[{_q}a\.png{_q}, ?{_q}b\.png{_q}\]", 'js': rf"\[{_q}a\.png{_q}, ?{_q}b\.png{_q}\]"
        },
        # Mix of dollar and plain file paths
        {
            'val': "$myFile, b.png",
            'valType': "list", 'inputType': "fileList",
            'py': rf"\[myFile, ?{_q}b\.png{_q}\]", 'js': rf"\[myFile, ?{_q}b\.png{_q}\]"
        },
        # --- fixedList ---
        # Selection from a multi-choice control
        {
            'val': "['red', 'blue']",
            'valType': "fixedList", 'inputType': "multiChoice",
            'py': rf"\[{_q}red{_q}, {_q}blue{_q}\]", 'js': rf"\[{_q}red{_q}, {_q}blue{_q}\]"
        },
        # --- bool ---
        # True
        {
            'val': True,
            'valType': "bool", 'inputType': "bool",
            'py': r"True", 'js': r"true"
        },
        # False
        {
            'val': False,
            'valType': "bool", 'inputType': "bool",
            'py': r"False", 'js': r"false"
        },
        # True from a str
        {
            'val': "True",
            'valType': "bool", 'inputType': "bool",
            'py': r"True", 'js': r"true"
        },
        # --- dict ---
        # Dict
        {
            'val': {'a': 1},
            'valType': "dict", 'inputType': "dict",
            'py': rf"\{{{_q}a{_q}: 1\}}", 'js': rf"\{{{_q}a{_q}: 1\}}"
        },
    ]

    # Take note of what the script target started as
    initTarget = exputils.scriptTarget
    try:
        for case in cases:
            # create param
            param = Param(case['val'], case['valType'], inputType=case['inputType'])
            # check output for each target
            for key, target in [('py', "PsychoPy"), ('js', "PsychoJS")]:
                if key not in case:
                    continue
                exputils.scriptTarget = target
                output = str(param)
                assert re.fullmatch(case[key], output), (
                    f"{repr(param)} with inputType={case['inputType']!r} should match the "
                    f"regex `{case[key]}` in {target}, but it was `{output}`"
                )
    finally:
        # Set script target back to init
        exputils.scriptTarget = initTarget


def test_dollar_sign_syntax():
    # Define some param values, along with values which Param.dollarSyntax should return
    cases = [
        # Valid dollar and redundant dollar
        {'val': f"$hello $there",
         'ans': f"hello {_d}there",
         'valid': False},
        # Valid dollar and scaped dollar
        {'val': "$hello \\$there",
         'ans': r"hello \\\$there",
         'valid': False},
        # Just redundant dollar
        {'val': "hello $there",
         'ans': f"hello {_d}there",
         'valid': False},
        # Just escaped dollar
        {'val': "\\$hello there",
         'ans': r"\\\$hello there",
         'valid': True},
        # Dollar in comment
        {'val': "#$hello there",
         'ans': r"#\$hello there",
         'valid': False},
        # Comment after dollar
        {'val': "$#hello there",
         'ans': r"#hello there",
         'valid': True},
        # Dollar and comment
        {'val': "$hello #there",
         'ans': r"hello #there",
         'valid': True},
        # Valid dollar and redundtant dollar in comment
        {'val': "$hello #$there",
         'ans': r"hello #\$there",
         'valid': True},
        # Valid dollar and escaped dollar in escaped d quotes
        {'val': "$hello \"\\$there\"",
         'ans': f"hello {_q}" + r"\\\$" + f"there{_q}",
         'valid': True},
        # Valid dollar and escaped dollar in escaped s quotes
        {'val': "$hello \'\\$there\'",
         'ans': f"hello {_q}" + r"\\\$" + f"there{_q}",
         'valid': True},
    ]
    # Run dollar syntax on each case
    for case in cases:
        # Make str param from val
        param = Param(case['val'], "str")
        # Run dollar syntax method
        valid, ans = param.dollarSyntax()
        # Is the output correct?
        assert re.fullmatch(case['ans'], ans), (
            f"Dollar syntax for {repr(param)} should return `{case['ans']}`, but instead returns `{ans}`"
        )
        assert valid == case['valid'], (
            f"Dollar syntax function should consider validity of {repr(param)} to be {case['valid']}, but instead "
            f"received {valid}"
        )
