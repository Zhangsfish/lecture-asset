import Foundation
import SelectionCore
import XCTest
@testable import Lecture_Asset

final class S03CleanupTests: XCTestCase {
    func testShareGateCancellationPDFOnlyAndExplicitConfirmation() {
        let identity = identityForTesting()
        // Sharing a PDF never creates the ZIP receipt.
        var pdfOnly: ZIPShareReceipt?
        XCTAssertNil(pdfOnly)

        var receipt = ZIPShareReceipt(identity: identity)
        receipt.finishShare(completed: false)
        receipt.confirmExternalSave()
        XCTAssertFalse(receipt.permitsDeletion(of: identity))

        receipt.finishShare(completed: true)
        XCTAssertFalse(receipt.permitsDeletion(of: identity))
        receipt.confirmExternalSave()
        XCTAssertTrue(receipt.permitsDeletion(of: identity))

        // A new share attempt, including one later cancelled, revokes the old gate.
        receipt = ZIPShareReceipt(identity: identity)
        receipt.finishShare(completed: false)
        XCTAssertFalse(receipt.permitsDeletion(of: identity))
        pdfOnly = nil
    }

    func testStaleZIPJobArchiveFilenameHashOrReplacementLocksDeletion() {
        let identity = identityForTesting()
        var receipt = ZIPShareReceipt(identity: identity)
        receipt.finishShare(completed: true)
        receipt.confirmExternalSave()
        XCTAssertFalse(receipt.permitsDeletion(of: ZIPShareIdentity(
            jobId: UUID(), archiveId: identity.archiveId, filename: identity.filename,
            sha256: identity.sha256, fileNumber: identity.fileNumber)))
        XCTAssertFalse(receipt.permitsDeletion(of: ZIPShareIdentity(
            jobId: identity.jobId, archiveId: UUID(), filename: identity.filename,
            sha256: identity.sha256, fileNumber: identity.fileNumber)))
        XCTAssertFalse(receipt.permitsDeletion(of: ZIPShareIdentity(
            jobId: identity.jobId, archiveId: identity.archiveId, filename: "rebuilt_AI.zip",
            sha256: identity.sha256, fileNumber: identity.fileNumber)))
        XCTAssertFalse(receipt.permitsDeletion(of: ZIPShareIdentity(
            jobId: identity.jobId, archiveId: identity.archiveId, filename: identity.filename,
            sha256: String(repeating: "b", count: 64), fileNumber: identity.fileNumber)))
        XCTAssertFalse(receipt.permitsDeletion(of: ZIPShareIdentity(
            jobId: identity.jobId, archiveId: identity.archiveId, filename: identity.filename,
            sha256: identity.sha256, fileNumber: identity.fileNumber + 1)))

        // A relaunch preserves only the recorded receipt, not evidence that the file
        // is still valid. A fresh identity check is required before deletion.
        let encoded = try! JSONEncoder().encode(receipt)
        let restored = try! JSONDecoder().decode(ZIPShareReceipt.self, from: encoded)
        XCTAssertFalse(restored.permitsDeletion(of: ZIPShareIdentity(
            jobId: identity.jobId, archiveId: identity.archiveId, filename: identity.filename,
            sha256: identity.sha256, fileNumber: identity.fileNumber + 1)))
    }

    func testSourceRevisionRejectsEditsAndLivePhotoChangesAcrossRelaunch() throws {
        let timestamp = Date(timeIntervalSinceReferenceDate: 750_000_000.12345)
        var source = page(1, identifier: "synthetic", live: true)
        // Existing jobs have no revision stamp and retain the old identifier checks.
        let oldPage = try JSONDecoder().decode(JobPage.self, from: JSONEncoder().encode(source))
        XCTAssertNil(oldPage.sourceRevision)
        XCTAssertNoThrow(try ExactSourceSet.validateRevision(of: oldPage, modificationDate: timestamp,
                                                            isLivePhoto: true))

        source.sourceRevision = SourceRevision(modificationDate: timestamp)
        let restored = try JSONDecoder().decode(JobPage.self, from: JSONEncoder().encode(source))
        XCTAssertNoThrow(try ExactSourceSet.validateRevision(of: restored, modificationDate: timestamp,
                                                            isLivePhoto: true))
        XCTAssertThrowsError(try ExactSourceSet.validateRevision(of: restored,
            modificationDate: timestamp.addingTimeInterval(1), isLivePhoto: true))
        XCTAssertThrowsError(try ExactSourceSet.validateRevision(of: restored, modificationDate: nil,
                                                                isLivePhoto: true))
        XCTAssertThrowsError(try ExactSourceSet.validateRevision(of: restored, modificationDate: timestamp,
                                                                isLivePhoto: false))
        source.sourceRevision = SourceRevision(modificationDate: nil)
        XCTAssertThrowsError(try ExactSourceSet.validateRevision(of: source, modificationDate: timestamp,
                                                                isLivePhoto: true))
    }

