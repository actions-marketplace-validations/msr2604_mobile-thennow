# Hello (iOS)

The same small made-up café as [the Android one](../hello), for iOS, in SwiftUI with no
libraries. A pull request that changes a file here gets a real thennow comment, recorded
on GitHub's Mac machine (`.github/workflows/try-action.yml`).

Try it yourself: change the "Place order" button in `Hello/OrderView.swift`, open a pull
request, and watch the comment show the order screen before and after.

The Xcode project is made from `project.yml` with [XcodeGen](https://github.com/yonaskolb/XcodeGen):
run `xcodegen` here after adding or removing a file.
