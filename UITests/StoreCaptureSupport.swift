import XCTest

/// Real UI actions only. The same system permission helper is used as in the native permission matrix.
@MainActor
extension XCUIApplication {
    private func storeElement(_ identifier: String) -> XCUIElement {
        descendants(matching: .any).matching(identifier: identifier).firstMatch
    }

    private func requireHittable(_ element: XCUIElement, timeout: TimeInterval) {
        XCTAssertTrue(element.waitForExistence(timeout: timeout))
        // Navigation transitions and sheet dismissal can outlive element existence.
        let deadline = Date().addingTimeInterval(10)
        while !element.isHittable && Date() < deadline { Thread.sleep(forTimeInterval: 0.25) }
        XCTAssertTrue(element.isHittable)
    }

    func storeTarget(_ identifier: String, timeout: TimeInterval = 30) -> XCUIElement {
        let target = storeElement(identifier)
        requireHittable(target, timeout: timeout)
        return target
    }

    func selectStoreFixturePages() {
        let grid = storeElement("photo-grid")
        XCTAssertTrue(grid.waitForExistence(timeout: 45))
        XCTAssertTrue(storeElement("photo-cell-0").waitForExistence(timeout: 30))
        var scrolled = false
        for index in 0..<12 {
            // UICollectionViewCell can surface as a button with VoiceOver traits.
            let cell = storeElement("photo-cell-\(index)")
            if !cell.exists || !cell.isHittable {
                grid.swipeUp(velocity: .slow)
                scrolled = true
            }
            requireHittable(cell, timeout: 10)
            cell.tap()
        }
        if scrolled { grid.swipeDown() }
        Thread.sleep(forTimeInterval: 1)
    }

    func requireStoreReady(zipLabel: String) {
        let zip = storeTarget("export-share-zip", timeout: 180)
        XCTAssertEqual(zip.label, zipLabel)
        XCTAssertTrue(storeElement("export-discard-work").waitForExistence(timeout: 10))
        XCTAssertFalse(storeElement("export-delete-sources").exists)
        Thread.sleep(forTimeInterval: 1)
    }

    func openStorePDF(label: String, done: String) {
        let view = buttons[label]
        if view.exists && !view.isHittable { scrollViews.firstMatch.swipeUp(velocity: .slow) }
        requireHittable(view, timeout: 30)
        view.tap()
        requireHittable(buttons[done], timeout: 30)
        Thread.sleep(forTimeInterval: 3)
    }
}