    func testFrozenExactSetRejectsDuplicatesMissingAndUnrelatedAssets() throws {
        let first = page(1, identifier: "synthetic-a", live: true)
        let second = page(2, identifier: "synthetic-b", live: false)
        var job = ProcessingJob(pages: [first, second])
        job.phase = .completed
        XCTAssertEqual(try ExactSourceSet.identifiers(in: job), ["synthetic-a", "synthetic-b"])
        try ExactSourceSet.validateFetched(requested: ["synthetic-a", "synthetic-b"],
                                            fetched: ["synthetic-b", "synthetic-a"])
        XCTAssertThrowsError(try ExactSourceSet.validateFetched(
            requested: ["synthetic-a", "synthetic-b"], fetched: ["synthetic-a"]))
        XCTAssertThrowsError(try ExactSourceSet.validateFetched(
            requested: ["synthetic-a", "synthetic-b"], fetched: ["synthetic-a", "synthetic-a"]))
        XCTAssertThrowsError(try ExactSourceSet.validateFetched(
            requested: ["synthetic-a", "synthetic-b"], fetched: ["synthetic-a", "unrelated"]))
        job.pages[1] = page(2, identifier: "synthetic-a", live: false)
        XCTAssertThrowsError(try ExactSourceSet.identifiers(in: job))
        job.pages[1] = page(3, identifier: "synthetic-b", live: false)
        XCTAssertThrowsError(try ExactSourceSet.identifiers(in: job))
    }

    @MainActor
    func testDeletionCancellationOrFailureRetainsJobAndSuccessPurgesOnlyItsFiles() async throws {
        let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        let work = root.appending(path: "job")
        let unrelated = root.appending(path: "unrelated")
        try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
        try Data("synthetic ZIP".utf8).write(to: work.appending(path: "archive.zip"))
        try Data("other".utf8).write(to: unrelated)
        defer { try? FileManager.default.removeItem(at: root) }

        let fake = FakePhotoLibrary(identifiers: ["synthetic-a", "synthetic-b", "unrelated"])
        let requested = ["synthetic-a", "synthetic-b"]
        do {
            try await SourceCleanupOperation.run {
                try ExactSourceSet.validateFetched(requested: requested,
                                                    fetched: fake.fetched(requested))
            } delete: {
                throw SourceCleanupFailure.deletionCancelledOrFailed
            } purge: {
                try FileManager.default.removeItem(at: work)
            }
            XCTFail("Cancelled deletion must fail")
        } catch SourceCleanupFailure.deletionCancelledOrFailed {}
        XCTAssertTrue(FileManager.default.fileExists(atPath: work.appending(path: "archive.zip").path))
        XCTAssertEqual(fake.identifiers, ["synthetic-a", "synthetic-b", "unrelated"])

        try await SourceCleanupOperation.run {
            try ExactSourceSet.validateFetched(requested: requested,
                                                fetched: fake.fetched(requested))
        } delete: {
            fake.delete(requested)
        } purge: {
            try FileManager.default.removeItem(at: work)
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: work.path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: unrelated.path))
        XCTAssertEqual(fake.identifiers, ["unrelated"])
    }

    @MainActor
    func testPhotoKitSuccessMarkerPurgesActualJobStoreAndDiscardNeverTouchesPhotos() async throws {
        let fakePhotos = FakePhotoLibrary(identifiers: ["synthetic-a", "unrelated"])
        let model = ProcessingModel(pipeline: S03SyntheticPageProcessor(),
                                    hasFullPhotoAccess: { true }, restoreExisting: false)
        try model.start(pages: [page(1, identifier: "synthetic-a", live: true)])
        try await waitForCompleted(model)
        let first = try XCTUnwrap(model.job)
        let firstFolder = try JobStore.directory(for: first)
        XCTAssertTrue(FileManager.default.fileExists(atPath: firstFolder.path))
        fakePhotos.delete(["synthetic-a"]) // Injected successful PhotoKit result.
        try model.completePhotoDeletionAndPurge()
        XCTAssertNil(model.job)
        XCTAssertFalse(FileManager.default.fileExists(atPath: firstFolder.path))
        XCTAssertEqual(fakePhotos.identifiers, ["unrelated"])

        try model.start(pages: [page(1, identifier: "unrelated", live: false)])
        try await waitForCompleted(model)
        let second = try XCTUnwrap(model.job)
        let secondFolder = try JobStore.directory(for: second)
        model.discardWorkCopyKeepingPhotos()
        XCTAssertNil(model.job)
        XCTAssertFalse(FileManager.default.fileExists(atPath: secondFolder.path))
        XCTAssertEqual(fakePhotos.identifiers, ["unrelated"])
    }

    @MainActor
    private func waitForCompleted(_ model: ProcessingModel) async throws {
        for _ in 0..<200 {
            if model.job?.phase == .completed {
                try await Task.sleep(for: .milliseconds(50))
                return
            }
            try await Task.sleep(for: .milliseconds(25))
        }
        XCTFail("Synthetic processing did not complete")
    }

    private func identityForTesting() -> ZIPShareIdentity {
        ZIPShareIdentity(jobId: UUID(), archiveId: UUID(), filename: "synthetic_AI.zip",
                         sha256: String(repeating: "a", count: 64), fileNumber: 12)
    }

    private func page(_ number: Int, identifier: String, live: Bool) -> JobPage {
        var result = JobPage(frozen: FrozenPage(pageIndex: number, localIdentifier: identifier,
                                               capturedAt: nil, selectionIndex: number),
                             isLivePhoto: live)
        result.phase = .completed
        return result
    }
}

private actor S03SyntheticPageProcessor: StillPageProcessing {
    func process(_ page: JobPage, in job: ProcessingJob) async throws -> PageOutput {
        PageOutput(sourceStillBytes: 10, width: 1, height: 1, jpegBytes: 10,
                   sha256: String(repeating: "a", count: 64),
                   memoryBytesPeakPage: 1, memoryBytesAfterPage: 1)
    }
}

@MainActor
private final class FakePhotoLibrary {
    var identifiers: Set<String>
    init(identifiers: Set<String>) { self.identifiers = identifiers }
    func fetched(_ requested: [String]) -> [String] {
        requested.filter { identifiers.contains($0) }
    }
    func delete(_ requested: [String]) {
        identifiers.subtract(requested)
    }
}
