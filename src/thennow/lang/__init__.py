"""Reading an app's code into a `CodeGraph`, by how its screens are built."""

from pathlib import Path

from mobile_screen_graph import Framework, Platform, SetupError

from thennow.graph import CodeGraph
from thennow.lang import dart, java, js, kotlin, objc, swift

_KOTLIN = {Framework.NATIVE_COMPOSE, Framework.NATIVE_VIEWS, Framework.COMPOSE_MULTIPLATFORM}
_SWIFT = {Framework.SWIFTUI, Framework.UIKIT}


def code_exts(framework: Framework, platform: Platform) -> tuple[str, ...]:
    """The file endings of the code this framework's screens are written in."""
    if framework is Framework.REACT_NATIVE:
        return js.EXTS
    if framework is Framework.FLUTTER:
        return dart.EXTS
    if framework in _KOTLIN or (framework is Framework.NATIVE and platform is Platform.ANDROID):
        return kotlin.EXTS + java.EXTS
    if framework in _SWIFT or framework is Framework.NATIVE:
        return swift.EXTS + objc.EXTS
    raise SetupError(f"thennow cannot read {framework.value} apps yet")


def build(root: Path, framework: Framework, platform: Platform) -> CodeGraph:
    """The code under `root` as a graph of declarations and uses."""
    graph = CodeGraph()
    exts = code_exts(framework, platform)
    if exts == js.EXTS:
        js.read(root, graph, platform.value)
    elif exts == dart.EXTS:
        dart.read(root, graph)
    elif kotlin.EXTS[0] in exts:
        kotlin.read(root, graph)
    else:
        swift.read(root, graph)
    return graph
