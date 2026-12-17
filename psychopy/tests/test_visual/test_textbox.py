from pathlib import Path
import unicodedata

import numpy as np

from psychopy import layout
from psychopy.alerts import addAlertHandler
from psychopy.alerts._errorHandler import _BaseErrorHandler
from psychopy.tests.test_visual.test_basevisual import _TestColorMixin, _TestUnitsMixin, _TestSerializationMixin
from psychopy.tests.test_experiment.test_component_compile_python import _TestBoilerplateMixin
from psychopy.visual import Window
from psychopy.visual import TextBox2
from psychopy.tools.fontmanager import FontManager
import pytest
from psychopy.tests import utils

# cd psychopy/psychopy
# py.test -k textbox --cov-report term-missing --cov visual/textbox


@pytest.mark.textbox
class Test_textbox(_TestColorMixin, _TestUnitsMixin, _TestBoilerplateMixin, _TestSerializationMixin):
    def setup_method(self):
        self.win = Window((128, 128), pos=(50, 50), monitor="testMonitor", allowGUI=False, autoLog=False)
        self.error = _BaseErrorHandler()
        addAlertHandler(self.error)
        self.textbox = TextBox2(self.win,
                                "A PsychoPy zealot knows a smidge of wx, but JavaScript is the question.",
                                placeholder="Placeholder text",
                                font="Noto Sans", alignment="top left", lineSpacing=1, padding=0.05,
                                pos=(0, 0), size=(1, 1), units='height',
                                letterHeight=0.1, colorSpace="rgb")
        self.obj = self.textbox  # point to textbox for mixin tests
        # Pixel which is the border color
        self.borderPoint = (0, 0)
        self.borderUsed = True
        # Pixel which is the fill color
        self.fillPoint = (2, 2)
        self.fillUsed = True
        # Textbox foreground is too unreliable due to fonts for pixel analysis
        self.foreUsed = False

    def teardown_method(self):
        self.win.close()
    
    def test_glyph_rendering(self):
        # Prepare textbox
        self.textbox.colorSpace = 'rgb'
        self.textbox.color = 'white'
        self.textbox.fillColor = (0, 0, 0)
        self.textbox.borderColor = None
        self.textbox.opacity = 1

        # Add all Noto Sans fonts to cover widest possible base of handles characters
        for font in ["Noto Sans", "Noto Sans HK", "Noto Sans JP", "Noto Sans KR", "Noto Sans SC", "Noto Sans TC", "Niramit", "Indie Flower"]:
            self.textbox.fontMGR.addGoogleFont(font)
        # Some exemplar text to test basic TextBox rendering
        exemplars = [
            # An English pangram
            {"text": "A PsychoPy zealot knows a smidge of wx, but JavaScript is the question.",
             "font": "Noto Sans", "size": 16,
             "screenshot": "exemplar_1.png"},
            # The same pangram in IPA
            {"text": "ə saɪkəʊpaɪ zɛlət nəʊz ə smidge ɒv wx, bʌt ˈʤɑːvəskrɪpt ɪz ðə ˈkwɛsʧən",
                "font": "Noto Sans", "size": 16,
                "screenshot": "exemplar_2.png"},
            # The same pangram in Hangul
            {"text": "아 프시초피 제알롣 크노W스 아 s믿게 오f wx, 붇 자v앗c립t 잇 테 q왯디온",
             "font": "Noto Sans KR", "size": 16,
             "screenshot": "exemplar_3.png"},
            # A noticeably non-standard font
            {"text": "A PsychoPy zealot knows a smidge of wx, but JavaScript is the question.",
             "font": "Indie Flower", "size": 16,
             "screenshot": "exemplar_4.png",
            }
        ]
        # Some text which is likely to cause problems if something isn't working
        tykes = [
            # Text which doesn't render properly on Mac (Issue #3203)
            {"text": "कोशिकायें",
             "font": "Noto Sans", "size": 16,
             "screenshot": "tyke_1.png"},
            # Thai text which old Text component couldn't handle due to Pyglet
            {"text": "ขาว แดง เขียว เหลือง ชมพู ม่วง เทา",
             "font": "Niramit", "size": 16,
             "screenshot": "tyke_2.png"
             },
            # Text which had the top cut off
            {"text": "โฬิปื้ด็ลู",
             "font": "Niramit", "size": 36,
             "screenshot": "cutoff_top.png"},
        ]
        # Test each case and compare against screenshot
        for case in exemplars + tykes:
            self.textbox.reset()
            self.textbox.fontMGR.addGoogleFont(case['font'])
            self.textbox.letterHeight = layout.Size(case['size'], "pix", self.win)
            self.textbox.font = case['font']
            self.textbox.text = case['text']
            self.win.flip()
            self.textbox.draw()
            if case['screenshot']:
                # Uncomment to save current configuration as desired
                filename = "textbox_{}_{}".format(self.textbox._lineBreaking, case['screenshot'])
                #self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
                utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, self.win, crit=20)

    def test_ori(self):
        # setup textbox
        self.textbox.color = "black"
        self.textbox.fillColor = "white"
        self.textbox.units = "pix"
        self.textbox.size = (100, 50)
        self.textbox.pos = (0, 0)
        self.textbox.letterHeight = 5
        # define params to use
        orientations = [
            0, 120, 180, 240,
        ]
        anchors = [
            "top left", "center", "bottom right",
        ]
        # try each combination
        for ori in orientations:
            for anchor in anchors:
                # flip
                self.win.flip()
                # set params
                self.textbox.ori = ori
                self.textbox.anchor = anchor
                self.textbox._layout()
                # draw
                self.textbox.draw()
                # construct exemplar filename
                exemplar = f"test_ori_{ori}_{anchor}.png"
                # check/make exemplar
                # self.win.getMovieFrame(buffer='back').save(
                #     Path(utils.TESTS_DATA_PATH) / "Test_textbox" / exemplar
                # )
                utils.compareScreenshot(
                    Path(utils.TESTS_DATA_PATH) / "Test_textbox" / exemplar, self.win, crit=20
                )

    def test_colors(self):
        # Do base tests
        _TestColorMixin.test_colors(self)
        # Do own custom tests
        self.textbox.text = "A PsychoPy zealot knows a smidge of wx, but JavaScript is the question."
        # Some exemplar text to test basic colors
        exemplars = [
            # White on black in rgb
            {"color": (1, 1, 1), "fillColor": (-1,-1,-1), "borderColor": (-1,-1,-1), "space": "rgb",
             "screenshot": "colors_WOB.png"},
            # White on black in named
            {"color": "white", "fillColor": "black", "borderColor": "black", "space": "rgb",
             "screenshot": "colors_WOB.png"},
            # White on black in hex
            {"color": "#ffffff", "fillColor": "#000000", "borderColor": "#000000", "space": "hex",
             "screenshot": "colors_WOB.png"},
            {"color": "red", "fillColor": "yellow", "borderColor": "blue", "space": "rgb",
             "screenshot": "colors_exemplar1.png"},
            {"color": "yellow", "fillColor": "blue", "borderColor": "red", "space": "rgb",
             "screenshot": "colors_exemplar2.png"},
            {"color": "blue", "fillColor": "red", "borderColor": "yellow", "space": "rgb",
             "screenshot": "colors_exemplar3.png"},
        ]
        # Some colors which are likely to cause problems if something isn't working
        tykes = [
            # Text only
            {"color": "white", "fillColor": None, "borderColor": None, "space": "rgb",
             "screenshot": "colors_tyke1.png"},
            # Fill only
            {"color": None, "fillColor": "white", "borderColor": None, "space": "rgb",
             "screenshot": "colors_tyke2.png"},
            # Border only
            {"color": None, "fillColor": None, "borderColor": "white", "space": "rgb",
            "screenshot": "colors_tyke3.png"},
        ]
        # Test each case and compare against screenshot
        for case in exemplars + tykes:
            # Raise error if case spec does not contain all necessary keys
            if not all(key in case for key in ["color", "fillColor", "borderColor", "space", "screenshot"]):
                raise KeyError(f"Case spec for test_colors in class {self.__class__.__name__} ({__file__}) invalid, test cannot be run.")
            # Apply params from case spec
            self.textbox.colorSpace = case['space']
            self.textbox.color = case['color']
            self.textbox.fillColor = case['fillColor']
            self.textbox.borderColor = case['borderColor']
            for lineBreaking in ('default', 'uax14'):
                self.win.flip()
                self.textbox.draw()
            if case['screenshot']:
                # Uncomment to save current configuration as desired
                filename = "textbox_{}_{}".format(self.textbox._lineBreaking, case['screenshot'])
                # self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
                utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, self.win, crit=20)
    
    def test_formatting(self):
        cases = [
            # bold italic
            {
                'text': "This contains ***bold italic*** text",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "bolditalic"
            },
            # bold
            {
                'text': "This contains **bold** text",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "bold"
            },
            # italic
            {
                'text': "This contains *italic* text",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "italic"
            },
            # escaped
            {
                'text': "This contains \\*escaped\\* text",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "escaped"
            },
            # color
            {
                'text': "This contains [color=red]colorful[/color] text",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "color"
            },
            # one with everything
            {
                'text': "This text contains ***bold italic***, **bold**, *italic*, \\*escaped\\*, and [color=red]colorful[/color] text.",
                'syntax': "md",
                'languageStyle': "LTR",
                'screenshot': "all"
            },
            # one with everything (raw md)
            {
                'text': "This text contains no formatting, but looks like it contains ***bold italic***, **bold**, *italic*, \\*escaped\\*, and [color=red]colorful[/color] text.",
                'syntax': "raw",
                'languageStyle': "LTR",
                'screenshot': "md"
            },
            # one with everything (md RTL)
            {
                'text': "השועל [color=brown]החום[/color] המהיר קופץ **מעל** הכלב ה*עצלן*.",
                'syntax': "md",
                'languageStyle': "RTL",
                'screenshot': "all"
            },
            # one with everything (html)
            {
                'text': "This text contains <b><i>bold italic</i></b>, <i><b>italic bold</b></i>, <b>bold</b>, <i>italic</i>, <div>div wrapped</div> and <span style=\"color: red\">colorful</span> text.",
                'syntax': "html",
                'languageStyle': "LTR",
                'screenshot': "all"
            },
            # one with everything (raw html)
            {
                'text': "This text contains no formatting, but looks like it contains <b><i>bold italic</i></b>, <i><b>italic bold</b></i>, <b>bold</b>, <i>italic</i>, <div>div wrapped</div> and <span style=\"color: red\">colorful</span> text.",
                'syntax': "raw",
                'languageStyle': "LTR",
                'screenshot': "html"
            },
            # one with everything (html RTL)
            {
                'text': "השועל <span style=\"color: brown\">החום</span> המהיר קופץ <b>מעל</b> הכלב ה<i>עצלן</i>.",
                'syntax': "html",
                'languageStyle': "RTL",
                'screenshot': "all"
            },
        ]
        # add necessary fonts
        self.textbox.fontMGR.addGoogleFont("Noto Sans Hebrew")
        self.textbox.fontMGR.addGoogleFont("Noto Sans")
        for case in cases:
            # set font
            if case['languageStyle'] == "RTL":
                self.textbox.font = "Noto Sans Hebrew"
            else:
                self.textbox.font = "Noto Sans"
            # set attributes from test cases
            self.textbox.languageStyle = case['languageStyle']
            self.textbox.formattingSyntax = case['syntax']
            self.textbox.text = case['text']
            # draw
            self.win.flip()
            self.textbox.draw()
            # compare screenshot
            filename = f"{type(self).__name__}_textbox_formatting_%(screenshot)s_%(syntax)s_%(languageStyle)s.png" % case
            # self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
            utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, self.win, crit=20)

    def test_char_colors(self):
        cases = [
            # Named color
            {'text': "[color=white]Hello[/color] there",
             'space': "rgb",
             'base': "black",
             'screenshot': "white_hello_black_there"},
            # Hex color
            {'text': "[color=#ffffff]Hello[/color] there",
             'space': "rgb",
             'base': "black",
             'screenshot': "white_hello_black_there"},
            # RGB color
            {'text': "[color=(1, 1, 1) space=rgb]Hello[/color] there",
             'space': "rgb",
             'base': "black",
             'screenshot': "white_hello_black_there"},
            # RGB255 color
            {'text': "[color=(255, 255, 255) space=rgb255]Hello[/color] there",
             'space': "rgb255",
             'base': "black",
             'screenshot': "white_hello_black_there"},
            # Rainbow
            {'text': (
                "[color=red]R[/color][color=orange]o[/color][color=yellow]y[/color] [color=green]G.[/color] "
                "[color=blue]B[/color][color=indigo]i[/color][color=violet]v[/color] is a colorful man and he proudly stands at "
                "the rainbow's end"
            ),
                'space': "rgb",
                'base': "white",
                'screenshot': "roygbiv"},
        ]

        for case in cases:
            # Set attributes from test cases
            self.textbox.colorSpace = case['space']
            self.textbox.color = case['base']
            self.textbox.text = case['text']
            # Draw
            self.win.flip()
            self.textbox.draw()
            # Compare screenshot
            filename = "textbox_charcolors_{}_{}.png".format(self.textbox._lineBreaking, case['screenshot'])
            #self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
            utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / filename, self.win, crit=20)

    def test_caret_position(self):

        # Identify key indices to test
        indices = (
            4,  # first line
            30,  # wrapping line
            64  # newline line
        )
        # One array for anchor and alignment as they use the same allowed vals
        anchalign = (
            'center',
            'top-center',
            'bottom-center',
            'center-left',
            'center-right',
            'top-left',
            'top-right',
            'bottom-left',
            'bottom-right',
        )
        # Try with all anchors
        for anchor in anchalign:
            # Try with all alignments
            for align in anchalign:
                # Try flipped horiz and unflipped
                for flipHoriz in (True, False):
                    # Try flipped vert and unflipped
                    for flipVert in (True, False):
                        # Create a textbox with multiple lines of differing length from both wrapping and a newline char
                        textbox = TextBox2(
                            self.win,
                            text="A PsychoPy zealot knows a smidge of wx, but JavaScript is the \nquestion.",
                            size=(128, 64), pos=(0, 0), units='pix',
                            anchor=anchor, alignment=align, flipHoriz=flipHoriz, flipVert=flipVert
                        )
                        # Check that caret position at key indices matches character positions
                        for i in indices:
                            # Set caret index
                            textbox.caret.index = i
                            # Draw textbox to refresh verts
                            textbox.draw()
                            textbox.caret.draw()
                            # The caret should be between the bottom right of the character before
                            # it and the bottom left of the one after it (within 1 px). These don't
                            # quite meet, since characters are drawn as wide as their glyph's
                            # bitmap, which varies with the resolution it's rendered at, rather
                            # than as far as the next character along. It should also be level
                            # with the character before it (characters' bottoms differ, e.g. for
                            # descenders, so aren't level with the caret's).
                            caretVerts = textbox.caret.vertices
                            charVerts = textbox._vertices.pix[range((i-1) * 4, (i-1) * 4 + 4)]
                            nextVerts = textbox._vertices.pix[range(i * 4, i * 4 + 4)]
                            caretX = caretVerts[0, 0]
                            prevX = charVerts[2, 0]
                            nextX = nextVerts[1, 0]
                            caretLow, caretHigh = min(caretVerts[:, 1]), max(caretVerts[:, 1])
                            charLow, charHigh = min(charVerts[:, 1]), max(charVerts[:, 1])
                            msg = (
                                f"Textbox caret at index {i} wasn't between the characters either "
                                f"side of it when:\n"
                                f"anchor={anchor}, alignment={align}, flipHoriz={flipHoriz}, flipVert={flipVert}.\n"
                                f"Caret vertices were:\n"
                                f"{caretVerts}\n"
                                f"Char verts were \n"
                                f"{charVerts}\n"
                                f"Next char verts were \n"
                                f"{nextVerts}\n"
                            )
                            # the characters either side are next to each other...
                            assert abs(nextX - prevX) <= 4, msg
                            # ...with the caret between them...
                            assert min(prevX, nextX) - 1 <= caretX <= max(prevX, nextX) + 1, msg
                            # ...and on their line
                            assert caretLow < charHigh and charLow < caretHigh, msg

    def test_typing(self):
        """Check that continuous typing doesn't break anything"""
        # Make sure the textbox has the right colours
        self.textbox.color = "white"
        self.textbox.fillColor = None
        self.textbox.borderColor = None
        # Make textbox editable
        wasEditable = self.textbox.editable
        self.textbox.editable = True
        # Define some cases
        exemplars = [
            {"text": "",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_blank.png"},  # No text
            {"text": "test←←←←",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_blank.png"},  # Make some text then delete it
            {"text": "A PsychoPy zealot knows a smidge of wx, but JavaScript is the question.",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_pangram.png"},  # Pangram
            {"text": "ther◀◀◀◀Hello ▶▶▶▶e",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_navLR.png"},  # Try moving left/rght
            {"text": "Hello←o there←e◀◀◀→e",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_navDel.png"},  # Try backspace/delete
            {"text": "Hello\nthere",
             "font": "Noto Sans",
             "screenshot": "textbox_typing_newline.png"},  # Try with a new line
        ]
        tykes = [
            # {
            #     "text": "엹 씨쓹촜 둪 캡탃뉸퀑띱 땀 젲깷굨텕하성쪟 뗸엦붊즈눂죿헶맕흁 윸끱뫏폒튯븇  땪샒죳웘핱 쑁뻸귣퀤늾녻늈냽쉜늌륝씑혅앴 잏 콡뒘  ᇵ쮣둿녩욀범 ᇖ됶쟤햔쬷쓃늅뤛섳퉃  킡 쎺뫙썛륆  뇲 짭 핫챦 켘횧뤠휦뺵촯끙  푓킘 휳잛딀꼄죘 텏룧쟨솎쿍 캋앦 ᆲ뙝뎛 낀 멟칾랟녇뙥쐊 쬻틇듥 듫엮씡붞 겡 뽕 썦썓  땤껪픐뫾툆폅륿캯 멄퇓뱫쫵 쪊쁐   픍풼뺖샷  묚볥 쟃 국땗푋믋쬩륶쩔꽆겋럛귛뤄랳 랧뉄쓠떸 놲 낟싸쑆썹 옰겏 듇쏮 쭟 럕룚뮤급윲흹뤙셄뒴뷃쁯큹뵫 톤싟뽰뾆ᆛ탠촻퀘퇅휙뚘팛모찈툣귟뺕쬸뻜 뉭뱳튯뉸 봯즉젊 령즼넃훵쏂쿼좷힆펯좲췟럥쿮 묘퀱녌됮퀟뀲텚뾠퐂놆틷궞몶챁뤩깜쉺톚 쿄빈궁  끵쿤쵨슳벥풂걊뮽 찪 볼 윚곭쑒촢ᄯ뛺 롄틴얕쫻쪠랼묥륾걅쁄퍱쨍액쩕 꽇텳쌔꺓끮봛굔쿻칡훳쒹촲볂댘얄떸밢극뿩뉳 툲굹 갰삭 첁긇꿊댠퉄캫옵즈새륳뷂봇쁆겈럵ᆬ 쓝쯙뙶벗덆뛫걾캆놫왛젂밃힑뜾뱝듉뾱껆펢끽룓 뛓 퍯볍 뵁ᇉᆚ슙 봉ᅧ민픋귲컬쵾찁뵜쇃츻ᇶ띉  쬢홀촑뇢폯  뼻릯쵊 뎴딆 퉁섀벌즿앀 몴  틮 뤗뵱  뉋쐤얇양뜴꽫 껣룮ᇂ쭉울횰  쌀툛ᄵ쉰떩쑉틱꾽횧 퐍 뙿쀎붎쳧풃멩짓뭼  봜꼦 팘둅났 ᅛ꽷쬣 믾뺠뼯쨵둎퀲캢츤절쳴 땏 깦픦힗섙  웫윆읨콭믰뀭턟쨁 쫺즽륉팂쎴 돔쪏ᆽ뿚쮩넶쥲꼱튪떍꼽 칤   튉쉷턏 첫냮됏뢤 퇘촷펆뒲팀 좊강껽옳팠숷촑뗻 랓톀 녥쌐껙 짱뚦  쇯럶브  핛 퀪뷌살턴쫕쯌헥횚픥쾅슅옉떓듻쁡꾛싟쇑뺦긜땨혽 꽬 곞쉮 쟮딦햰 뱣롱뢓튜귪땟붖  먻룃쬿쎇랍꺽핊줌켝뙩쪜럵먨녆뚨퀈깋눷떵꿛한  풪컳멸뉉썛땸캭닊걵탞 샋훪떗묭젽븀릑ᇇ웿랯튇 슌별뉅켮얤롲펫뉋흖굈렷뚞 즥쌬꾪셼쟌뽪텛쁗쨳 꺌퍎졮츑 웳 돛빳땭펃륄 쀣 씍측 뗗꿢줋쿲삙퇖쵤놻컝붐닆싷쒓킏냆뢣과캢큘랝뫖림롦쓬싡볍킍쾃숢힂덁껖녷흂냇꽙빸꼿졗밭똒ᆿ핮럹펏 풰럗쬻뾦겡톟쫱퐄슩겧솵꾔굛퉚읚왒븚얞놨껭뭨딃욵릡흇쟗콡롡뢈펞픤촀엞  퇙땨밹귥직턣탂탂큨뽇ᄞ숀턢쁻츕 샼졒쁷웚퀭엡겙 끴컍 뱟쯮뉖펼읲뛓꿢쿤쟢얫 쟳랷ᅵ눙뫂  늚 냋츤킓팝꿂윮쥮힓윾럯턏몄픮뙜컉꼕폄 좁쇋쳠딃좡슦췃킙옅얷쇇짗탻뮏곞킣능쁕췉챖집됂 클똁 뒦잳층먯ᄁ쪂 쥄겸 굇넢뛞 맶췠챳츖귦뤔솀엸빲뾎뫜냃겱낾뭾뮑  뙹갾뗪뱐두ᄇ겈꿂솫 쎎뿽  얓믡썕췠핁혎 ᆆ헮륎촀몭덙쨄딀쵂 볋쭨볃 볌휣ᇣ ᆫ킩쪕햭퇽멂볾쵁 똺넡뗨잺 뵁귓퐽멪뽪 횉 쥋궾셺벊녁밊 ",
            #     "font": "Noto Sans KR",
            #     "screenshot": "textbox_typing_longKoeran.png"
            # },  # https://discourse.psychopy.org/t/textbox2-crashes-when-korean-input-exceed-certain-length/22717/6
            {
                "text": "i need a word which will go off the page, antidisestablishmentarianism is a very long word",
                "font": "Noto Sans",
                "screenshot": "textbox_typing_longWord.png"
            },  # Check that lines wrap correctly when there's a very long word, rather than as described in https://github.com/psychopy/psychopy/issues/3892
        ]
        for case in exemplars + tykes:
            self.textbox.font = case['font']
            self.textbox.text = ""
            for letter in case['text']:
                # Handle cursor key placeholders
                if letter == '◀':
                    self.textbox._onCursorKeys('MOTION_LEFT')
                elif letter == '▶':
                    self.textbox._onCursorKeys('MOTION_RIGHT')
                elif letter == '←':
                    self.textbox._onCursorKeys('MOTION_BACKSPACE')
                elif letter == '→':
                    self.textbox._onCursorKeys('MOTION_DELETE')
                else:
                    # Input text
                    self.textbox._onText(letter)
                self.textbox.draw()
                self.win.flip()
            if case['screenshot']:
                self.win.flip()
                self.textbox.draw()
                # Force caret to draw for consistency
                self.textbox.caret.draw(override=True)
                #self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / case['screenshot'])
                utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / case['screenshot'], self.win, crit=20)

        # Set editable back to start value
        self.textbox.editable = wasEditable

    def test_text_moves_caret(self):
        # setting the text puts the caret at the end of it (as where it was is
        # in text which has gone), so typing goes on from there
        textbox = self.textbox
        textbox.editable = True
        textbox.caret.index = 5
        textbox.text = ""
        assert textbox.caret.index == 0
        for char in "ab":
            textbox._onText(char)
        assert textbox.rawText == "ab"
        assert textbox.caret.index == 2
        textbox.text = "hello"
        assert textbox.caret.index == 5
        # (setting the same text again changes nothing, as Builder does each
        # frame when the text is set every frame)
        textbox.caret.index = 2
        textbox.text = "hello"
        assert textbox.caret.index == 2
        # styling the text again leaves the caret where it is
        textbox.languageStyle = 'RTL'
        assert textbox.caret.index == 2
        textbox.languageStyle = 'LTR'
        # editing puts it where the edit leaves it
        textbox._onCursorKeys('MOTION_BACKSPACE')
        assert (textbox.rawText, textbox.caret.index) == ("hllo", 1)
        textbox._onCursorKeys('MOTION_DELETE')
        assert (textbox.rawText, textbox.caret.index) == ("hlo", 1)
        # as do clearing and resetting the text
        textbox.clear()
        assert textbox.caret.index == 0
        textbox.reset()
        assert textbox.caret.index == len(textbox.text)

    def test_delete_at_ends(self):
        # delete takes away the character after the caret, even the first,
        # and nothing at the end
        textbox = self.textbox
        textbox.editable = True
        textbox.text = "hello"
        textbox.caret.index = 0
        textbox._onCursorKeys('MOTION_DELETE')
        assert (textbox.rawText, textbox.caret.index) == ("ello", 0)
        textbox.caret.index = 4
        textbox._onCursorKeys('MOTION_DELETE')
        assert (textbox.rawText, textbox.caret.index) == ("ello", 4)

    def test_formatting_syntax_restyles(self):
        # changing how styling is written styles the text already there again
        # (and lays it out again), the caret staying where it is in the text
        # as it's written
        textbox = self.textbox
        textbox.formattingSyntax = 'md'
        textbox.text = "**ab** cd"
        assert textbox.text == "ab cd"
        assert textbox.caret.index == 5
        textbox.draw()
        assert len(textbox._vertices.pix) == 4 * 5
        textbox.formattingSyntax = 'raw'
        assert textbox.text == "**ab** cd"
        assert textbox.caret.index == 9
        textbox.draw()
        assert len(textbox._vertices.pix) == 4 * 9
        # (in markup which is then read as markup, the caret goes where the
        # markup is)
        textbox.caret.index = 1
        textbox.formattingSyntax = 'md'
        assert textbox.text == "ab cd"
        assert textbox.caret.index == 0
        textbox.caret.index = 2
        textbox.formattingSyntax = 'html'
        assert textbox.caret.index == 4  # (after "**ab", now it's seen)

    def test_color_space_restyles(self):
        # colors in the markup without a space are in the textbox's color
        # space, so changing it styles the text already there again
        textbox = self.textbox
        oldSpace = textbox.colorSpace
        try:
            textbox.formattingSyntax = 'md'
            textbox.colorSpace = 'rgb255'
            textbox.text = "[color=[255,0,0]]ab[/color]"
            assert textbox.text == "ab"
            assert np.allclose(textbox._styles['color'][0], (1, 0, 0, 1))
            textbox.colorSpace = 'rgb1'
            textbox.text = "[color=[0,0,1]]ab[/color]"
            assert np.allclose(textbox._styles['color'][0], (0, 0, 1, 1))
            textbox.caret.index = 1
            textbox.colorSpace = 'rgb255'
            assert np.allclose(
                textbox._styles['color'][0], (0, 0, 1 / 255, 1), atol=0.001)
            assert textbox.caret.index == 1
        finally:
            textbox.colorSpace = oldSpace

    def test_basic(self):
        pass

    def test_editable(self):
        # Make textbox editable
        self.textbox.editable = True
        # Make a second textbox, which is editable from init
        textbox2 = TextBox2(self.win, "", "Noto Sans",
                                pos=(0.5, 0.5), size=(1, 1), units='height',
                                letterHeight=0.1, colorSpace="rgb", editable=True)
        # Check that both are editable children of the window
        editables = []
        for ref in self.win._editableChildren:
            editables.append(ref())  # Actualise weakrefs
        assert self.textbox in editables
        assert textbox2 in editables
        # Set current editable to textbox 1
        self.win.currentEditable = self.textbox
        # Make sure next editable is textbox 2
        self.win.nextEditable()
        assert self.win.currentEditable == textbox2
        # Make each textbox no longer editable
        self.textbox.editable = False
        textbox2.editable = False
        # Make sure they are no longer editable children of the window
        editables = []
        for ref in self.win._editableChildren:
            editables.append(ref())  # Actualise weakrefs
        assert self.textbox not in editables
        assert textbox2 not in editables
        # Cleanup
        del textbox2

    def test_tight_bounding_box(self):
        """
        Check that the tight bounding box wraps the glyphs as drawn (in units
        other than pix, and turned with the text), and is up to date straight
        after a change, without drawing first
        """
        def assertWraps(textbox, label):
            corners = np.array(textbox.boundingBox._borderPix, float)
            glyphs = np.array(textbox._vertices.pix, float)
            centre = corners.mean(axis=0)
            for a, b in zip(corners, np.roll(corners, -1, axis=0)):
                # distance of each glyph vertex inside this side of the box
                normal = np.array([a[1] - b[1], b[0] - a[0]])
                normal /= np.linalg.norm(normal)
                if np.dot(centre - a, normal) < 0:
                    normal = -normal
                inside = (glyphs - a) @ normal
                assert inside.min() > -0.01, f"{label}: glyphs outside the box"
                assert inside.min() < 0.01, f"{label}: box is loose"

        for ori in (0, 30):
            textbox = TextBox2(self.win, "Some words which wrap", "Noto Sans",
                               units='pix', pos=(20, 10), size=(100, 60),
                               letterHeight=12, ori=ori)
            textbox.draw()
            assertWraps(textbox, f"ori {ori}")
            # move and change text without drawing
            textbox.pos = (-15, -20)
            textbox.text = "Other words, which also wrap"
            assertWraps(textbox, f"ori {ori}, changed")
            # contains uses the up to date box
            centre = textbox.boundingBox._borderPix.mean(axis=0)
            assert textbox.contains(*centre, units='pix', tight=True)

    def test_rotated_content_box(self):
        """
        Check that the content box of a rotated textbox with an anchor other
        than center sits in the middle of its (rotated) box, whether the
        orientation is given at creation or set after
        """
        args = dict(units='pix', pos=(20, 10), size=(100, 60), padding=5,
                    letterHeight=12, anchor='bottom-left')
        made = TextBox2(self.win, "Some words", "Noto Sans", ori=30, **args)
        later = TextBox2(self.win, "Some words", "Noto Sans", **args)
        later.ori = 30
        for label, textbox in (("made with ori", made), ("ori set after", later)):
            boxCentre = np.array(textbox.box._borderPix).mean(axis=0)
            assert np.allclose(textbox.contentBox._pos.pix, boxCentre), (
                f"{label}: content box at {textbox.contentBox._pos.pix}, "
                f"box centre at {boxCentre}")

    def test_scroll_placement(self):
        """
        Check that a scrolling textbox clips its text to its content box, turned
        with the box and following it when moved, and scrolls the text along
        its own vertical axis
        """
        # an aperture needs a window with a stencil buffer
        win = Window((200, 200), monitor="testMonitor", allowGUI=False,
                     autoLog=False, allowStencil=True)
        try:
            textbox = TextBox2(win, "Lots of words to scroll. " * 10, "Noto Sans",
                               units='pix', pos=(20, 10), size=(100, 60),
                               padding=5, letterHeight=12, anchor='top-left',
                               ori=30, overflow='scroll')
            for move in (None, (-30, -15)):
                if move is not None:
                    textbox.pos = move
                textbox.draw()
                boxCentre = np.array(textbox.box._borderPix).mean(axis=0)
                rot = textbox._rotationMatrix
                # aperture corners are the content box's, turned about the box centre
                corners = np.array([[-45, -25], [45, -25], [45, 25], [-45, 25]])
                expected = boxCentre + corners.dot(rot)
                got = np.array(textbox.container._shape._borderPix)
                for corner in expected:
                    assert np.linalg.norm(got - corner, axis=1).min() < 0.01, (
                        f"aperture corners {got} should be {expected}")
                # scrolled along the text's own vertical axis, from the box centre
                moved = (textbox.contentBox._pos.pix - boxCentre).dot(rot.T)
                assert abs(moved[0]) < 0.01, f"scrolled sideways by {moved[0]}"
                assert moved[1] < 0, "text should be scrolled to its top"
        finally:
            win.close()

    def test_scrollbar_turned(self):
        """
        Check that a turned scrolling textbox's scrollbar turns with it: its
        marker sits at the box's top end (also after the box is moved), and
        dragging along the turned bar scrolls
        """
        class FakeMouse:
            units = 'pix'
            pressed = False
            xy = (0, 0)

            def getPressed(self):
                return [int(self.pressed), 0, 0]

            def getPos(self):
                return np.array(self.xy, float)

        win = Window((200, 200), monitor="testMonitor", allowGUI=False,
                     autoLog=False, allowStencil=True, units='pix')
        try:
            textbox = TextBox2(win, "Lots of words to scroll. " * 10, "Noto Sans",
                               units='pix', pos=(-20, 10), size=(100, 60),
                               letterHeight=12, ori=30, overflow='scroll')
            bar = textbox.scrollbar

            def along(rating):
                # point on the bar for a rating, from the box's centre
                centre = np.array(textbox.box._borderPix).mean(axis=0)
                return centre + np.dot((100 * 1.05 / 2, rating * 60 / 1.2 / 2),
                                       textbox._rotationMatrix)

            for move in (None, (-30, -15)):
                if move is not None:
                    textbox.pos = move
                textbox.draw()
                got = np.ravel(bar.marker._pos.pix)
                assert np.allclose(got, along(1), atol=0.01), (
                    f"scrollbar marker at {got}, should be at {along(1)}")
            # drag the marker along the turned bar
            mouse = FakeMouse()
            bar.mouse = mouse
            mouse.xy, mouse.pressed = along(1), True
            textbox.draw()
            mouse.xy = along(-0.5)
            textbox.draw()
            mouse.pressed = False
            textbox.draw()
            assert abs(bar.markerPos + 0.5) < 0.01, (
                f"dragged scrollbar to {bar.markerPos}, should be at -0.5")
        finally:
            win.close()

    def test_letter_height_change(self):
        """
        Check that changing the letter height after creation (before or after
        drawing) sizes the text, and the placeholder, as if made at that height
        """
        args = dict(units='pix', size=(100, 60), padding=5, editable=True,
                    placeholder="Placeholder words which wrap")
        for kind, text in (("text", "Some words which wrap"), ("placeholder", "")):
            fresh = TextBox2(self.win, text, "Noto Sans", letterHeight=20, **args)
            fresh.draw()
            for drawFirst in (False, True):
                textbox = TextBox2(self.win, text, "Noto Sans", letterHeight=10, **args)
                if drawFirst:
                    textbox.draw()
                textbox.letterHeight = 20
                textbox.draw()
                if kind == "placeholder":
                    got, want = textbox._placeholder, fresh._placeholder
                else:
                    got, want = textbox, fresh
                label = f"{kind}, {'after' if drawFirst else 'before'} drawing"
                assert got.glFont.size == 20, f"{label}: font size {got.glFont.size}"
                assert np.allclose(got._tightSize.pix, want._tightSize.pix), (
                    f"{label}: text {got._tightSize.pix} should be {want._tightSize.pix}")

    def test_default_padding_follows(self):
        """
        Check that the default padding (half the letter height) follows later
        changes to the letter height, and that padding which was given doesn't
        """
        args = dict(units='pix', size=(100, 60))
        for padding, expected in ((None, 10), (3, 3)):
            for drawFirst in (False, True):
                textbox = TextBox2(self.win, "Some words", "Noto Sans",
                                   letterHeight=10, padding=padding, **args)
                if drawFirst:
                    textbox.draw()
                textbox.letterHeight = 20
                textbox.draw()
                label = f"padding={padding}, {'after' if drawFirst else 'before'} drawing"
                assert np.allclose(textbox._padding.pix, expected), (
                    f"{label}: padding {textbox._padding.pix} should be {expected}")
                assert np.allclose(textbox.contentBox._size.pix, (100 - 2 * expected, 60 - 2 * expected)), (
                    f"{label}: content box {textbox.contentBox._size.pix}")

    def test_font_style_change(self):
        """
        Check that changing `bold`, `italic` or `lineSpacing` after creation
        (before or after drawing) gives the font, and text size, of a textbox
        made with them
        """
        args = dict(units='pix', size=(200, 100), letterHeight=12)
        text = "Some words\nover lines"
        for change in (dict(bold=True), dict(italic=True), dict(lineSpacing=1.5),
                       dict(bold=True, italic=True)):
            fresh = TextBox2(self.win, text, "Noto Sans", **change, **args)
            fresh.draw()
            for drawFirst in (False, True):
                textbox = TextBox2(self.win, text, "Noto Sans", **args)
                if drawFirst:
                    textbox.draw()
                for name, value in change.items():
                    setattr(textbox, name, value)
                textbox.draw()
                label = f"{change}, {'after' if drawFirst else 'before'} drawing"
                assert textbox.glFont is fresh.glFont, (
                    f"{label}: font {textbox.glFont.name} should be {fresh.glFont.name}")
                assert np.allclose(textbox._tightSize.pix, fresh._tightSize.pix), (
                    f"{label}: text {textbox._tightSize.pix} should be {fresh._tightSize.pix}")

    def test_size_fits_text(self):
        """
        Check that a width or height of None fits the text (plus padding): a
        None height is as tall as the wrapped lines, a None width doesn't wrap,
        the size refits when the text changes, and an empty editable box fits
        its placeholder
        """
        args = dict(units='pix', letterHeight=10, padding=5)
        para = "Some words which wrap over a few lines"

        def textHeight(textbox, nLines):
            font = textbox.glFont
            return font.ascender - font.descender + (nLines - 1) * font.height

        def laidOut(text, width):
            # lines and widest line of text laid out in a box with room to spare
            ref = TextBox2(self.win, text, "Noto Sans", size=(width, 2000), units='pix',
                           letterHeight=10, padding=0)
            ref._ensureLayout()
            return len(ref._lineWidthsRel), max(ref._lineWidthsRel)

        # height fits wrapped lines
        textbox = TextBox2(self.win, para, "Noto Sans", size=(100, None), **args)
        nLines, _ = laidOut(para, 90)
        assert nLines > 1
        expected = (100, textHeight(textbox, nLines) + 10)
        assert np.allclose(textbox.size, expected, atol=0.6), (
            f"height fit: size {textbox.size} should be {expected}")
        # width fits without wrapping (other than at new lines)
        text = "A line\nA much longer line"
        textbox = TextBox2(self.win, text, "Noto Sans", size=(None, None), **args)
        nLines, width = laidOut(text, 2000)
        assert nLines == 2
        expected = (width + 10, textHeight(textbox, 2) + 10)
        assert np.allclose(textbox.size, expected, atol=0.6), (
            f"width and height fit: size {textbox.size} should be {expected}")
        # refits when the text changes
        textbox.text = "A line"
        _, width = laidOut("A line", 2000)
        expected = (width + 10, textHeight(textbox, 1) + 10)
        assert np.allclose(textbox.size, expected, atol=0.6), (
            f"after new text: size {textbox.size} should be {expected}")
        # an empty editable box fits its placeholder
        textbox = TextBox2(self.win, "", "Noto Sans", size=(None, None), editable=True,
                           placeholder="Type here", **args)
        try:
            _, width = laidOut("Type here", 2000)
            expected = (width + 10, textHeight(textbox, 1) + 10)
            assert np.allclose(textbox.size, expected, atol=0.6), (
                f"placeholder fit: size {textbox.size} should be {expected}")
        finally:
            textbox.editable = False

    def test_clear_focus(self):
        """
        Check that setting the window's current editable to None takes focus
        away from all editables, and that focus can be given again after
        """
        self.textbox.editable = True
        textbox2 = TextBox2(self.win, "", "Noto Sans",
                            pos=(0.5, 0.5), size=(1, 1), units='height',
                            letterHeight=0.1, colorSpace="rgb", editable=True)
        try:
            self.win.currentEditable = self.textbox
            assert self.textbox.hasFocus
            # clear focus
            self.win.currentEditable = None
            assert self.win.currentEditable is None
            assert not self.textbox.hasFocus
            assert not textbox2.hasFocus
            # both are still editables of the window, so either can be focused
            editables = [ref() for ref in self.win._editableChildren]
            assert self.textbox in editables
            assert textbox2 in editables
            self.win.currentEditable = textbox2
            assert textbox2.hasFocus
        finally:
            self.textbox.editable = False
            textbox2.editable = False

    def test_focus_on_flip(self):
        """
        Check that an editable which comes on screen alone is given focus when
        the window flips, but that focus moved or taken away after that stays
        so over later flips
        """
        self.textbox.editable = True
        textbox2 = TextBox2(self.win, "", "Noto Sans",
                            pos=(0.5, 0.5), size=(1, 1), units='height',
                            letterHeight=0.1, colorSpace="rgb", editable=True)
        try:
            self.win.currentEditable = textbox2
            self.textbox.autoDraw = True
            self.win.flip()
            assert self.textbox.hasFocus, "editable on screen alone should get focus"
            # tab moves focus among the editables on screen only
            self.textbox._onText('\t')
            self.win.flip()
            assert self.textbox.hasFocus, "tab moved focus to an editable not on screen"
            # focus taken away
            self.win.currentEditable = None
            self.win.flip()
            assert self.win.currentEditable is None, "focus came back after a flip"
            # focus given to an editable drawn without autoDraw
            self.win.currentEditable = textbox2
            textbox2.draw()
            self.win.flip()
            assert textbox2.hasFocus, "focus moved back after a flip"
        finally:
            self.textbox.autoDraw = False
            self.textbox.editable = False
            textbox2.editable = False
            self.win.flip()

    def test_focus_only_on_screen(self):
        """
        Check that only editables on screen (drawn before the flip, with or
        without autoDraw) take focus when clicked or tabbed to, and that tab
        goes through them in the order they're drawn
        """
        args = dict(units='pix', size=(40, 20), letterHeight=10, editable=True)
        unshown = TextBox2(self.win, "", "Noto Sans", **args)
        a = TextBox2(self.win, "", "Noto Sans", **args)
        b = TextBox2(self.win, "", "Noto Sans", **args)
        isPressedIn = self.win._mouse.isPressedIn
        try:
            # shown and hidden by autoDraw first, which reorders the editables
            for box in (a, b):
                box.autoDraw = True
                self.win.flip()
                box.autoDraw = False
            self.win.currentEditable = b
            # a click where the unshown editable is doesn't focus it
            self.win._mouse.isPressedIn = lambda obj, *args, **kw: obj is unshown
            a.draw()
            b.draw()
            self.win.flip()
            self.win._mouse.isPressedIn = isPressedIn
            assert b.hasFocus, "a click gave focus to an editable not drawn"
            # tab goes through the drawn editables, in the order they're drawn
            for want in (a, b, a):
                self.win.currentEditable._onText('\t')
                a.draw()
                b.draw()
                self.win.flip()
                assert want.hasFocus, "tab didn't go to the next editable drawn"
        finally:
            self.win._mouse.isPressedIn = isPressedIn
            for box in (unshown, a, b):
                box.editable = False
            self.win.flip()

    def test_placeholder_follows(self):
        """
        Check that the placeholder takes on the textbox's settings, whether
        given when it's made or changed after the placeholder is first drawn
        """
        def assertFollows(textbox, label):
            placeholder = textbox._placeholder
            assert placeholder.glFont is textbox.glFont, f"{label}: font"
            assert np.allclose(placeholder._foreColor.rgb, textbox._foreColor.rgb), (
                f"{label}: color")
            assert placeholder.contrast == textbox.contrast, f"{label}: contrast"
            assert placeholder.opacity == 0.5 * textbox.opacity, f"{label}: opacity"
            for name in ('flipHoriz', 'flipVert', 'letterSpacing', 'hyphenate'):
                assert getattr(placeholder, name) == getattr(textbox, name), (
                    f"{label}: {name}")

        settings = dict(color='red', contrast=0.5, opacity=0.8, flipHoriz=True,
                        letterSpacing=1.5, hyphenate=False)
        args = dict(units='pix', size=(100, 60), padding=5, letterHeight=12,
                    editable=True, placeholder="Placeholder words")
        made = TextBox2(self.win, "", "DejaVu Serif", **args, **settings)
        later = TextBox2(self.win, "", "Noto Sans", **args)
        try:
            made.draw()
            later.draw()
            later.font = "DejaVu Serif"
            for name, value in settings.items():
                setattr(later, name, value)
            later.draw()
            assertFollows(made, "given when made")
            assertFollows(later, "changed after")
        finally:
            made.editable = False
            later.editable = False

    def test_lose_focus(self):
        """
        Check that setting `hasFocus` False moves focus to the next editable
        on screen, or takes it away if there's no other, and that it stays
        away over later flips
        """
        args = dict(units='pix', size=(40, 20), letterHeight=10, editable=True)
        a = TextBox2(self.win, "", "Noto Sans", **args)
        b = TextBox2(self.win, "", "Noto Sans", **args)
        try:
            a.autoDraw = True
            b.autoDraw = True
            self.win.flip()
            self.win.currentEditable = a
            a.hasFocus = False
            assert b.hasFocus, "focus didn't move to the other editable on screen"
            # the only editable on screen
            a.autoDraw = False
            self.win.flip()
            b.hasFocus = False
            assert self.win.currentEditable is None, "focus came back to the textbox"
            self.win.flip()
            assert self.win.currentEditable is None, "focus came back after a flip"
        finally:
            for box in (a, b):
                box.autoDraw = False
                box.editable = False
            self.win.flip()

    def test_lose_focus_when_removed(self):
        """
        Check that a focused textbox made uneditable, or no longer autoDrawn,
        loses focus (to another editable, or to none if there's no other), so
        typing no longer reaches it
        """
        args = dict(units='pix', size=(40, 20), letterHeight=10, editable=True)
        for remove in ("editable", "autoDraw"):
            self.win.currentEditable = None
            a = TextBox2(self.win, "", "Noto Sans", **args)
            b = TextBox2(self.win, "", "Noto Sans", **args)
            try:
                b.editable = False
                a.autoDraw = True
                self.win.flip()
                self.win.currentEditable = a
                setattr(a, remove, False)
                assert self.win.currentEditable is None, (
                    f"{remove}=False: textbox kept focus")
                self.win.flip()
                assert self.win.currentEditable is None, (
                    f"{remove}=False: focus came back after a flip")
                # with another to move to
                a.editable = b.editable = True
                a.autoDraw = b.autoDraw = True
                self.win.flip()
                self.win.currentEditable = a
                setattr(a, remove, False)
                assert self.win.currentEditable is b, (
                    f"{remove}=False: focus should move to the other textbox")
            finally:
                for box in (a, b):
                    box.autoDraw = False
                    box.editable = False
                self.win.flip()

    def test_remove_quietly(self, monkeypatch):
        """
        Check that removing a textbox which isn't one of the window's editables
        (never editable, or removed already, e.g. by autoDraw=False) does
        nothing, without a warning
        """
        import psychopy.visual.window as windowModule
        warnings = []
        monkeypatch.setattr(windowModule.logging, "warning",
                            lambda msg, *args, **kwargs: warnings.append(msg))
        args = dict(units='pix', size=(40, 20), letterHeight=10)
        plain = TextBox2(self.win, "text", "Noto Sans", editable=False, **args)
        typed = TextBox2(self.win, "", "Noto Sans", editable=True, **args)
        try:
            for box in (plain, typed):
                box.autoDraw = True
                self.win.flip()
                box.autoDraw = False  # (removes an editable)
                box.editable = False
                assert self.win.removeEditable(box) is False
            assert not warnings, f"warned: {warnings}"
        finally:
            self.win.flip()

    def test_not_kept_alive(self):
        """
        Check that textboxes aren't kept alive by their own caret, which would
        leave them (and their textures etc.) waiting for the cyclic garbage
        collector rather than freed as soon as they're dropped
        (psychopy/psychopy#7459)
        """
        import gc
        import weakref

        gc.collect()
        gc.disable()  # so only reference counting can free them
        try:
            for editable in (False, True):
                textbox = TextBox2(self.win, "Hello", "Noto Sans",
                                   size=(0.5, 0.5), units='height',
                                   letterHeight=0.1, editable=editable)
                if editable:
                    # the caret is drawn only for the current editable
                    self.win.currentEditable = textbox
                textbox.draw()
                assert textbox.caret.textbox is textbox
                ref = weakref.ref(textbox)
                del textbox
                assert ref() is None, (
                    f"TextBox2 (editable={editable}) wasn't freed when dropped")
        finally:
            gc.enable()
        self.win.flip()

    def test_glyph_buffer_kept(self, monkeypatch):
        """
        Check that the glyphs are sent to the graphics card once for static
        text, rather than every draw, and again once they change
        """
        from psychopy.visual.textbox2 import textbox2

        fills = []
        glBufferData = textbox2.gl.glBufferData
        def countFills(*args):
            fills.append(args[1])  # (size, in bytes)
            return glBufferData(*args)
        monkeypatch.setattr(textbox2.gl, 'glBufferData', countFills)

        textbox = TextBox2(self.win, "Hello", "Noto Sans", units='height',
                           size=(0.5, 0.5), letterHeight=0.1)
        for _ in range(3):
            textbox.draw()
        # 5 glyphs, of 4 vertices, of 8 float32 values
        assert fills == [5 * 4 * 8 * 4]

        for attr, value in [('text', "Hello there"), ('pos', (0.1, 0.1)),
                            ('ori', 45), ('color', 'red')]:
            fills.clear()
            setattr(textbox, attr, value)
            textbox.draw()
            textbox.draw()
            assert len(fills) == 1, (
                f"Glyphs sent {len(fills)} times after changing {attr}")
        self.win.flip()

    def test_glyph_buffer_follows_changes(self):
        """
        Check that what's drawn from the kept glyphs looks the same as a new
        textbox made with the change, whatever changed since the last draw
        """
        def frame(textbox):
            self.win.clearBuffer()
            textbox.draw()
            return np.asarray(self.win.getMovieFrame(buffer='back'))

        params = dict(text="Hello", font="Noto Sans", units='height',
                      size=(0.8, 0.8), letterHeight=0.15, color='white')
        changes = [('text', "Bye now"), ('pos', (0.1, -0.1)), ('ori', 30),
                   ('color', 'red'), ('letterHeight', 0.1), ('text', "")]
        textbox = TextBox2(self.win, **params)
        frame(textbox)
        for attr, value in changes:
            setattr(textbox, attr, value)
            params[attr] = value
            expected = TextBox2(self.win, **params)
            assert np.array_equal(frame(textbox), frame(expected)), (
                f"Textbox drawn wrong after changing {attr}")
        self.win.flip()

    def test_glyph_buffer_freed(self, monkeypatch):
        """
        Check that a textbox's glyphs are deleted from the graphics card when
        it's dropped
        """
        import gc
        from psychopy.visual.textbox2 import textbox2

        deleted = []
        monkeypatch.setattr(textbox2, '_deleteGlyphBuffer', deleted.append)

        textbox = TextBox2(self.win, "Hello", "Noto Sans", units='height',
                           size=(0.5, 0.5), letterHeight=0.1)
        textbox.draw()
        buffer = textbox._glyphBuffer
        assert buffer is not None
        gc.collect()
        gc.disable()  # so only reference counting can free it
        try:
            del textbox
            # (others may be freed meanwhile, e.g. from failed tests)
            assert any(freed is buffer for freed in deleted)
        finally:
            gc.enable()
        self.win.flip()

    def test_alignment(self):
        # Define classic use cases
        exemplars = [
            "top left",
            "top center",
            "top right",
            "center left",
            "center center",
            "center right",
            "bottom left",
            "bottom center",
            "bottom right",
        ]
        # Some potentially problematic use cases which should be handled
        tykes = [
            "center",
            "centre",
            "centre centre",
            "someword",
            "more than two words",
        ]
        # Get intial textbox params
        initParams = {}
        for param in ["units", "fillColor", "color", "padding", "letterHeight",  "alignment", "text"]:
            initParams[param] = getattr(self.textbox, param)
        # Test
        for case in exemplars + tykes:
            for units in layout.unitTypes:
                # Setup textbox
                self.textbox.text = "A PsychoPy zealot knows a smidge of wx but JavaScript is the question."
                self.textbox.fillColor = "white"
                self.textbox.color = "black"
                self.textbox.padding = 0
                self.textbox.letterHeight = layout.Size((0, 10), units="pix", win=self.win)
                # Set test attributes
                self.textbox.units = units
                self.textbox.alignment = case
                # Draw and compare
                self.textbox.draw()
                #self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / f"textbox_{self.textbox._lineBreaking}_align_{case.replace(' ', '_')}.png")
                utils.compareScreenshot(Path(utils.TESTS_DATA_PATH) / f"textbox_{self.textbox._lineBreaking}_align_{case.replace(' ', '_')}.png", self.win, crit=20)
                self.win.flip()
        # Reset initial params
        for param, value in initParams.items():
            setattr(self.textbox, param, value)

    def test_speechpoint(self):
        self.obj.size = (0.5, 0.5)
        self.obj.fillColor = "red"

        # Create list of points to test
        cases = [
            (-3/8, 0),
            (3/8, 0),
            (0, -3/8),
            (0, 3/8)
        ]

        for x, y in cases:
            # Prepare window
            self.win.flip()
            # Set from case
            self.obj.speechPoint = (x, y)
            # Draw
            self.obj.draw()
            # Compare screenshots
            filename = f"{self.__class__.__name__}_testSpeechpoint_{int(x*8)}ovr8_{int(y*8)}ovr8.png"
            # self.win.getMovieFrame(buffer='back').save(Path(utils.TESTS_DATA_PATH) / filename)
            utils.compareScreenshot(filename, self.win, crit=8)

        self.obj.speechPoint = None

    def test_long_word_broken(self):
        # a word too long for a line on its own is broken part way through
        # (with a hyphen, unless `hyphenate` is False) rather than running out
        # of the box, in the same place with either line breaking
        text = ("i need a word which will go off the page, "
                "antidisestablishmentarianism is a very long word")
        # (100 wide, which "a very long word" exactly fills)
        args = dict(font="Noto Sans", units='pix', size=(100, 200),
                    padding=0, letterHeight=13)
        for hyphenate in (True, False):
            textbox = TextBox2(self.win, text, hyphenate=hyphenate,
                               lineBreaking=self.textbox._lineBreaking, **args)
            default = TextBox2(self.win, text, hyphenate=hyphenate,
                               lineBreaking='default', **args)
            textbox._layout()
            default._layout()
            assert len(textbox._renderChars) == int(hyphenate)
            assert textbox._lineLenChars == default._lineLenChars, hyphenate
        # what stays on a line leaves room for the hyphen, so no glyph goes
        # past the end of a line (but for the pixel LCD rendering pads glyphs
        # with), whatever the width (spaces can, but aren't seen, and "f" is
        # drawn past where it ends, by design)
        ink = [i for i, char in enumerate(text)
               if not char.isspace() and char != "f"]
        for hyphenate in (True, False):
            for width in range(40, 201, 3):
                textbox = TextBox2(self.win, text, font="Noto Sans",
                                   units='pix', size=(width, 400), padding=5,
                                   letterHeight=13, hyphenate=hyphenate,
                                   lineBreaking=self.textbox._lineBreaking)
                glyphs = textbox.verticesPix.reshape(-1, 4, 2)
                # (render-only glyphs, i.e. hyphens, come after the text's)
                drawn = ink + list(range(len(text), len(glyphs)))
                right = textbox.contentBox._vertices.pix[:, 0].max()
                assert glyphs[drawn][:, :, 0].max() <= right + 1, \
                    (hyphenate, width)

    def test_long_word_after_others(self):
        # a long word after others on a line goes to the next line before
        # it's broken, on the first line or after a new line as on any other
        # (and with either line breaking)
        args = dict(font="Noto Sans", units='pix', size=(101, 300), padding=0,
                    letterHeight=13, lineBreaking=self.textbox._lineBreaking)
        # (the line before it, and the start of the word, which starts the
        # line after it)
        cases = [
            ("go antidisestablishmentarianism", "go ", "antidisestablish"),
            ("first line\ngo antidisestablishmentarianism", "go ",
             "antidisestablish"),
            ("anti-disestablishmentarianism", "anti-", "disestablishm"),
        ]
        for text, before, wordStart in cases:
            textbox = TextBox2(self.win, text, **args)
            textbox._layout()
            lines = []
            for n in textbox._lineLenChars:
                lines.append(text[sum(map(len, lines)):][:n])
            assert before in lines, (text, lines)
            assert lines[lines.index(before) + 1].startswith(wordStart), \
                (text, lines)
            assert len(lines) > lines.index(before) + 2, (text, lines)
        # a word after a new line is broken as a word of its own, even where
        # not one character and a hyphen fit ("i" does, "a" and "-" don't),
        # rather than leaving a line with just a hyphen on it
        text = "i\nantidisestablishmentarianism"
        args['size'] = (6, 300)
        textbox = TextBox2(self.win, text, **args)
        textbox._layout()
        assert textbox._lineLenChars[0] == len("i\n")
        assert 0 not in textbox._lineLenChars, textbox._lineLenChars
        # in a box narrower than a letter, a word's first letter stays on its
        # line with the space after it, there being nothing to move or break
        # it at: a one letter word isn't hyphenated, nor is the space after
        # it left on a line of its own (only "go" is broken, after its "g")
        text = "x a\nb go"
        args['size'] = (5, 300)
        textbox = TextBox2(self.win, text, **args)
        textbox._layout()
        lines = []
        for n in textbox._lineLenChars:
            lines.append(text[sum(map(len, lines)):][:n])
        assert lines == ["x ", "a\n", "b ", "g", "o"], lines
        assert [rend['line'] for rend in textbox._renderChars] == [3]
        # what's moved to the next line is broken again if it doesn't fit
        # there either ("de" is 15 px wide, "i-" and "d-" 7 and 12 px), each
        # line below the last
        text = "b wide"
        args['size'] = (12, 300)
        textbox = TextBox2(self.win, text, **args)
        textbox._layout()
        lines = []
        for n in textbox._lineLenChars:
            lines.append(text[sum(map(len, lines)):][:n])
        assert lines == ["b ", "w", "i", "d", "e"], lines
        assert [rend['line'] for rend in textbox._renderChars] == [1, 2, 3]
        assert np.allclose(np.diff(textbox._lineBottoms),
                           -textbox.glFont.height)
        tops = textbox.verticesPix.reshape(-1, 4, 2)[[2, 3, 4, 5], 0, 1]
        assert np.all(np.diff(tops) < 0), tops

    def test_line_fits_to_edge(self):
        # text reaching the end of a line exactly fits on it, and spaces after
        # it aren't seen, so need no room (the box is as wide as "a very long
        # word", without the space after it)
        text = "a very long word and more"
        args = dict(font="Noto Sans", units='pix', padding=0, letterHeight=13)
        words = TextBox2(self.win, "a very long word", size=(None, None),
                         lineBreaking=self.textbox._lineBreaking, **args)
        textbox = TextBox2(self.win, text,
                           size=(words.contentBox._size.pix[0], 200),
                           lineBreaking=self.textbox._lineBreaking, **args)
        textbox._layout()
        assert textbox._lineLenChars[0] == len("a very long word "), \
            textbox._lineLenChars
        # nor does letterSpacing after the last letter (it's between letters),
        # so text fits in a box as wide as a box fitted to it, at any spacing
        for spacing in (0.6, 1.4, 2):
            fitted = TextBox2(self.win, text, size=(None, None),
                              letterSpacing=spacing,
                              lineBreaking=self.textbox._lineBreaking, **args)
            width = fitted.contentBox._size.pix[0]
            textbox = TextBox2(self.win, text, size=(width, 200),
                               letterSpacing=spacing,
                               lineBreaking=self.textbox._lineBreaking, **args)
            textbox._layout()
            assert textbox._lineLenChars == [len(text)], (spacing, width)
        # so either line breaking breaks lines in the same places, whatever
        # the width and letterSpacing (where text reaches is added up the
        # same way, so is the same to the last bit, as letterSpacing makes
        # widths which can't be held exactly)
        text = ("A PsychoPy zealot knows a smidge\nwx and JavaScript\n"
                "is the question, antidisestablishmentarianism")
        for spacing in (1, 1.4, 2):
            for width in range(40, 201, 3):
                lineLens = []
                for lineBreaking in ('default', self.textbox._lineBreaking):
                    textbox = TextBox2(self.win, text, size=(width, 600),
                                       letterSpacing=spacing,
                                       lineBreaking=lineBreaking, **args)
                    textbox._layout()
                    lineLens.append(textbox._lineLenChars)
                assert lineLens[0] == lineLens[1], (spacing, width)

    def test_hyphen_in_word_fits(self):
        # a "-" in the text is seen, so needs room on the line as the rest of
        # the word it ends does (it doesn't go past the end of the line, and
        # the word goes on the next line, or is broken, as it would be for
        # any other letter), the same with either line breaking
        text = "a well-known anti-establishment view\nx-y-z mid-air re-entry"
        # (glyphs but for spaces and new lines, which aren't seen)
        ink = [i for i, char in enumerate(text) if not char.isspace()]
        args = dict(font="Noto Sans", units='pix', padding=5, letterHeight=13)
        for width in range(30, 201, 3):
            lineLens = []
            for lineBreaking in ('default', self.textbox._lineBreaking):
                textbox = TextBox2(self.win, text, size=(width, 600),
                                   lineBreaking=lineBreaking, **args)
                glyphs = textbox.verticesPix.reshape(-1, 4, 2)
                # (render-only glyphs, i.e. hyphens, come after the text's)
                drawn = ink + list(range(len(text), len(glyphs)))
                right = textbox.contentBox._vertices.pix[:, 0].max()
                # (but for the pixel LCD rendering pads glyphs with)
                assert glyphs[drawn][:, :, 0].max() <= right + 1, \
                    (lineBreaking, width)
                lineLens.append(textbox._lineLenChars)
            assert lineLens[0] == lineLens[1], width

    def test_line_before_newline_wraps(self):
        # text on a line ending in a new line wraps where it's too wide, as on
        # any other line, rather than running out of the box (the new line
        # isn't seen, so needs no room), whatever the width and with either
        # line breaking
        text = ("A PsychoPy zealot knows a smidge\nwx and JavaScript\n"
                "is the question, also\nwhat")
        # (glyphs but for spaces and new lines, which aren't seen, and "f",
        # which is drawn past where it ends, by design)
        ink = [i for i, char in enumerate(text)
               if not char.isspace() and char != "f"]
        for width in range(40, 201, 3):
            textbox = TextBox2(self.win, text, font="Noto Sans", units='pix',
                               size=(width, 400), padding=5, letterHeight=13,
                               lineBreaking=self.textbox._lineBreaking)
            glyphs = textbox.verticesPix.reshape(-1, 4, 2)
            # (render-only glyphs, i.e. hyphens, come after the text's)
            drawn = ink + list(range(len(text), len(glyphs)))
            right = textbox.contentBox._vertices.pix[:, 0].max()
            # (but for the pixel LCD rendering pads glyphs with)
            assert glyphs[drawn][:, :, 0].max() <= right + 1, width

    def test_caret_after_hyphen(self):
        # the hyphen where a word is broken is drawn but isn't part of the
        # text, so doesn't put the caret out by a character after it
        text = "antidisestablishmentarianism"
        textbox = TextBox2(self.win, text, font="Noto Sans", units='pix',
                           size=(100, 200), padding=0, letterHeight=13,
                           editable=True,
                           lineBreaking=self.textbox._lineBreaking)
        textbox._layout()
        assert len(textbox._renderChars) == 1
        firstLine = textbox._lineLenChars[0]
        assert sum(textbox._lineLenChars) == len(text)
        glyphs = textbox.verticesPix.reshape(-1, 4, 2)
        # caret at the end goes after the last letter (its right edge, to
        # within its side bearing, as the caret goes where the next letter
        # would start)
        textbox.caret.index = len(text)
        assert textbox.caret.vertices[0][0] == pytest.approx(
            glyphs[len(text) - 1][2][0], abs=1.5)
        # at the start of the second line, before its first letter (its left
        # edge, likewise)
        textbox.caret.index = firstLine
        assert textbox.caret.row == 1
        assert textbox.caret.vertices[0][0] == pytest.approx(
            glyphs[firstLine][1][0], abs=1.5)
        # (not a letter out, as letters here are wider than that)
        assert np.ptp(glyphs[firstLine, :, 0]) > 3
        # and typing there puts the letter there
        textbox.addCharAtCaret("X")
        assert textbox.text == text[:firstLine] + "X" + text[firstLine:]

    def test_lines_aligned(self):
        # right aligned lines end at the right of the box: the end of their
        # last letter, or of the hyphen where a word's broken (not the start
        # of the last letter, nor spacing after it), and a box which fits its
        # text is as wide as it (to within the pixel LCD rendering pads
        # glyphs with)
        # (lines ending in spaces, a new line, a hyphen and the text's end,
        # after letters whose glyphs end where they do, unlike "f")
        text = ("A PsychoPy zealot knows a smidge\n"
                "wx and antidisestablishmentarianism")
        args = dict(font="Noto Sans", units='pix', padding=0, letterHeight=13,
                    lineBreaking=self.textbox._lineBreaking)
        for spacing in (1, 2.0):
            textbox = TextBox2(self.win, text, size=(150, 300),
                               alignment='top right', letterSpacing=spacing,
                               **args)
            glyphs = textbox.verticesPix.reshape(-1, 4, 2)
            right = textbox.contentBox._vertices.pix[:, 0].max()
            hyphenLines = [rend['line'] for rend in textbox._renderChars]
            assert hyphenLines, spacing
            start = 0
            for lineN, nChars in enumerate(textbox._lineLenChars):
                ink = [i for i in range(start, start + nChars)
                       if not text[i].isspace()]
                if lineN in hyphenLines:
                    ink.append(len(text) + hyphenLines.index(lineN))
                lineEnd = glyphs[ink][:, :, 0].max()
                assert lineEnd == pytest.approx(right, abs=1), (spacing, lineN)
                start += nChars
        textbox = TextBox2(self.win, text, size=(None, None), **args)
        glyphs = textbox.verticesPix.reshape(-1, 4, 2)
        right = textbox.contentBox._vertices.pix[:, 0].max()
        assert glyphs[:, :, 0].max() == pytest.approx(right, abs=1)

    def test_glyphs_not_cut_off(self):
        # a glyph off the pixel grid shows all of its ink, none of it cut off
        # at the edges of its quad (e.g. the bottom of an 'o' flattened), so
        # the ink drawn is the same wherever between pixels it is (and
        # however it's turned)
        self.win.flip()
        empty = np.asarray(self.win._getFrame(buffer='back'), dtype=float)

        def inkAt(dx, dy, ori):
            textbox = TextBox2(self.win, "o", font="Noto Sans", units='pix',
                               pos=(dx, dy), size=(100, 100), padding=0,
                               letterHeight=30, color='white', ori=ori,
                               alignment='center',
                               lineBreaking=self.textbox._lineBreaking)
            textbox.draw()
            frame = np.asarray(self.win._getFrame(buffer='back'), dtype=float)
            self.win.flip()
            return np.abs(frame - empty).sum()

        for ori in (0, 30):
            onGrid = inkAt(0, 0, ori)
            assert onGrid > 0
            for dx, dy in ((0, 0.25), (0, 0.5), (0, 0.75), (0.5, 0),
                           (0.3, 0.6)):
                assert inkAt(dx, dy, ori) == pytest.approx(onGrid, rel=0.005), \
                    (ori, dx, dy)

    def test_letter_spacing_layout(self):
        # letters are spaced out (or squeezed together) by letterSpacing: half
        # an em more (or less) after every character for each 1 above (or
        # below) 1, the same after narrow characters (e.g. 'i' and 'l') as
        # after wide ones, with either line breaking, including where they're
        # broken
        text = "A PsychoPy zealot knows a smidge of wx"
        ink = [i for i, char in enumerate(text) if not char.isspace()]
        args = dict(font="Noto Sans", units='pix', padding=0, letterHeight=13)

        def glyphsX(lineBreaking, spacing, size, chars=ink):
            textbox = TextBox2(self.win, text, letterSpacing=spacing,
                               lineBreaking=lineBreaking, size=size, **args)
            return textbox.verticesPix.reshape(-1, 4, 2)[chars][:, 1, 0]

        unspaced = glyphsX(self.textbox._lineBreaking, 1, (1000, 100))
        for spacing in (0.6, 1.4, 2.0):
            spaced = glyphsX(self.textbox._lineBreaking, spacing, (1000, 100))
            # (each letter has as many characters before it on the line as its
            # index, each adding the same space)
            added = np.array(ink) * (spacing - 1) * 13 / 2
            assert spaced == pytest.approx(unspaced + added, abs=1e-3), spacing
            assert np.allclose(spaced, glyphsX('default', spacing, (1000, 100)))
        # however tightly they're squeezed, characters don't go back past the
        # one before them: squeezed more than any is wide, each starts where
        # the line does (so its glyph is drawn where it would be first on it)
        everything = list(range(len(text)))
        # (where each character starts, by the advances shaping gives)
        shaped = TextBox2(self.win, text, **args)
        shaped._layout()
        penX = np.cumsum([0] + shaped._shapedCache[1].advances[:-1])
        squeezed = glyphsX(self.textbox._lineBreaking, -10, (1000, 100),
                           chars=everything)
        assert squeezed == pytest.approx(
            glyphsX(self.textbox._lineBreaking, 1, (1000, 100),
                    chars=everything) - penX, abs=1e-3)
        # (a word broken across lines, at 2 a letter and a hyphen are wider)
        broken = glyphsX(self.textbox._lineBreaking, 2, (90, 400))
        assert np.allclose(broken, glyphsX('default', 2, (90, 400)))

    def test_letter_spacing(self):
        cases = (0.6, 0.8, 1, None, 1.2, 1.4, 1.6, 1.8, 2.0)

        for case in cases:
            self.win.flip()
            # Set letter spacing
            self.obj.letterSpacing = case
            # Draw
            self.obj.draw()
            # Compare
            nameSafe = str(case).replace(".", "p")
            filename = Path(utils.TESTS_DATA_PATH) / f"{self.__class__.__name__}_testLetterSpacing_{nameSafe}.png"
            # self.win.getMovieFrame(buffer='back').save(filename)
            utils.compareScreenshot(filename, self.win, crit=20)

    # --- text laid out right to left, which is shaped ------------------------

    def _layOutArabic(self, text, font="Noto Sans Arabic", **attrs):
        """Lay out some text right to left (so it's shaped), in a Google font
        (one with Arabic, unless given), returning the corners (pix) of each
        quad, render-only characters' after those of the text's characters
        (n, 4, 2)."""
        self.textbox.fontMGR.addGoogleFont(font)
        self.textbox.font = font
        for name, value in attrs.items():
            setattr(self.textbox, name, value)
        self.textbox.languageStyle = 'Arabic'
        self.textbox.text = text
        self.textbox.draw()
        return np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)

    def _clusterStarts(self):
        """Index of the first character of the cluster each character of the
        textbox's text is in, as it's shaped in the textbox's font (which
        characters are drawn together depends on the font)."""
        from psychopy.visual.textbox2.shaping import ShapedText
        return ShapedText(
            self.textbox.glFont.hbFont, self.textbox._text, baseDir='R'
        ).clusterStart

    @staticmethod
    def _wordSpans(text):
        """Start and end of each word of some text."""
        spans = []
        start = 0
        for word in text.split(' '):
            spans.append((start, start + len(word)))
            start += len(word) + 1
        return spans

    def test_rtl_lines_in_order(self):
        # a paragraph read right to left starts on the right of its first
        # line, and goes on from the right of the next (lines are broken in
        # the order the text is typed in, and then drawn right to left)
        text = "كتب الولد رسالة طويلة جدا إلى صديقه في المدينة البعيدة"
        quads = self._layOutArabic(text, alignment='top right')
        lineNs = self.textbox._lineNs
        assert lineNs.max() >= 2
        assert np.all(np.diff(lineNs) >= 0)
        # each word right of the next on its line
        spans = self._wordSpans(text)
        for (s0, e0), (s1, e1) in zip(spans[:-1], spans[1:]):
            if lineNs[s0] == lineNs[s1]:
                assert quads[s0:e0, :, 0].min() > quads[s1:e1, :, 0].max()
        # the first line reaches the right of the box
        right = self.textbox.contentBox._vertices.pix[:, 0].max()
        first = quads[:len(text)][lineNs == 0]
        assert first[:, :, 0].max() == pytest.approx(right, abs=2)

    def test_rtl_quad_for_each_char(self):
        # each character has a quad of its own, before any other glyphs drawn:
        # the first of a cluster drawn as one glyph (here kasra-shadda, and
        # lam-alef in fonts which draw it as one) has its glyph, the others
        # have nothing
        text = "لا مُدَرِّسَةٌ"
        quads = self._layOutArabic(text)
        n = len(text)
        assert len(self.textbox._lineNs) == n
        assert len(quads) == n + len(self.textbox._renderChars)
        clusterStarts = self._clusterStarts()
        kasra = text.index("\u0650")
        assert clusterStarts[kasra + 1] == kasra  # (the shadda after it)
        for i in range(n):
            if clusterStarts[i] != i:
                assert np.ptp(quads[i, :, 0]) == 0, i
            elif text[i] != ' ':
                assert np.ptp(quads[i, :, 0]) > 0, i

    def test_rtl_quad_is_main_glyph(self):
        # in fonts which draw a letter's dots as a glyph of their own (as the
        # Google copy of Noto Sans Arabic does teh marbuta's), the letter's
        # quad is its own glyph, as tall as the letter, not its dots
        text = "ة"
        quads = self._layOutArabic(text)
        heights = np.ptp(quads[:, :, 1], axis=1)
        assert heights[0] == heights.max()

    def test_rtl_glyphs_as_shaped(self):
        # glyphs (diacritics included) are put just where HarfBuzz puts them
        import uharfbuzz as hb

        word = "مُدَرِّسَةٌ"
        quads = self._layOutArabic(word)
        font = self.textbox.glFont
        buf = hb.Buffer()
        buf.add_str(word)
        buf.guess_segment_properties()
        buf.cluster_level = hb.BufferClusterLevel.MONOTONE_CHARACTERS
        hb.shape(font.hbFont, buf, {})
        # each cluster's main glyph (the one which moves the pen along, or
        # the first), which is its first character's quad
        expected = {}
        advances = {}
        pen = 0.0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            glyph = font.glyphByIndex(info.codepoint)
            if (info.cluster not in expected
                    or pos.x_advance > advances[info.cluster]):
                expected[info.cluster] = (
                    pen + pos.x_offset / 64 + glyph.offset[0],
                    pos.y_offset / 64 + glyph.offset[1])
                advances[info.cluster] = pos.x_advance
            pen += pos.x_advance / 64
        # (each character but the shadda, which Noto draws with the kasra
        # before it as one glyph)
        assert len(expected) == len(word) - 1
        drawn = {i: (quads[i, :, 0].min(), quads[i, 0, 1]) for i in expected}
        for i in expected:
            for axis in (0, 1):
                assert drawn[i][axis] - drawn[0][axis] == pytest.approx(
                    expected[i][axis] - expected[0][axis], abs=0.01), (i, axis)

    def test_rtl_numbers(self):
        # numbers in right-to-left text are drawn left to right
        text = "عندك 12 جملة"
        quads = self._layOutArabic(text)
        one, two = text.index('1'), text.index('2')
        assert quads[one, :, 0].max() <= quads[two, :, 0].min() + 0.01
        # (and between the words either side of them)
        assert quads[0, :, 0].min() > quads[two, :, 0].max()
        assert quads[len(text) - 1, :, 0].max() < quads[one, :, 0].min()

    def test_rtl_isolate(self):
        # text in an isolate (here left to right, LRI ... PDI) is laid out
        # (python-bidi's algorithm doesn't take isolates), in its direction,
        # where the isolate is
        text = "عندك ⁦ab cd⁩ جملة"
        quads = self._layOutArabic(text)
        a, d = text.index('a'), text.index('d')
        assert quads[a, :, 0].max() <= quads[d, :, 0].min() + 0.01
        assert quads[0, :, 0].min() > quads[d, :, 0].max()
        assert quads[len(text) - 1, :, 0].max() < quads[a, :, 0].min()

    def test_rtl_styling(self):
        # markup is read in the order the text is typed in
        text = "**كتب** الولد [color=red]رسالة[/color]"
        self._layOutArabic(text)
        visible = "كتب الولد رسالة"
        assert self.textbox._text == visible
        bold = self.textbox._styles['bold']
        assert [bool(b) for b in bold] == [i < 3 for i in range(len(visible))]
        colors = np.asarray(self.textbox._colors).reshape(-1, 4, 4)
        start = visible.index("رسالة")
        for i in range(len(visible)):
            isRed = np.allclose(colors[i, 0, :3], (1, 0, 0))
            assert isRed == (i >= start), i

    def test_rtl_cluster_color(self):
        # a glyph drawn for several characters (here an fi ligature, in a run
        # read left to right) is the color of the first of them
        self._layOutArabic("[color=red]f[/color]i", font="Noto Sans")
        assert self._clusterStarts() == [0, 0]
        colors = np.asarray(self.textbox._colors).reshape(-1, 4, 4)
        assert np.allclose(colors[0, :, :3], (1, 0, 0))

    def test_language_style_after_text(self):
        # setting the language style lays out the text already there again
        # (seen by which end of the line the paragraph starts at: its first
        # word, read left to right, is on the left of the word read right to
        # left after it in a paragraph read left to right, and on its right
        # in one read right to left)
        self.textbox.fontMGR.addGoogleFont("Noto Sans Arabic")
        self.textbox.font = "Noto Sans Arabic"
        self.textbox.text = "ab بت"

        def firstOnLeft():
            self.textbox.draw()
            quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
            return quads[0, :, 0].mean() < quads[3, :, 0].mean()

        assert firstOnLeft()
        self.textbox.languageStyle = 'Arabic'
        assert not firstOnLeft()
        self.textbox.languageStyle = 'LTR'
        assert firstOnLeft()
        # (and with features given which are the same whichever way the
        # paragraphs are read)
        self.textbox.fontFeatures = {
            'kern': True, 'liga': True, 'clig': True, 'calt': True}
        assert firstOnLeft()
        self.textbox.languageStyle = 'RTL'
        assert not firstOnLeft()

    def test_rtl_long_word_broken(self):
        # a word too long for a line is broken across lines, not between a
        # letter and a diacritic on it
        word = "مُسْتَشْفَيَاتُهُمْ"
        self._layOutArabic(word, size=(0.25, 1), hyphenate=True)
        lineLens = self.textbox._lineLenChars
        assert len(lineLens) > 1
        assert sum(lineLens) == len(word) and min(lineLens) > 0
        start = 0
        for lineLen in lineLens[:-1]:
            start += lineLen
            assert not unicodedata.category(word[start]).startswith('M')
        # (each broken line is hyphenated)
        assert len(self.textbox._renderChars) >= len(lineLens) - 1

    def test_rtl_relayout_same_text(self):
        # text laid out again (e.g. at another size) isn't shaped again, but
        # it's laid out as it was, even after words were broken across lines
        # (which shapes their parts again) at another size
        text = "كتب " + "مُسْتَشْفَيَاتُهُمْ" * 2
        wide = self._layOutArabic(text, size=(1, 1)).copy()
        shapedFirst = self.textbox._shapedCache[1]
        self.textbox.size = (0.25, 1)
        self.textbox.draw()
        assert self.textbox._shapedCache[1] is shapedFirst
        assert len(self.textbox._lineLenChars) > 2  # (a word broken)
        self.textbox.size = (1, 1)
        self.textbox.draw()
        assert self.textbox._shapedCache[1] is shapedFirst
        again = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        assert np.array_equal(again, wide)
        # (and shaped again for other text)
        self.textbox.text = text + " "
        self.textbox.draw()
        assert self.textbox._shapedCache[1] is not shapedFirst

    def test_glyph_values_kept(self):
        # the values each glyph's quad is made from are kept from one layout
        # to the next (see `_glyphQuadValues`), so text laid out again (with
        # glyphs it's had and glyphs it hasn't, and in another font) is laid
        # out as it is in a textbox laying it out for the first time
        args = dict(units='pix', size=(120, 120), letterHeight=14,
                    lineBreaking=self.textbox._lineBreaking)
        kept = TextBox2(self.win, "abc", font="Noto Sans", **args)
        kept._layout()
        for text, font in [("cab", "Noto Sans"), ("abc xyz", "Noto Sans"),
                           ("xyz ABC", "DejaVu Serif"), ("abc", "Noto Sans")]:
            kept.font = font
            kept.text = text
            kept._layout()
            fresh = TextBox2(self.win, text, font=font, **args)
            fresh._layout()
            assert np.array_equal(kept._texcoords, fresh._texcoords), text
            assert np.array_equal(kept.vertices, fresh.vertices), text

    def test_fontFeatures_shapes_again(self):
        # font features are shaped with, so text is laid out (and shaped)
        # again when they change, even when they're changed in place
        text = "\u0643\u062a\u0628 AVAV"
        latin = slice(4, 8)

        def latinWidth(quads):
            return quads[latin, :, 0].max() - quads[latin, :, 0].min()

        kerned = latinWidth(self._layOutArabic(text))
        assert self.textbox.fontFeatures is None
        self.textbox.fontFeatures = {'kern': False}
        self.textbox.draw()
        unkerned = latinWidth(
            np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2))
        assert unkerned > kerned + 1
        self.textbox.fontFeatures['kern'] = True
        self.textbox.draw()
        assert latinWidth(np.asarray(
            self.textbox._vertices.pix).reshape(-1, 4, 2)) == kerned

    def test_fontFeatures_right_to_left(self):
        # features given apply to text read right to left too (here, the
        # required ligatures, which draw lam-alef with other glyphs)
        text = "\u0644\u0627"
        self._layOutArabic(text)
        usual = np.array(self.textbox._texcoords)
        self.textbox.fontFeatures = {'rlig': False}
        self.textbox.draw()
        assert not np.array_equal(self.textbox._texcoords, usual)

    @pytest.mark.parametrize('languageStyle, given, expected', [
        # text read left to right has kerning and ligatures off, unless
        # they're asked for, and text read right to left has the font's
        ('LTR', None, ({'kern': False, 'liga': False, 'clig': False,
                        'calt': False}, {})),
        ('LTR', {'kern': True, 'smcp': True},
         ({'kern': True, 'liga': False, 'clig': False, 'calt': False,
           'smcp': True}, {'kern': True, 'smcp': True})),
        # text laid out right to left has the font's, either way
        ('RTL', None, ({}, {})),
        ('Arabic', {'liga': False}, ({'liga': False}, {'liga': False})),
    ])
    def test_fontFeatures_by_direction(self, languageStyle, given, expected):
        self.textbox.languageStyle = languageStyle
        self.textbox.fontFeatures = given
        assert self.textbox._shapingFeatures() == expected

    def test_fontFeatures_checked(self):
        # features are copied (so changing the dict given changes nothing),
        # numbers and numpy values are taken, and tags which aren't four
        # characters (which HarfBuzz would ignore) or settings which aren't
        # numbers are refused
        given = {'liga': np.True_, 'salt': np.int64(2)}
        self.textbox.fontFeatures = given
        given['kern'] = True
        assert self.textbox.fontFeatures == {'liga': True, 'salt': 2}
        assert type(self.textbox.fontFeatures['liga']) is bool
        assert type(self.textbox.fontFeatures['salt']) is int
        with pytest.raises(ValueError):
            self.textbox.fontFeatures = {'kerning': False}
        with pytest.raises(ValueError):
            self.textbox.fontFeatures = {1: False}
        with pytest.raises(TypeError):
            self.textbox.fontFeatures = {'kern': 'no'}
        self.textbox.fontFeatures = None
        assert self.textbox.fontFeatures is None

    def test_fontFeatures_placeholder(self):
        # the placeholder is drawn with the same features
        textbox = TextBox2(self.win, "", placeholder="Type here",
                           font="Noto Sans", units='height', size=(1, 1),
                           letterHeight=0.1, editable=True,
                           fontFeatures={'kern': True})
        textbox.draw()
        assert textbox._placeholder.fontFeatures == {'kern': True}
        textbox.fontFeatures = {'liga': True}
        assert textbox._placeholder.fontFeatures == {'liga': True}

    def _layOutLTR(self, text, font="Noto Sans", **attrs):
        """Lay out some text left to right, in pix, returning the corners
        (pix) of each quad (n, 4, 2)."""
        self.textbox.fontMGR.addGoogleFont(font)
        self.textbox.font = font
        self.textbox.units = 'pix'
        self.textbox.size = (120, 120)
        self.textbox.letterHeight = 20
        for name, value in attrs.items():
            setattr(self.textbox, name, value)
        self.textbox.text = text
        self.textbox.draw()
        return np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)

    def test_ltr_ligatures_asked_for(self):
        # text laid out left to right has no ligatures unless they're asked
        # for (here Noto Sans' ffi): then the glyph drawn for several
        # characters is the first's quad, the others' have no width, and the
        # caret goes part way across it
        text = "office"
        quads = self._layOutLTR(text)
        assert np.all(np.ptp(quads[:len(text), :, 0], axis=1) > 0)
        quads = self._layOutLTR(text, fontFeatures={'liga': True})
        widths = np.ptp(quads[:len(text), :, 0], axis=1)
        assert list(widths > 0) == [True, True, False, False, True, True]
        xs = self._caretXs()
        assert np.all(np.diff(xs) > 0)
        # (from the left of the ligature to its right, to within its side
        # bearings)
        assert xs[1] == pytest.approx(quads[1, :, 0].min(), abs=1.5)
        assert xs[4] == pytest.approx(quads[1, :, 0].max(), abs=1.5)

    def test_ltr_kerning_asked_for(self):
        # text laid out left to right isn't kerned unless it's asked for
        text = "AVAV"

        def width(quads):
            return quads[:len(text), :, 0].max() - quads[:len(text), :, 0].min()

        plain = width(self._layOutLTR(text))
        kerned = width(self._layOutLTR(text, fontFeatures={'kern': True}))
        assert kerned < plain - 1

    def test_ltr_right_to_left_within(self):
        # text read right to left within a paragraph read left to right is
        # drawn right to left, where it is in the paragraph
        text = "ab بتث cd"
        quads = self._layOutLTR(text, font="Noto Sans Arabic")
        a, b, c = text.index('ب'), text.index('ت'), text.index('ث')
        assert quads[a, :, 0].min() > quads[b, :, 0].min() > quads[c, :, 0].min()
        assert quads[1, :, 0].max() < quads[c, :, 0].min()
        assert quads[a, :, 0].max() < quads[text.index('c'), :, 0].min()
        # (and the caret goes along it as it's read, after each letter on
        # its left)
        xs = self._caretXs()
        assert xs[b] > xs[c] > xs[c + 1]
        assert xs[b] == pytest.approx(quads[a, :, 0].min(), abs=1.5)

    def test_text_ending_in_new_line(self):
        # text ending with a new line ends with an empty line, which the caret
        # goes on at the end of the text (with either line breaking)
        self._layOutLTR("abc\n")
        assert len(self.textbox._lineBottomsRel) == 2
        self.textbox.caret.index = 4
        assert self.textbox.caret.row == 1
        assert self.textbox.caret.vertices[0, 1] < self.textbox._vertices.pix[:, 1].min()

    def _caretXs(self):
        """Where the caret is drawn (x, pix) at each index of the text."""
        xs = []
        for i in range(len(self.textbox._text) + 1):
            self.textbox.caret.index = i
            xs.append(self.textbox.caret.vertices[0, 0])
        return np.array(xs)

    def test_rtl_caret_moves_left(self):
        # the caret goes on to the left through text read right to left,
        # starting on the right of the first character and ending on the left
        # of the last
        text = "كتب الولد"
        quads = self._layOutArabic(text, alignment='center')
        xs = self._caretXs()
        assert np.all(np.diff(xs) < 0)
        # (characters are drawn as wide as their glyph, not as far as the next
        # one along, so their edges are a little in from the caret)
        assert xs[0] == pytest.approx(quads[0, :, 0].max(), abs=3)
        assert xs[-1] == pytest.approx(quads[len(text) - 1, :, 0].min(), abs=3)

    def test_rtl_caret_in_ligature(self):
        # in a glyph drawn for several characters (here an fi ligature, in a
        # run read left to right), the caret goes part way across it
        quads = self._layOutArabic("fi", font="Noto Sans")
        assert self._clusterStarts() == [0, 0]
        xs = self._caretXs()
        # (at the start of the line, read right to left, the caret is at its
        # right, but put beside the f, it's on its left)
        caret = self.textbox.caret
        caret.index = 0
        caret.upstream = False
        xs[0] = caret.vertices[0, 0]
        assert xs[0] < xs[1] < xs[2]
        assert xs[0] == pytest.approx(quads[0, :, 0].min(), abs=3)
        assert xs[2] == pytest.approx(quads[0, :, 0].max(), abs=3)

    def test_rtl_caret_numbers(self):
        # the caret goes on to the right through numbers in right-to-left text,
        # after each digit on its right
        text = "عندك 12 جملة"
        quads = self._layOutArabic(text)
        xs = self._caretXs()
        one, two = text.index('1'), text.index('2')
        assert xs[two] < xs[two + 1]
        assert xs[two] == pytest.approx(quads[one, :, 0].max(), abs=3)
        assert xs[two + 1] == pytest.approx(quads[two, :, 0].max(), abs=3)
        # (before the number, it's after the space before it, which is read
        # right to left, so on its left: the right of the number)
        assert xs[one] == pytest.approx(xs[two + 1], abs=3)

    @pytest.mark.parametrize('typed', ["abc", "12"])
    def test_rtl_caret_follows_typing(self, typed):
        # typing text read left to right into text read right to left, the
        # caret stays just after what's typed (on its right), and goes back
        # to after the last Arabic letter typed (on its left)
        self.textbox.editable = True
        self._layOutArabic("سلام ")
        for char in typed:
            self.textbox._onText(char)
            self.textbox.draw()
            i = self.textbox.caret.index - 1
            quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
            caretX = self.textbox.caret.vertices[0, 0]
            assert caretX == pytest.approx(quads[i, :, 0].max(), abs=3), char
            # (on the right of everything typed so far, whose ink may reach
            # a little past where the next character goes)
            start = len("سلام ")
            assert caretX > quads[start:i + 1, :, 0].mean(axis=1).max()
        for char in " د":
            self.textbox._onText(char)
        self.textbox.draw()
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        caretX = self.textbox.caret.vertices[0, 0]
        dal = len(self.textbox._text) - 1
        assert caretX == pytest.approx(quads[dal, :, 0].min(), abs=3)

    def _press(self, key, times=1):
        """Press a key which moves the caret (drawn after each, as when
        typed), returning where the caret is after each press: (x on screen,
        row, index)."""
        after = []
        for _ in range(times):
            self.textbox._onCursorKeys(key)
            self.textbox.draw()
            caret = self.textbox.caret
            after.append((caret.vertices[0, 0], caret.row, caret.index))
        return after

    @pytest.mark.parametrize('flipHoriz', [False, True])
    def test_rtl_arrows_move_on_screen(self, flipHoriz):
        # the arrow keys move the caret the way they point on screen, a place
        # at a time, through text read either way, and each place in the text
        # is gone to going one way or the other (where text read left to right
        # meets text read right to left, places are in two places)
        text = "سلام abc دنيا"
        self._layOutArabic(text, flipHoriz=flipHoriz, alignment='center')
        self.textbox.editable = True
        n = len(text)
        presses = 2 * n + 4
        for key, way in (('MOTION_LEFT', -1), ('MOTION_RIGHT', 1)):
            # (from one end to the other)
            self._press(('MOTION_RIGHT' if way < 0 else 'MOTION_LEFT'), presses)
            start = self.textbox.caret.vertices[0, 0]
            after = self._press(key, presses)
            xs = np.array([start] + [x for x, _, _ in after])
            assert {row for _, row, _ in after} == {0}
            steps = np.diff(xs)
            moved = np.flatnonzero(steps * way > 0.01)
            # (moving each press until the end, then staying there)
            assert len(moved) and np.all(moved == np.arange(len(moved)))
            assert np.allclose(steps[len(moved):], 0)
            visited = {index for _, _, index in after[:len(moved)]}
            if key == 'MOTION_LEFT':
                visitedLeft = visited
        assert visitedLeft | visited == set(range(n + 1))

    @pytest.mark.parametrize('typed, expected', [
        ('x', "سلام xabc دنيا"),
        ('ب', "سلام abcب دنيا"),
    ])
    def test_rtl_arrows_between_runs(self, typed, expected):
        # where a word read left to right meets text read right to left, the
        # caret can be put beside either of them, and what's typed goes where
        # the caret is drawn, whichever way it's read
        text = "سلام abc دنيا"
        # (aligned right, so what's right of the caret stays put as it's typed)
        self._layOutArabic(text, alignment='top right')
        self.textbox.editable = True
        self.textbox.caret.index = 0
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        a, c = text.index('a'), text.index('c')
        # (left from the start, the caret goes to the right of "abc", then
        # through it, to its left)
        after = self._press('MOTION_LEFT', 9)
        xs = [x for x, _, _ in after]
        rightOfC = int(np.argmin(np.abs(np.array(xs) - quads[c, :, 0].max())))
        leftOfA = int(np.argmin(np.abs(np.array(xs) - quads[a, :, 0].min())))
        assert rightOfC < leftOfA
        assert xs[rightOfC] == pytest.approx(quads[c, :, 0].max(), abs=3)
        assert xs[leftOfA] == pytest.approx(quads[a, :, 0].min(), abs=3)
        # (back to the left of "abc", from its left, so beside the space
        # there, read right to left)
        self._press('MOTION_RIGHT', len(after) - 1 - leftOfA)
        caretX = self.textbox.caret.vertices[0, 0]
        assert caretX == pytest.approx(quads[a, :, 0].min(), abs=3)
        self.textbox._onText(typed)
        self.textbox.draw()
        assert self.textbox.text == expected
        # (where the caret was, and the caret is after it)
        i = expected.index(typed)
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        assert quads[i, :, 0].max() == pytest.approx(caretX, abs=3)
        assert self.textbox.caret.index == i + 1

    @pytest.mark.parametrize('text', [
        "abc سلام دنيا xyz", "سلام abc", "abc سلام"])
    @pytest.mark.parametrize('key, typed', [
        ('MOTION_BEGINNING_OF_LINE', 'q'), ('MOTION_BEGINNING_OF_LINE', 'ب'),
        ('MOTION_END_OF_LINE', 'q'), ('MOTION_END_OF_LINE', 'ب'),
    ])
    def test_rtl_home_end(self, text, key, typed):
        # home and end go to the ends of the line as it's read (its right and
        # left), even where it starts or ends with text read left to right,
        # and what's typed there goes there, whichever way it's read
        self._layOutArabic(text, alignment='center')
        self.textbox.editable = True
        self.textbox.caret.index = 5
        self.textbox.draw()
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        left, right = quads[:, :, 0].min(), quads[:, :, 0].max()
        home = key == 'MOTION_BEGINNING_OF_LINE'
        [(x, _, _)] = self._press(key)
        assert x == pytest.approx(right if home else left, abs=3)
        self.textbox._onText(typed)
        self.textbox.draw()
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        i = self.textbox.caret.index - 1
        assert self.textbox.text[i] == typed
        if home:
            assert quads[i, :, 0].max() >= quads[:, :, 0].max() - 1
        else:
            assert quads[i, :, 0].min() <= quads[:, :, 0].min() + 1

    def test_rtl_home_end_lines(self):
        # home and end stay on the caret's line, a line ending with a new
        # line too, and typing there goes on that line
        text = "abc سلام\nدنيا xyz"
        self._layOutArabic(text, alignment='center')
        self.textbox.editable = True
        self.textbox.caret.index = 2
        [(x, row, index)] = self._press('MOTION_END_OF_LINE')
        assert row == 0 and index == text.index('\n')
        self.textbox._onText('ب')
        assert self.textbox.text == "abc سلامب\nدنيا xyz"
        text = self.textbox.text
        self.textbox.caret.index = len(text)
        [(x, row, index)] = self._press('MOTION_BEGINNING_OF_LINE')
        assert row == 1 and index == text.index('\n') + 1

    def test_rtl_arrows_go_on_to_next_line(self):
        # at the left of a line of text read right to left, the left arrow
        # goes on to the right of the next line, and through every place in
        # the text in order
        text = "كتب الولد رسالة طويلة جدا إلى صديقه"
        self._layOutArabic(text, alignment='top right')
        self.textbox.editable = True
        assert max(self.textbox._lineNs) >= 1
        self.textbox.caret.index = 0
        after = self._press('MOTION_LEFT', 2 * len(text))
        indices = [index for _, _, index in after]
        assert indices[:len(text)] == list(range(1, len(text) + 1))
        rows = [row for _, row, _ in after]
        assert rows == sorted(rows)
        for k in np.flatnonzero(np.diff(rows)) + 1:
            # (the first place on a new line is its rightmost)
            row = rows[k]
            xs = [x for x, r, _ in after if r == row]
            assert after[k][0] == pytest.approx(max(xs))
        # and the right arrow goes back the same way
        back = self._press('MOTION_RIGHT', 2 * len(text))
        assert [index for _, _, index in back][:len(text)] == \
            list(range(len(text) - 1, -1, -1))

    def test_rtl_arrows_up_down(self):
        # up and down go to the nearest place on the line above or below, or
        # the start or end of the text from the first or last line
        text = "كتب الولد رسالة طويلة جدا إلى صديقه"
        self._layOutArabic(text, alignment='top right')
        self.textbox.editable = True
        lineNs = self.textbox._lineNs
        lastRow = max(lineNs)
        assert lastRow >= 1
        caretXs = self._caretXs()
        self.textbox.caret.index = 3
        x0 = self.textbox.caret.vertices[0, 0]
        [(x, row, index)] = self._press('MOTION_DOWN')
        assert row == 1
        onRow1 = [caretXs[i] for i in range(len(text))
                  if lineNs[i] == 1 and i > 0 and lineNs[i - 1] == 1]
        assert abs(x - x0) <= min(abs(np.array(onRow1) - x0)) + 0.01
        [(_, row, _)] = self._press('MOTION_UP')
        assert row == 0
        [(_, _, index)] = self._press('MOTION_UP')
        assert index == 0
        self._press('MOTION_DOWN', lastRow)
        [(_, row, index)] = self._press('MOTION_DOWN')
        assert index == len(text)

    def _click(self, pix):
        """Click (the left button) at a point on screen (pix), as the window
        does when the pointer is pressed in the textbox."""
        class Pointer:
            units = 'pix'

            def getPressed(self):
                return [1, 0, 0]

            def getPos(self):
                return pix

        self.textbox.mouse = Pointer()
        self.textbox._onMouse()
        self.textbox.draw()
        return self.textbox.caret.index

    def _across(self, i, f):
        """Point on screen a fraction `f` of the way across the quad of
        character i, from the left as it's laid out (half way up it)."""
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        tl, bl, br, tr = quads[i]
        return bl + f * (br - bl) + 0.5 * (tl - bl)

    def _caretMiddle(self, i, dx=0.0):
        """Point on screen half way up the caret at index i, `dx` (pix) to
        its right."""
        self.textbox.caret.index = i
        return self.textbox.caret.vertices.mean(axis=0) + (dx, 0)

    def test_caret_moves_by_grapheme(self):
        # the arrow keys move the caret a grapheme at a time, so not between
        # a letter and a vowel sign or mark on it, or inside consonants joined
        # by a virama: here हि (ha, i), न्दी (na, virama, da, ii) and में (ma,
        # e, anusvara), whose marks have no width
        text = "हिन्दी में"
        self._layOutLTR(text, font="Noto Sans Devanagari", size=(300, 120))
        self.textbox.caret.index = 0
        after = self._press('MOTION_RIGHT', 5)
        assert [index for x, row, index in after] == [2, 6, 7, 10, 10]
        assert np.all(np.diff([x for x, row, index in after[:4]]) > 0)
        after = self._press('MOTION_LEFT', 5)
        assert [index for x, row, index in after] == [7, 6, 2, 0, 0]

    def test_caret_moves_past_marks(self):
        # in text read right to left, the caret goes after a diacritic on a
        # letter (which has no width), not between the two
        text = "بَت"  # (beh, fatha, teh)
        self._layOutArabic(text)
        self.textbox.caret.index = 0
        after = self._press('MOTION_LEFT', 2)
        assert [index for x, row, index in after] == [2, 3]

    def test_caret_inside_grapheme(self):
        # where the caret is put inside a grapheme (by its index), it's drawn
        # at its end, as nothing drawn is between the two characters (here
        # the vowel sign i is drawn before ha, in हि)
        self._layOutLTR("हि", font="Noto Sans Devanagari")
        xs = self._caretXs()
        assert xs[0] < xs[1] == pytest.approx(xs[2])

    def test_click_places_caret_by_grapheme(self):
        # clicking puts the caret between graphemes: here not part way across
        # हि, and after the marks on ma at the end of में, not before them
        text = "हि में"
        self._layOutLTR(text, font="Noto Sans Devanagari", size=(300, 120),
                        editable=True)
        middle = (self._caretMiddle(0) + self._caretMiddle(2)) / 2
        assert self._click(middle + (1, 0)) == 2
        assert self._click(middle - (1, 0)) == 0
        assert self._click(self._caretMiddle(len(text), dx=-1)) == len(text)

    def test_typing_inside_grapheme(self):
        # typing a virama between two consonants (making them a conjunct, here
        # क्ष, one glyph) leaves the caret after it, inside the grapheme (drawn
        # at its end, where the caret after ssa is too), so what's typed next
        # goes there, not after ssa
        self._layOutLTR("कष", font="Noto Sans Devanagari", editable=True)
        self.textbox.caret.index = 1
        self.textbox._onText('्')
        assert (self.textbox._text, self.textbox.caret.index) == ("क्ष", 2)
        self.textbox._onText('र')
        assert (self.textbox._text, self.textbox.caret.index) == ("क्रष", 3)

    @pytest.mark.parametrize('text, index, expected', [
        ("abc", 1, "ac"),
        # a letter and the vowel sign on it (which would otherwise go onto
        # the letter before, or be left on its own)
        ("हिन", 0, "न"),
        ("कहि", 1, "क"),
        # consonants joined by a virama, and marks with no width
        ("क्षम", 0, "म"),
        ("में", 0, ""),
        ("بَت", 0, "ت"),  # (beh, fatha, teh)
        # from inside a grapheme (after a virama), the rest of it
        ("क्षम", 2, "क्म"),
    ])
    def test_delete_removes_grapheme(self, text, index, expected):
        # Delete removes the grapheme after the caret (a character with its
        # marks, or consonants joined by a virama), the caret staying where
        # it is, while Backspace removes one character
        self._layOutLTR(text, font="Noto Sans Devanagari", editable=True)
        self.textbox.caret.index = index
        self.textbox._onCursorKeys('MOTION_DELETE')
        assert (self.textbox._text, self.textbox.caret.index) == (
            expected, index)
        self._layOutLTR("हि", font="Noto Sans Devanagari", editable=True)
        self.textbox.caret.index = 2
        self.textbox._onCursorKeys('MOTION_BACKSPACE')
        assert (self.textbox._text, self.textbox.caret.index) == ("ह", 1)

    def test_delete_beside_markup(self):
        # Delete removes the character after the caret, not styling markup
        # before it, and Backspace the one before it
        self._layOutLTR("a[color=red]bc[/color]d", editable=True)
        self.textbox.caret.index = 1
        self.textbox._onCursorKeys('MOTION_DELETE')
        assert self.textbox.rawText == "a[color=red]c[/color]d"
        assert self.textbox._text == "acd"
        self.textbox.caret.index = 2
        self.textbox._onCursorKeys('MOTION_BACKSPACE')
        # (its tags going with the last character between them)
        assert self.textbox.rawText == "ad"

    @pytest.mark.parametrize('syntax, text, index, key, raw', [
        # the last character seen in a bit of markup takes the markup with
        # it, with either key
        ("md", "a[color=red]b[/color]c", 1, 'MOTION_DELETE', "ac"),
        ("md", "a**b**c", 2, 'MOTION_BACKSPACE', "ac"),
        ("md", "a*b*c", 1, 'MOTION_DELETE', "ac"),
        ("md", "a***b***c", 1, 'MOTION_DELETE', "ac"),
        ("md", "a\\*c", 1, 'MOTION_DELETE', "ac"),  # (an escape)
        # (markup within it too)
        ("md", "a[color=red]**b**[/color]c", 1, 'MOTION_DELETE', "ac"),
        ("html", "a<b>b</b>c", 2, 'MOTION_BACKSPACE', "ac"),
        # but not while it's still around something seen
        ("md", "a**bc**d", 1, 'MOTION_DELETE', "a**c**d"),
        ("md", "[color=red]a**b**[/color]c", 2, 'MOTION_BACKSPACE',
         "[color=red]a[/color]c"),
    ])
    def test_delete_takes_emptied_markup(self, syntax, text, index, key, raw):
        self._layOutLTR(text, formattingSyntax=syntax, editable=True)
        self.textbox.caret.index = index
        self.textbox._onCursorKeys(key)
        assert self.textbox.rawText == raw

    @pytest.mark.parametrize('languageStyle', ['LTR', 'Arabic'])
    @pytest.mark.parametrize('ori, flipHoriz, flipVert', [
        (30, False, False), (90, False, False), (200, False, False),
        (30, True, False), (-45, False, True), (0, True, True),
    ])
    def test_caret_turns_with_text(self, languageStyle, ori, flipHoriz,
                                   flipVert):
        # the caret is drawn where it is among the characters (relative to
        # their quads, which turning or flipping the text doesn't change),
        # standing as they do, however the text is turned or flipped
        text = "MOW كتب HAWK"
        self.textbox.font = "Noto Sans Arabic"
        self.textbox.fontMGR.addGoogleFont("Noto Sans Arabic")
        self.textbox.languageStyle = languageStyle
        self.textbox.text = text
        self.textbox.editable = True

        def relative():
            # (the caret's ends relative to the corners of the quads of
            # characters near it, by dot products, which turning and
            # flipping keep)
            self.textbox.draw()
            quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
            out = []
            for index in (0, 2, 6, len(text)):
                self.textbox.caret.index = index
                bottom, top = self.textbox.caret.vertices
                for i in (0, 5, len(text) - 1):
                    tl, bl, br, _ = quads[i]
                    for v in (bottom - bl, top - bottom):
                        out += [v.dot(tl - bl), v.dot(br - bl)]
            return np.array(out)

        expected = relative()
        self.textbox.ori = ori
        self.textbox.flipHoriz = flipHoriz
        self.textbox.flipVert = flipVert
        assert relative() == pytest.approx(expected, abs=0.5)

    @pytest.mark.parametrize('ori, flipHoriz', [(0, False), (30, False),
                                                (0, True)])
    def test_click_places_caret(self, ori, flipHoriz):
        # clicking in the text puts the caret at the nearest place on the line
        # (before a character, clicking its left, and after it its right),
        # wherever the text is, however it's turned or flipped
        text = "MOW HAWK\nWOMAN"
        self.textbox.font = "Noto Sans"
        self.textbox.text = text
        self.textbox.units = 'height'
        self.textbox.pos = (0.1, -0.1)
        self.textbox.ori = ori
        self.textbox.flipHoriz = flipHoriz
        self.textbox.editable = True
        self.textbox.draw()
        for i, char in enumerate(text):
            if char in ' \n':
                continue
            assert self._click(self._across(i, 0.2)) == i, i
            after = self._click(self._across(i, 0.8))
            assert after == i + 1, i
        # past the end of a line, the caret goes to the end of the line
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        last = text.index('\n') - 1
        assert self._click(self._across(last, 3)) == last + 1
        # and below the last line, to the nearest place on it
        tl, bl, br = quads[len(text) - 1, :3]
        assert self._click(br + 3 * (bl - tl)) == len(text)

    @pytest.mark.parametrize('ori, flipHoriz', [(0, False), (30, False),
                                                (0, True)])
    def test_rtl_click_places_caret(self, ori, flipHoriz):
        # in text which is shaped, clicking a character puts the caret before
        # it on the side it's read from, and after it on the other (its right
        # and left if it's read right to left), even where a character read
        # left to right meets one read right to left
        text = "سلام abc دنيا"
        self._layOutArabic(
            text, units='height', pos=(0.1, -0.1), ori=ori,
            flipHoriz=flipHoriz, alignment='center')
        self.textbox.editable = True
        self.textbox.draw()
        n = len(text)
        # (where the caret's drawn on screen, before each character and
        # after it, on its line, as Arabic glyphs may reach over their
        # neighbours, so aren't where the caret goes between them)
        def onScreen(index, upstream):
            caret = self.textbox.caret
            caret.index = index
            caret.upstream = upstream
            return caret.vertices[0]

        screen = np.array([[onScreen(i, upstream) for i in range(n + 1)]
                           for upstream in (True, False)])
        for i, char in enumerate(text):
            before = screen[1, i]  # (beside the character after the index)
            after = screen[0, i + 1]  # (beside the character before it)
            if np.allclose(before, after):
                continue  # (no width, e.g. the second of a cluster)
            assert self._click(before + 0.25 * (after - before)) == i, i
            assert self._click(before + 0.75 * (after - before)) == i + 1, i
        # where the caret's drawn is where it was clicked: just left of "abc",
        # where typing a Latin letter puts it at the start of "abc"
        a = text.index('a')
        self._click(self._across(a, -0.1))
        self.textbox._onText('x')
        assert self.textbox.text == "سلام xabc دنيا"

    def test_getCharAtPos(self):
        # the character under a point (in the textbox's units, or those
        # given), wherever the textbox is (a space too, which has a quad as
        # wide as it, though it shows nothing)
        text = "MOW HAWK"
        self.textbox.font = "Noto Sans"
        self.textbox.text = text
        self.textbox.units = 'height'
        self.textbox.pos = (0.1, -0.1)
        self.textbox.ori = 30
        self.textbox.draw()
        space = text.index(' ')
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        assert np.linalg.norm(quads[space, 2] - quads[space, 1]) > 2
        for i, char in enumerate(text):
            pix = self._across(i, 0.5)
            assert self.textbox.getCharAtPos(pix, units='pix') == i
            height = layout.Position(pix, units='pix', win=self.win).height
            assert self.textbox.getCharAtPos(height) == i
        assert self.textbox.getCharAtPos((10, 10), units='pix') is None

    def test_up_down_go_to_nearest_place(self):
        # up and down go to the place on the next line nearest the caret (not
        # as many characters along it, as characters are as wide as they
        # are), and back to near where they started past a short line
        text = "WWWWWW\niiiiiiiiiiiiiiii\nab\nWWWWWW"
        self.textbox.font = "Noto Sans"
        self.textbox.text = text
        self.textbox.editable = True
        self.textbox.draw()
        lineNs = self.textbox._lineNs
        caretXs = self._caretXs()
        self.textbox.caret.index = 3
        x0 = self.textbox.caret.vertices[0, 0]
        [(x1, row1, index1)] = self._press('MOTION_DOWN')
        assert row1 == 1
        onRow1 = np.array([caretXs[i] for i in range(len(text))
                           if lineNs[i] == 1])
        assert abs(x1 - x0) <= np.abs(onRow1 - x0).min() + 0.01
        assert index1 - text.index('i') > 3  # (narrower than W)
        [(_, row2, index2)] = self._press('MOTION_DOWN')
        assert row2 == 2 and index2 == text.index('ab') + 2  # (its end)
        [(x3, row3, index3)] = self._press('MOTION_DOWN')
        assert row3 == 3 and index3 == text.rindex('\n') + 4
        assert x3 == pytest.approx(x0)
        self._press('MOTION_UP', 3)
        assert self.textbox.caret.index == 3
        # (and up from the first line, to the start of the text, and down
        # from the last, to its end)
        [(_, _, index)] = self._press('MOTION_UP')
        assert index == 0
        self._press('MOTION_DOWN', 3)
        [(_, _, index)] = self._press('MOTION_DOWN')
        assert index == len(text)

    def test_rtl_up_down_keep_column(self):
        # moving down past a short line, the caret goes back to the place
        # nearest to where it started on the next long one
        text = "كتب الولد رسالة\nجدا\nإلى صديقه في المدينة"
        self._layOutArabic(text, alignment='top right')
        self.textbox.editable = True
        caretXs = self._caretXs()
        lineNs = self.textbox._lineNs
        # (at the left of the first line, before its new line)
        self.textbox.caret.index = text.index('\n')
        x0 = self.textbox.caret.vertices[0, 0]
        [(x1, row1, _)] = self._press('MOTION_DOWN')
        assert row1 == 1 and x1 > x0 + 10  # (the short line's left)
        [(x2, row2, _)] = self._press('MOTION_DOWN')
        assert row2 == 2
        onRow2 = np.array([caretXs[i] for i in range(len(text))
                           if lineNs[i] == 2])
        assert abs(x2 - x0) <= np.abs(onRow2 - x0).min() + 0.01
        # (and back up to where it started)
        self._press('MOTION_UP', 2)
        assert self.textbox.caret.vertices[0, 0] == pytest.approx(x0)

    @pytest.mark.parametrize('flipHoriz', [False, True])
    @pytest.mark.parametrize('alignment', ['top left', 'center', 'bottom right'])
    def test_rtl_caret_between_chars(self, flipHoriz, alignment):
        # wherever the text is put, and however it's flipped, the caret is
        # between the characters either side of it (between their middles, as
        # Arabic glyphs may reach over those next to them), on their line
        text = "كتب الولد رسالة طويلة جدا إلى صديقه"
        quads = self._layOutArabic(
            text, alignment=alignment, flipHoriz=flipHoriz)
        lineNs = self.textbox._lineNs
        for i in range(1, len(text)):
            if lineNs[i - 1] != lineNs[i] or ' ' in text[i - 1:i + 1]:
                continue  # (spaces have no glyph to be between)
            self.textbox.caret.index = i
            caret = self.textbox.caret.vertices
            middles = quads[[i - 1, i], :, 0].mean(axis=1)
            assert middles.min() <= caret[0, 0] <= middles.max(), i
            for j in (i - 1, i):
                assert caret[:, 1].min() < quads[j, :, 1].max()
                assert quads[j, :, 1].min() < caret[:, 1].max()

    def test_rtl_typing(self):
        # typing goes in the order it's typed, wherever the caret is drawn,
        # and the arrow keys move the caret the way they point
        self.textbox.editable = True
        self._layOutArabic("")

        def press(key):
            # (drawn after each key, as when typed)
            if key.startswith('MOTION_'):
                self.textbox._onCursorKeys(key)
            else:
                self.textbox._onText(key)
            self.textbox.draw()

        for char in "كتب":
            press(char)
        assert self.textbox.rawText == "كتب"
        assert self.textbox.caret.index == 3
        press('MOTION_RIGHT')  # (back, before the beh)
        assert self.textbox.caret.index == 2
        press("ا")
        assert self.textbox.rawText == "كتاب"
        press('MOTION_LEFT')  # (on, to the end)
        assert self.textbox.caret.index == 4
        press('MOTION_BACKSPACE')
        assert self.textbox.rawText == "كتا"
        # the caret ends up on the left of the text
        quads = np.asarray(self.textbox._vertices.pix).reshape(-1, 4, 2)
        caretX = self.textbox.caret.vertices[0, 0]
        assert caretX <= quads[:3, :, 0].min() + 3


def test_styling_raw2visible():
    # an index in the text as it's written is where it is in the text as it's
    # seen, or where the markup is, if it's in markup
    from psychopy.visual.textbox2.textbox2 import Styling

    styling = Styling("x [color=red]ab[/color] y", syntax="md")
    visible, _ = styling.getVisibleTextAndStyling()
    assert visible == "x ab y"
    expected = [0, 1, 2] + [2] * 11 + [3, 4] + [4] * 8 + [5, 6]
    assert [styling.raw2visible(i) for i in range(26)] == expected
    for i in range(len(visible) + 1):
        assert styling.raw2visible(styling.visible2raw(i)) == i


@pytest.mark.parametrize('syntax, text, bold', [
    ("md", "[color=red]a **b** c[/color]", "..x.."),
    ("html", "<span style=\"color: red\">a <b>b</b> c</span>", "..x.."),
    ("md", "**[color=red]a b c[/color]**", "xxxxx"),
])
def test_styling_nested(syntax, text, bold):
    # styles within others are each given to the characters they're on
    from psychopy.visual.textbox2.textbox2 import Styling

    styling = Styling(text, syntax=syntax)
    visible, styles = styling.getVisibleTextAndStyling()
    assert visible == "a b c"
    assert all(np.allclose(color, (1, 0, 0, 1)) for color in styles['color'])
    assert ''.join('x' if b else '.' for b in styles['bold']) == bold
    # (and indices are converted either way through the markup)
    for i in range(len(visible) + 1):
        assert styling.raw2visible(styling.visible2raw(i)) == i
    raw = [styling.raw2visible(i) for i in range(len(text) + 1)]
    assert raw[0] == 0 and raw[-1] == len(visible)
    assert all(a <= b for a, b in zip(raw[:-1], raw[1:]))


def _span(color):
    return '<span style="color: {}">'.format(color)


@pytest.mark.parametrize('syntax, text, visible, colors', [
    # (colors by the first letter of their names, '.' for none)
    ("md", "[color=red]a [color=blue]b[/color] c[/color]", "a b c", "rrbrr"),
    ("md", "[color=red]a [color=blue]b [color=green]c[/color] d[/color] e[/color]",
     "a b c d e", "rrbbgbbrr"),
    ("md", "[color=red][color=blue]b[/color][/color]", "b", "b"),
    ("md", "[color=red]a[/color] [color=red]b [color=blue]c[/color][/color]",
     "a b c", "r.rrb"),
    ("html", _span("red") + "a " + _span("blue") + "b</span> c</span>",
     "a b c", "rrbrr"),
])
def test_styling_nested_same_style(syntax, text, visible, colors):
    # a style within another of the same style (e.g. a color within another)
    # is given to the characters it's on, those around it keeping the other
    from psychopy.visual.textbox2.textbox2 import Styling

    names = {'r': (1, 0, 0), 'g': (0, 0.5, 0), 'b': (0, 0, 1)}  # (as named)
    got, styles = Styling(text, syntax=syntax).getVisibleTextAndStyling()
    assert got == visible
    for i, name in enumerate(colors):
        if name == '.':
            assert styles['color'][i] is None, i
        else:
            assert np.allclose(styles['color'][i][:3], names[name], atol=0.01), i


def test_styling_nested_same_tags():
    # html tags within the same tags are taken out, the text between keeping
    # their style
    from psychopy.visual.textbox2.textbox2 import Styling

    got, styles = Styling(
        "<b>a <b>b</b> c</b> d", syntax="html").getVisibleTextAndStyling()
    assert got == "a b c d"
    assert [bool(b) for b in styles['bold']] == [True] * 5 + [False] * 2


@pytest.mark.parametrize('syntax, text, visible', [
    # a pair of tags with nothing between them is markup, not text
    ("md", "a[color=red][/color]b", "ab"),
    ("md", "[color=red]a[color=blue][/color]b[/color]", "ab"),
    ("html", "a<b></b>c", "ac"),
    ("html", "a<i></i>c", "ac"),
    ("html", "<b><i></i></b>", ""),
    ("html", _span("red") + "</span>x", "x"),
    # but asterisks with nothing between them are text
    ("md", "a****b", "a****b"),
    ("md", "a**b", "a**b"),
])
def test_styling_empty_markup(syntax, text, visible):
    from psychopy.visual.textbox2.textbox2 import Styling

    got, styles = Styling(text, syntax=syntax).getVisibleTextAndStyling()
    assert got == visible


@pytest.mark.parametrize('text, visible, colors', [
    # (colors as rgba1, None for none)
    ("[color=[1,0,0] space=rgb]a[/color] b", "a b",
     [(1, .5, .5, 1), None, None]),
    ("[color=[255, 0, 0] space=rgb255]ab[/color]", "ab", [(1, 0, 0, 1)] * 2),
    ("[colour = [1,0,0,0.5] space = rgba1]a[/colour]", "a", [(1, 0, 0, .5)]),
    ("[color=red]a [color=[0,0,255] space=rgb255]b[/color] c[/color]", "a b c",
     [(1, 0, 0, 1)] * 2 + [(0, 0, 1, 1)] + [(1, 0, 0, 1)] * 2),
    ("[color=[0,0,255] space=rgb255]a [color=red]b[/color] c[/color]", "a b c",
     [(0, 0, 1, 1)] * 2 + [(1, 0, 0, 1)] + [(0, 0, 1, 1)] * 2),
])
def test_styling_list_color(text, visible, colors):
    # a color can be given in markdown as a list of values in a color space
    from psychopy.visual.textbox2.textbox2 import Styling

    styling = Styling(text, syntax="md")
    got, styles = styling.getVisibleTextAndStyling()
    assert got == visible
    for i, color in enumerate(colors):
        if color is None:
            assert styles['color'][i] is None, i
        else:
            assert np.allclose(styles['color'][i], color, atol=0.01), i
    for i in range(len(visible) + 1):
        assert styling.raw2visible(styling.visible2raw(i)) == i


@pytest.mark.parametrize('text, colorSpace, color', [
    # a list is in the color space given...
    ("[color=[255,0,0]]a[/color]", "rgb255", (1, 0, 0, 1)),
    ("[color=[1,0,0]]a[/color]", "rgb", (1, .5, .5, 1)),
    # ...unless the markup gives one
    ("[color=[255,0,0] space=rgb255]a[/color]", "rgb", (1, 0, 0, 1)),
    # names are names in any space
    ("[color=red]a[/color]", "rgb255", (1, 0, 0, 1)),
    ("<span style=\"color: red\">a</span>", "rgb255", (1, 0, 0, 1)),
    # and what can't be read is grey (e.g. as it's being typed), not an error
    ("[color=notacolor]a[/color]", "rgb", (.5, .5, .5, 1)),
    ("[color=[1,0,0]]a[/color]", None, (.5, .5, .5, 1)),
    # as is a list of the wrong length (not fully transparent, or cut short)
    ("[color=[1,0]]a[/color]", "rgb", (.5, .5, .5, 1)),
    ("[color=[1,0] space=rgb1]a[/color]", "rgb255", (.5, .5, .5, 1)),
    ("[color=[1,0,0,1,0]]a[/color]", "rgb1", (.5, .5, .5, 1)),
    ("[color=[]]a[/color]", "rgb1", (.5, .5, .5, 1)),
    # (but a level, a color and a color with opacity are read)
    ("[color=[0]]a[/color]", "rgb1", (0, 0, 0, 1)),
    ("[color=0]a[/color]", "rgb1", (0, 0, 0, 1)),
    ("[color=(0, 0, 1)]a[/color]", "rgb1", (0, 0, 1, 1)),
    ("[color=[0,0,1,0.5]]a[/color]", "rgb1", (0, 0, 1, .5)),
])
def test_styling_color_space(text, colorSpace, color):
    # colors in markup without a space are in the textbox's color space
    from psychopy.visual.textbox2.textbox2 import Styling

    syntax = "html" if text.startswith("<") else "md"
    got, styles = Styling(
        text, syntax=syntax, colorSpace=colorSpace).getVisibleTextAndStyling()
    assert got == "a"
    assert np.allclose(styles['color'][0], color, atol=0.01)


@pytest.mark.parametrize('text, pieces', [
    # the default line breaking breaks after spaces (the spaces going with
    # the word before them), or a '-' (not one followed by a space), and a
    # '\n' ends a piece
    ("", []),
    ("a", ["a"]),
    ("ab cd", ["ab ", "cd"]),
    ("ab   cd ", ["ab   ", "cd "]),
    ("well-known", ["well-", "known"]),
    ("a- b", ["a- ", "b"]),
    ("a -b", ["a ", "-", "b"]),
    ("a\n\nb\n", ["a\n", "\n", "b\n"]),
    ("a \nb", ["a \n", "b"]),
    ("-", ["-"]),
])
def test_breakable_segments(text, pieces):
    from psychopy.visual.textbox2.textbox2 import _breakableSegments
    spans = _breakableSegments(text, 'default')
    assert [text[start:end] for start, end in spans] == pieces
    # (one after another, covering the text)
    assert [start for start, _ in spans] == [0, *[end for _, end in spans]][
        :len(spans)]


def test_font_manager():
        # Create a font manager
        mgr = FontManager()
        # Check that it finds fonts which should be pre-packaged with PsychoPy in the resources folder
        assert bool(mgr.getFontNamesSimilar("Noto Sans"))
        # Check that it doesn't find fonts which aren't installed as default
        assert not bool(mgr.getFontNamesSimilar("Dancing Script"))
        # Check that it can install fonts from Google
        mgr.addGoogleFont("Hanalei")
        # Check that these fonts are found once installed
        assert bool(mgr.getFontNamesSimilar("Hanalei"))


@pytest.mark.textbox
def test_glyphs_as_designed():
    # glyphs are drawn at the size letterHeight gives (the font's em size, in
    # any units) and where the font's design puts them: the first line's
    # baseline is the font's ascender below the top of the box, and each
    # glyph's ink reaches as far above and below it as its outline does
    # (capitals, x-height, ascenders, descenders and round overshoots),
    # scaled to the em. Glyphs are hinted to the pixel grid, which moves
    # their edges by up to about a pixel.
    import freetype as ft

    win = Window((256, 256), units='pix', color='black', allowGUI=False,
                 autoLog=False)
    empty = np.asarray(win._getFrame(buffer='back'), dtype=float)[..., 0]

    def drawnEdges(char, units, letterHeight, size):
        # top and bottom edges of the character's ink, in pixels down from the
        # top of the window (an edge partly across a row placed by how much of
        # the row it covers)
        textbox = TextBox2(win, char, font="Noto Sans", units=units,
                           letterHeight=letterHeight, size=size, padding=0,
                           color='white', alignment='top left')
        textbox.draw()
        frame = np.asarray(win._getFrame(buffer='back'), dtype=float)[..., 0]
        win.flip()
        rows = (frame - empty).max(axis=1)
        rows = rows / rows.max()
        inked = np.flatnonzero(rows > 0.02)
        top, bottom = inked[0], inked[-1]
        return top + 1 - rows[top], bottom + rows[bottom], textbox

    try:
        for units, letterHeight, size, emPix in [
            ('pix', 16, (256, 256), 16),
            ('pix', 24, (256, 256), 24),
            ('pix', 32.5, (256, 256), 32.5),
            ('pix', 48, (256, 256), 48),
            ('pix', 100, (256, 256), 100),
            ('height', 0.125, (1, 1), 32),
            ('norm', 0.25, (2, 2), 32),
        ]:
            # the bottom of an 'H' is the baseline (hinting keeps it there),
            # which is the ascender below the top of the box (which is the
            # top of the window), and that's the font's (rounded to a pixel)
            _, baseline, textbox = drawnEdges('H', units, letterHeight, size)
            glFont = textbox.glFont
            assert glFont.size == pytest.approx(emPix), units
            face = ft.Face(str(glFont.filename))
            assert baseline == pytest.approx(glFont.ascender, abs=0.5), units
            assert glFont.ascender == pytest.approx(
                face.ascender / face.units_per_EM * emPix, abs=1), units
            for char in "Hxdpog":
                top, bottom, _ = drawnEdges(char, units, letterHeight, size)
                face.load_char(char, ft.FT_LOAD_NO_SCALE)
                design = face.glyph.outline.get_bbox()
                yMax = design.yMax / face.units_per_EM * emPix
                yMin = design.yMin / face.units_per_EM * emPix
                label = (units, letterHeight, char)
                assert baseline - top == pytest.approx(yMax, abs=1.5), label
                assert baseline - bottom == pytest.approx(yMin, abs=1.5), label
    finally:
        win.close()


@pytest.mark.uax14
class Test_uax14_textbox(Test_textbox):
    """Runs the same tests as for Test_textbox, but with the textbox set to uax14 line breaking"""
    def setup_method(self):
        Test_textbox.setup_method(self)
        self.textbox._lineBreaking = 'uax14'
