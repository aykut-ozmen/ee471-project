# Build the executable with:  pyinstaller PowerFlowIQ.spec
# The result is dist/PowerFlowIQ.exe (one file, no console window).
#
# GitHub refuses files over 100 MB. PyInstaller also packs parts of Qt and scipy that this program
# never uses, so they are left out here.

# Python modules that are not used
EXCLUDES = ["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf",
            "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
            "scipy.stats", "scipy.optimize", "scipy.signal", "scipy.interpolate", "scipy.integrate", "scipy.ndimage",
            "scipy.io", "scipy.odr", "pandas.tests", "matplotlib.tests",
            "IPython", "pytest", "pyarrow", "lxml", "sqlalchemy"]   # openpyxl is needed for Excel cases

# matplotlib loads these only when a plot is saved as PDF or SVG, so PyInstaller doesn't find them
HIDDEN = ["matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg"]

# Libraries that come along with Qt plugins, by part of their file name (Windows and Linux names)
UNUSED_FILES = ["qt6quick", "qt6qml", "qt6pdf", "qt6virtualkeyboard", "qt6network", "qt6opengl", "opengl32sw",
                "platforminputcontexts", "qtvirtualkeyboard", "qpdf", "/translations/", "libgtk-3", "platformthemes",
                "networkinformation", "/tls/", "_avif", "libavif", "sample_data"]


def used(entry):
    name = "/" + entry[0].replace("\\", "/").lower()
    return not any(part in name for part in UNUSED_FILES)


# The User's Manual (F1) and its pictures, read at run time from the manual folder
DATAS = [("manual", "manual")]

a = Analysis(["main.py"], excludes=EXCLUDES, hiddenimports=HIDDEN, datas=DATAS)
a.binaries = [entry for entry in a.binaries if used(entry)]
a.datas = [entry for entry in a.datas if used(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="PowerFlowIQ", console=False, upx=False)
