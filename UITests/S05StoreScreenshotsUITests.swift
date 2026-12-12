import XCTest

/// Release UI captures on a fresh simulator, exclusively with fictional fixtures.
/// No sharing completion, save confirmation, or destructive action is performed.
final class S05StoreScreenshotsUITests: XCTestCase {
    @MainActor
    func testEnglishStoreScreensOnFictionalSlides() {
        captureEnglish(preview: false)
    }

    @MainActor
    func testEnglishReleasePreview() {
        captureEnglish(preview: true)
    }

    @MainActor
    private func captureEnglish(preview: Bool) {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US"]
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
                "(label CONTAINS[c] %@ OR label CONTAINS[c] %@) AND identifier != %@", "Full Access", "All Photos", "permission-allow")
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
        app.requireStoreReady(zipLabel: "Share AI ZIP")
        keep(app, "ready")
        captureShareAndCancel(app)
        app.openStorePDF(label: "View PDF", done: "Done")
        keep(app, "pdf")
        app.buttons["Done"].tap()
        XCTAssertTrue(app.buttons["export-share-zip"].waitForExistence(timeout: 15))
        XCTAssertFalse(app.buttons["export-delete-sources"].exists)
    }

    @MainActor
    private func captureShareAndCancel(_ app: XCUIApplication) {
        app.buttons["export-share-zip"].tap()
        // A remote activity controller can take much longer than the original
        // three-second sleep. Never tap a share target or the underlying PDF.
        let close = app.buttons.matching(NSPredicate(
            format: "identifier == %@ OR label == %@ OR label == %@",
            "header.closeButton", "Close", "Cancel"
        )).firstMatch
        XCTAssertTrue(close.waitForExistence(timeout: 60))
        XCTAssertFalse(app.staticTexts["export-error"].exists)
        keep(app, "share")
        close.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 30))
        _ = app.storeTarget("export-share-zip")
        XCTAssertFalse(app.buttons["export-delete-sources"].exists)
    }

    @MainActor
    func testSourceDeletionConfirmationCancelOnly() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US"]
        app.launch()
        let delete = app.buttons["export-delete-sources"]
        XCTAssertTrue(delete.waitForExistence(timeout: 30))
        delete.tap()
        XCTAssertTrue(app.buttons["Continue to Photos deletion confirmation"].waitForExistence(timeout: 20))
        keep(app, "delete-confirmation")
        // Do not proceed into PhotoKit: capture the genuine App safety dialog only.
        if app.buttons["Cancel"].exists {
            app.buttons["Cancel"].tap()
        } else {
            // Current compact popover dismisses outside; same safe pattern as
            // the accepted localization confirmation tests. Never tap Continue.
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.98)).tap()
        }
        XCTAssertTrue(delete.exists)
        app.terminate()
        app.launch()
        XCTAssertTrue(app.buttons["export-delete-sources"].waitForExistence(timeout: 30))
    }

    @MainActor
    private func keep(_ app: XCUIApplication, _ name: String) {
        let attachment = XCTAttachment(screenshot: name == "share" ? XCUIScreen.main.screenshot() : app.screenshot())
        attachment.name = "store-en-\(name)"
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
