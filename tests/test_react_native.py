"""A small React Native app with platform files."""

from pathlib import Path

from conftest import Write, change
from thennow.finder import find
from thennow.report import PrClass

FILES = {
    "package.json": '{"name": "x", "dependencies": {"react-native": "0.76.0", '
                    '"@react-navigation/native-stack": "7.0.0"}}\n',
    "index.js": """\
import {AppRegistry} from 'react-native'
import App from './src/App'
AppRegistry.registerComponent('x', () => App)
""",
    "src/App.tsx": """\
import {NavigationContainer} from '@react-navigation/native'
import {createNativeStackNavigator} from '@react-navigation/native-stack'
import {HomeScreen} from './screens/Home'
import {ProfileScreen} from './screens/Profile'

const Stack = createNativeStackNavigator()

export default function App() {
  return (
    <NavigationContainer>
      <Stack.Navigator>
        <Stack.Screen name="Home" component={HomeScreen} />
        <Stack.Screen name="Profile" component={ProfileScreen} />
      </Stack.Navigator>
    </NavigationContainer>
  )
}
""",
    "src/screens/Home.tsx": """\
import {Button} from '../components/Button'

export function HomeScreen() {
  return <Button label="Open" />
}
""",
    "src/screens/Profile.tsx": """\
import {Text} from 'react-native'

export function ProfileScreen() {
  return <Text>Profile</Text>
}
""",
    "src/components/Button.ios.tsx": """\
export function Button({label}: {label: string}) {
  return <Pressable><Text>{label}</Text></Pressable>
}
""",
    "src/components/Button.android.tsx": """\
export function Button({label}: {label: string}) {
  return <TouchableNativeFeedback><Text>{label}</Text></TouchableNativeFeedback>
}
""",
}


def _find(root: Path, platform: str, rel: str, needle: str) -> tuple[PrClass, list[str]]:
    report = find(root, [change(root, rel, needle)], platform, "react-native")
    return report.pr_class, [p.name for p in report.picks]


def test_screen_change_is_direct(app: Write) -> None:
    root = app(FILES)
    assert _find(root, "ios", "src/screens/Profile.tsx", "<Text>Profile") == \
        (PrClass.DIRECT, ["Profile"])


def test_component_reaches_the_screen_that_imports_it(app: Write) -> None:
    root = app(FILES)
    assert _find(root, "ios", "src/components/Button.ios.tsx", "<Pressable>") == \
        (PrClass.SHARED, ["Home"])


def test_other_platform_file_does_not_run(app: Write) -> None:
    root = app(FILES)
    cls, picks = _find(root, "ios", "src/components/Button.android.tsx", "TouchableNative")
    assert picks == []
    assert cls is PrClass.NONE
