import XCTest

/// Release UI captures on a fresh simulator, exclusively with fictional fixtures.
/// No sharing completion, save confirmation, or destructive action is performed.
final class S05ChineseStoreScreenshotsUITests: AppReviewPermissionUIBase {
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
        let app = launchGate(true)
        if !preview { keep(app, "setup") }
        let dialog = prompt(app)
        if !preview { keep(app, "permission-prompt") }
        fullChoice(dialog).tap()
        XCTAssertTrue(app.collectionViews["photo-grid"].waitForExistence(timeout: 45))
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
