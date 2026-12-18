"""Older code: Java on Android, Objective-C and Interface Builder files on iOS."""

from pathlib import Path

from conftest import Write, change
from thennow import boards
from thennow.finder import find
from thennow.gitio import FileChange
from thennow.report import PrClass

JAVA = {
    "app/build.gradle": "android {}\n",
    "app/src/main/AndroidManifest.xml": """\
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.acme">
    <application>
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
        <activity android:name=".SettingsActivity" />
    </application>
</manifest>
""",
    "app/src/main/java/com/acme/MainActivity.java": """\
package com.acme;

import android.app.Activity;
import android.content.Intent;

public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setTitle("Home");
        startActivity(new Intent(this, SettingsActivity.class));
    }
}
""",
    "app/src/main/java/com/acme/SettingsActivity.java": """\
package com.acme;

import android.app.Activity;
import com.acme.text.Labels;

public class SettingsActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setTitle(Labels.version());
    }
}
""",
    "app/src/main/java/com/acme/text/Labels.java": """\
package com.acme.text;

public final class Labels {
    public static String version() {
        return "Version 1";
    }
}
""",
    "app/src/main/java/com/acme/text/Dates.kt": """\
package com.acme.text

fun today(): String = Labels.version() + " today"
""",
}


def _java(root: Path, rel: str, needle: str) -> tuple[PrClass, list[str], list[str]]:
    report = find(root, [change(root, rel, needle)], "android", "native-views")
    return report.pr_class, [p.name for p in report.picks], report.unjudged


def test_a_java_screen_is_found_like_a_kotlin_one(app: Write) -> None:
    root = app(JAVA)
    cls, picks, unjudged = _java(root, "app/src/main/java/com/acme/SettingsActivity.java",
                                 "setTitle")
    assert (cls, picks, unjudged) == (PrClass.DIRECT, ["SettingsActivity"], [])


def test_java_code_a_screen_uses_leads_to_that_screen(app: Write) -> None:
    root = app(JAVA)
    cls, picks, unjudged = _java(root, "app/src/main/java/com/acme/text/Labels.java",
                                 "Version 1")
    assert (cls, picks, unjudged) == (PrClass.SHARED, ["SettingsActivity"], [])


OBJC = {
    "App.xcodeproj/project.pbxproj": "// project\n",
    "App/AppDelegate.swift": """\
import UIKit

@main
class AppDelegate: UIResponder, UIApplicationDelegate {
  var window: UIWindow?
  func application(_ application: UIApplication) -> Bool {
    window?.rootViewController = UINavigationController(rootViewController: HomeViewController())
    return true
  }
}
""",
    "App/HomeViewController.swift": """\
import UIKit

class HomeViewController: UIViewController {
  func open() {
    navigationController?.pushViewController(SettingsViewController(), animated: true)
  }
}
""",
    "App/SettingsViewController.h": """\
#import <UIKit/UIKit.h>

@interface SettingsViewController : UIViewController
@property (nonatomic, copy) NSString *footer;
@end
""",
    "App/SettingsViewController.m": """\
#import "SettingsViewController.h"
#import "VersionLabel.h"

@implementation SettingsViewController

- (void)viewDidLoad {
  [super viewDidLoad];
  self.title = @"Settings";
  [self.view addSubview:[VersionLabel new]];
}

@end
""",
    "App/SettingsViewController+Table.m": """\
#import "SettingsViewController.h"

@implementation SettingsViewController (Table)

- (NSInteger)rows {
  return 3;
}

@end
""",
    "App/VersionLabel.h": """\
#import <UIKit/UIKit.h>

@interface VersionLabel : UILabel
@end
""",
    "App/VersionLabel.m": """\
#import "VersionLabel.h"

@implementation VersionLabel

- (instancetype)init {
  self = [super init];
  self.text = @"Version 1";
  return self;
}

@end
""",
    "App/Main.storyboard": """\
<?xml version="1.0" encoding="UTF-8"?>
<document type="com.apple.InterfaceBuilder3.CocoaTouch.Storyboard.XIB">
    <scenes>
        <scene sceneID="one">
            <objects>
                <viewController id="a" customClass="HomeViewController" sceneMemberID="vc">
                    <view key="view" id="b">
                        <color key="backgroundColor" systemColor="systemBackgroundColor"/>
                    </view>
                </viewController>
            </objects>
        </scene>
        <scene sceneID="two">
            <objects>
                <tableViewController id="c" customClass="SettingsViewController">
                    <tableView key="view" id="d">
                        <tableViewCell id="e" customClass="VersionCell">
                            <label text="Version" id="f"/>
                        </tableViewCell>
                    </tableView>
                </tableViewController>
            </objects>
        </scene>
    </scenes>
</document>
""",
}


def _objc(root: Path, rel: str, needle: str) -> tuple[PrClass, list[str], list[str]]:
    report = find(root, [change(root, rel, needle)], "ios", "uikit")
    return report.pr_class, [p.name for p in report.picks], report.unjudged


def test_an_objective_c_screen_is_found_from_its_implementation(app: Write) -> None:
    root = app(OBJC)
    cls, picks, unjudged = _objc(root, "App/SettingsViewController.m", "self.title")
    assert (picks, unjudged) == (["SettingsViewController"], [])
    assert cls in (PrClass.DIRECT, PrClass.SHARED)


def test_a_category_in_its_own_file_leads_to_its_class(app: Write) -> None:
    root = app(OBJC)
    _, picks, unjudged = _objc(root, "App/SettingsViewController+Table.m", "return 3")
    assert (picks, unjudged) == (["SettingsViewController"], [])


def test_an_objective_c_view_leads_to_the_screen_that_shows_it(app: Write) -> None:
    root = app(OBJC)
    _, picks, unjudged = _objc(root, "App/VersionLabel.m", "Version 1")
    assert (picks, unjudged) == (["SettingsViewController"], [])


def test_a_changed_header_import_is_read_by_claude_not_waved_through(app: Write) -> None:
    root = app(OBJC)
    swap = FileChange("App/SettingsViewController.m", "M", [2], ['#import "OldLabel.h"'],
                      ['#import "VersionLabel.h"'])
    report = find(root, [swap], "ios", "uikit")
    assert [s["why"] for s in report.skipped] == [
        "an import changed that cannot be followed by name"]


def test_a_storyboard_line_belongs_to_its_scene_and_the_cell_it_is_in() -> None:
    board = OBJC["App/Main.storyboard"]
    rows = board.split("\n")
    colour = next(n for n, row in enumerate(rows, 1) if "backgroundColor" in row)
    label = next(n for n, row in enumerate(rows, 1) if 'text="Version"' in row)
    assert boards.named(board, [colour]) == ["HomeViewController"]
    assert boards.named(board, [label]) == ["SettingsViewController", "VersionCell"]
    assert boards.named(board, []) == ["HomeViewController", "SettingsViewController",
                                       "VersionCell"]


def test_a_changed_storyboard_names_the_screen_it_lays_out(app: Write) -> None:
    root = app(OBJC)
    cls, picks, _ = _objc(root, "App/Main.storyboard", 'text="Version"')
    assert picks == ["SettingsViewController"]
    assert cls in (PrClass.DIRECT, PrClass.SHARED)
    report = find(root, [change(root, "App/Main.storyboard", 'text="Version"')], "ios", "uikit")
    assert "Main.storyboard lays out SettingsViewController" in report.notes
