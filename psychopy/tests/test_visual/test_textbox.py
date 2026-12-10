from pathlib import Path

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
        cases = [
            ("go antidisestablishmentarianism", "antidisestablish"),
            ("first line\ngo antidisestablishmentarianism", "antidisestablish"),
            ("anti-disestablishmentarianism", "disestablishmen"),
        ]
        for text, lineStart in cases:
            textbox = TextBox2(self.win, text, **args)
            textbox._layout()
            lines = []
            for n in textbox._lineLenChars:
                lines.append(text[sum(map(len, lines)):][:n])
            assert lineStart in lines, (text, lines)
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
        # it aren't seen, so need no room ("a very long word" is 100 px wide,
        # and with the space after it 103)
        text = "a very long word and more"
        args = dict(font="Noto Sans", units='pix', padding=0, letterHeight=13)
        textbox = TextBox2(self.win, text, size=(100, 200),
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
        # caret at the end goes after the last letter (right edge)
        textbox.caret.index = len(text)
        assert textbox.caret.vertices[0][0] == pytest.approx(glyphs[len(text) - 1][2][0])
        # at the start of the second line, before its first letter (left edge)
        textbox.caret.index = firstLine
        assert textbox.caret.row == 1
        assert textbox.caret.vertices[0][0] == pytest.approx(glyphs[firstLine][1][0])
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
        font = TextBox2(self.win, text, **args).glFont
        penX = np.cumsum([0] + [font[c].advance[0] for c in text[:-1]])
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
