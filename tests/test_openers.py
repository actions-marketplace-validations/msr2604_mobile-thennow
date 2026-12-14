"""Which screens open a picked screen: the explorer's way in, for every toolkit."""

from pathlib import Path

from mobile_screen_graph import SourceMap

from conftest import Write, change
from thennow import finder
from thennow.finder import find
from thennow.graph import CodeGraph, Decl
from thennow.report import Pick, Report
from thennow.surfaces import SCREEN, Surface, Surfaces

# React Native opens screens by route name: the reader's paths say who opens what.
RN = {
    "package.json": '{"name": "x", "dependencies": {"react-native": "0.76.0", '
                    '"@react-navigation/native-stack": "7.0.0"}}\n',
    "index.js": "import {AppRegistry} from 'react-native'\n"
                "import App from './src/App'\n"
                "AppRegistry.registerComponent('x', () => App)\n",
    "src/App.tsx": """\
import {NavigationContainer} from '@react-navigation/native'
import {createNativeStackNavigator} from '@react-navigation/native-stack'
import {HomeScreen} from './screens/Home'
import {ProfileScreen} from './screens/Profile'
import {SettingsScreen} from './screens/Settings'
import {AboutScreen} from './screens/About'
import {HelpScreen} from './screens/Help'

const Stack = createNativeStackNavigator()

export default function App() {
  return (
    <NavigationContainer>
      <Stack.Navigator>
        <Stack.Screen name="Home" component={HomeScreen} />
        <Stack.Screen name="Profile" component={ProfileScreen} />
        <Stack.Screen name="Settings" component={SettingsScreen} />
        <Stack.Screen name="About" component={AboutScreen} />
        <Stack.Screen name="Help" component={HelpScreen} />
      </Stack.Navigator>
    </NavigationContainer>
  )
}
""",
    "src/hooks/useLinks.ts": """\
import {useNavigation} from '@react-navigation/native'

export function useLinks() {
  const navigation = useNavigation()
  return (to: string) => navigation.navigate('Profile')
}
""",
    "src/screens/Home.tsx": """\
import {useNavigation} from '@react-navigation/native'
import {useLinks} from '../hooks/useLinks'

export function HomeScreen() {
  const navigation = useNavigation()
  useLinks()
  return (
    <>
      <Button title="Me" onPress={() => navigation.navigate('Profile')} />
      <Button title="Settings" onPress={() => navigation.navigate('Settings')} />
      <Button title="About" onPress={() => navigation.navigate('About')} />
      <Button title="Help" onPress={() => navigation.navigate('Help')} />
    </>
  )
}
""",
    "src/screens/Profile.tsx": """\
import {Text} from 'react-native'

export function ProfileScreen() {
  return <Text>Profile</Text>
}
""",
    **{f"src/screens/{name}.tsx": f"""\
import {{Text}} from 'react-native'
import {{useLinks}} from '../hooks/useLinks'

export function {name}Screen() {{
  useLinks()
  return <Text>{name}</Text>
}}
""" for name in ("Settings", "About", "Help")},
}


def test_a_route_name_call_opens_the_screen_and_a_shared_hook_does_not(app: Write) -> None:
    root = app(RN)
    report = find(root, [change(root, "src/screens/Profile.tsx", "<Text>Profile")],
                  "android", "react-native")
    assert [p.name for p in report.picks] == ["Profile"]
    # every screen runs useLinks, which can open Profile: that is no way in
    assert report.picks[0].openers == ["Home"]


# Flutter opens screens by naming their type, often behind the app's own route helper.
_SCREEN = """\
import 'package:flutter/material.dart';
{imports}
class {name} extends StatelessWidget {{
  const {name}({{super.key}});
  static Route<void> buildRoute() => buildScreenRoute(screen: const {name}());
  @override
  Widget build(BuildContext context) => {body};
}}
"""


def _dart(name: str, body: str = "const Text('x')", imports: str = "") -> str:
    return _SCREEN.format(name=name, body=body, imports=imports)


FLUTTER = {
    "pubspec.yaml": "name: shop\ndependencies:\n  flutter:\n    sdk: flutter\n",
    "lib/main.dart": "import 'package:flutter/material.dart';\n"
                     "import 'screens/home.dart';\n"
                     "void main() => runApp(const MaterialApp(home: HomeScreen()));\n",
    "lib/route.dart": "import 'package:flutter/material.dart';\n"
                      "Route<void> buildScreenRoute({required Widget screen}) =>\n"
                      "    MaterialPageRoute(builder: (_) => screen);\n",
    "lib/screens/home.dart": _dart(
        "HomeScreen", "const _List()",
        "import 'list.dart';\n") + """
class _List extends StatefulWidget {
  const _List();
  @override
  State<_List> createState() => _ListState();
}

class _ListState extends State<_List> {
  @override
  Widget build(BuildContext context) => TextButton(
      onPressed: () => Navigator.of(context).push(ListScreen.buildRoute()),
      child: const Text('All'));
}
""",
    "lib/screens/list.dart": _dart(
        "ListScreen", "TextButton(onPressed: () => Navigator.of(context)"
        ".push(DetailScreen.buildRoute()), child: const Text('One'))",
        "import 'detail.dart';\n"),
    "lib/screens/detail.dart": _dart("DetailScreen"),
    # a link handler names every screen: going through it says nothing about the way in
    "lib/links.dart": "import 'package:flutter/material.dart';\n"
                      "import 'screens/home.dart';\nimport 'screens/list.dart';\n"
                      "import 'screens/detail.dart';\nimport 'screens/a.dart';\n"
                      "class Links {\n"
                      "  Route<void> open(String to) => switch (to) {\n"
                      "    'h' => HomeScreen.buildRoute(), 'l' => ListScreen.buildRoute(),\n"
                      "    'd' => DetailScreen.buildRoute(), _ => AScreen.buildRoute() };\n"
                      "}\n",
    "lib/screens/a.dart": _dart("AScreen", "TextButton(onPressed: () => Links().open('d'), "
                                "child: const Text('go'))", "import '../links.dart';\n"),
}


def _openers(root: Path, rel: str, needle: str, framework: str) -> dict[str, list[str]]:
    report = find(root, [change(root, rel, needle)], "android", framework)
    return {p.name: p.openers for p in report.picks}


def test_a_screen_named_on_the_way_to_a_push_opens_it(app: Write) -> None:
    root = app(FLUTTER)
    found = _openers(root, "lib/screens/detail.dart", "const Text('x')", "flutter")
    assert found["DetailScreen"] == ["ListScreen"]          # not AScreen, through Links


def test_a_private_part_taken_for_a_screen_leads_to_the_screen_it_is_in() -> None:
    graph, found = CodeGraph(), Surfaces()
    decls = {}
    for n, (name, private) in enumerate((("Home", False), ("_Row", True), ("List", False))):
        decl = Decl(f"{name}.dart", name, 1, 1, 9, private=private, ui=True, type=True)
        graph.add(decl)
        decls[name] = decl
        found.whole[decl] = [Surface(name, SCREEN, decl.file, n + 1)]
    graph.seal()
    graph.link(decls["_Row"], 2, decls["List"])       # the row pushes List
    graph.link(decls["Home"], 2, decls["_Row"])       # Home shows the row
    report = Report("", "", "android", "flutter")
    report.picks = [Pick("List", SCREEN, "direct", 0, "in", "List.dart", 1, ["List"], ["List"])]
    finder._openers(report, SourceMap("app", "android", ".", "", "", [], []), graph, found)
    assert report.picks[0].openers == ["Home"]
