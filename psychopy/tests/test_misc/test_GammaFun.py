from psychopy.monitors import calibTools
import numpy

yy=[0,0.2,0.4,0.8,1.0]
minLum=2.0
maxLum=100.0
gamma=2.2

xxTest=numpy.array([ 0.,          0.48115651,  0.65935329,  0.90354543,  1.        ])
def test_GammaInverse_Eq1():
    xx= calibTools.gammaInvFun(yy, minLum, maxLum, gamma, b=0, eq=1)
    assert numpy.allclose(xx,xxTest,0.0001)
def test_GammaInverse_Eq4():
    xx= calibTools.gammaInvFun(yy, minLum, maxLum, gamma, b=0, eq=4)
    assert numpy.allclose(xx,xxTest,0.0001)

def test_GammaFun_Eq4_infers_a():
    # with a omitted, a is chosen so that x=0 gives minLum: a + b**gamma = minLum
    b, k = 0.5, 3.0
    yy = calibTools.gammaFun([0, 0.5, 1.0], minLum, maxLum, gamma,
                             eq=4, b=b, k=k)
    a = minLum - b**gamma
    assert numpy.allclose(yy[0], minLum)
    assert numpy.allclose(yy, [a + (b + k*x)**gamma for x in (0, 0.5, 1.0)])

def test_GammaFun_Eq4_roundtrip():
    # gammaInvFun (on luminance scaled to 0:1) inverts gammaFun when a is inferred
    b = 0.5
    k = (maxLum - (minLum - b**gamma))**(1/gamma) - b
    xx = numpy.linspace(0, 1, 5)
    yy = calibTools.gammaFun(xx, minLum, maxLum, gamma, eq=4, b=b, k=k)
    yyNorm = (yy - minLum) / (maxLum - minLum)
    xxInv = calibTools.gammaInvFun(yyNorm, minLum, maxLum, gamma, eq=4, b=b)
    assert numpy.allclose(xxInv, xx)
