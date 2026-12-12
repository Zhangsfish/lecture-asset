import XCTest

/// Release UI captures on a fresh simulator, exclusively with fictional fixtures.
/// No sharing completion, save confirmation, or destructive action is performed.
final class S05ChineseStoreScreenshotsUITests: XCTestCase {
    @MainActor
    func testChineseStoreScreensOnFictionalSlides() {
        captureChinese(preview: false)
    }

    @MainActor
    func testChineseReleasePreview() {
        captureChinese(preview: true)
    }

    @MainActor
    private func captureChinese(preview: Bool) {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"]
        app.launch()
        if !preview && app.buttons["tutorial-skip"].waitForExistence(timeout: 15) {
            app.buttons["tutorial-skip"].tap()
        }
        if !preview {
            Thread.sleep(forTimeInterval: 2)
            keep(app, "setup")
        }
        let allow = app.buttons["permission-allow"]
        if !preview && allow.waitForExistence(timeout: 10) {
            allow.tap()
            Thread.sleep(forTimeInterval: 2)
            keep(app, "permission-prompt")
            let predicate = NSPredicate(format:
                "(label CONTAINS[c] %@ OR label CONTAINS[c] %@) AND identifier != %@", "完全访问", "所有照片", "permission-allow")
            let appFull = app.buttons.matching(predicate).firstMatch
            let systemFull = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons.matching(predicate).firstMatch
            // On current runtimes Photos permission can be hosted in the App,
            // rather than as a SpringBoard Alert. Search actual button labels.
            if appFull.waitForExistence(timeout: 10) {
                appFull.tap()
            } else {
                XCTAssertTrue(systemFull.waitForExistence(timeout: 15))
                systemFull.tap()
            }
        }
        app.selectStoreFixturePages()
        keep(app, "selection")
        app.storeTarget("selection-confirm").tap()
        let process = app.storeTarget("processing-start")
        Thread.sleep(forTimeInterval: 1)
        keep(app, "review")
        process.tap()
        let start = app.storeTarget("archive-start", timeout: 120)
        if !preview { keep(app, "prepared") }
        start.tap()
        if !preview {
            XCTAssertTrue(app.staticTexts["archive-phase"].waitForExistence(timeout: 30))
            keep(app, "building")
        }
        app.requireStoreReady(zipLabel: "分享 AI 资料包（ZIP）")
        keep(app, "ready")
        app.openStorePDF(label: "查看 PDF", done: "完成")
        keep(app, "pdf")
        app.buttons["完成"].tap()
        XCTAssertTrue(app.buttons["export-share-zip"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["export-delete-sources"].exists)
    }

    @MainActor
    private func keep(_ app: XCUIApplication, _ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "store-zh-hans-\(name)"
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
