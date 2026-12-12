import Foundation
import SelectionCore
import XCTest
@testable import Lecture_Asset

private actor SyntheticPageProcessor: StillPageProcessing {
    private var failingIndex: Int?
    init(failingIndex: Int) { self.failingIndex = failingIndex }
    func restoreCause() { failingIndex = nil }
    func process(_ page: JobPage, in job: ProcessingJob) async throws -> PageOutput {
        if let failingIndex, page.assetIdentifier == "synthetic-\(failingIndex)" {
            throw PageProcessingError(code: .photoKitFailed)
        }
        return PageOutput(sourceStillBytes: 10, width: 1, height: 1, jpegBytes: 10,
                          sha256: String(repeating: "a", count: 64),
                          memoryBytesPeakPage: 1, memoryBytesAfterPage: 1)
    }
}

final class S01RecoveryTests: XCTestCase {
    func testArchiveCheckpointRoundTripsAcrossRelaunch() throws {
        var original = ArchiveState(jobId: UUID())
        original.zipSha256 = String(repeating: "a", count: 64)
        original.pdfSha256 = String(repeating: "b", count: 64)
        let encoder = JSONEncoder(); encoder.keyEncodingStrategy = .convertToSnakeCase
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        let decoded = try decoder.decode(ArchiveState.self, from: encoder.encode(original))
        XCTAssertEqual(decoded.jobId, original.jobId)
        XCTAssertEqual(decoded.archiveId, original.archiveId)
        XCTAssertEqual(decoded.zipSha256, original.zipSha256)
        XCTAssertEqual(decoded.pdfSha256, original.pdfSha256)
    }

    @MainActor
    func testDeterministicFailureThenCauseRestoredAndRetry() async throws {
        let synthetic = SyntheticPageProcessor(failingIndex: 1)
        let model = ProcessingModel(pipeline: synthetic, hasFullPhotoAccess: { true }, restoreExisting: false)
        try model.start(pages: [page(1)])
        defer { clean(model.job) }
        try await waitForPhase(.failed, model: model)
        XCTAssertEqual(model.job?.failedPage?.failure, .photoKitFailed)
        await synthetic.restoreCause()
        model.retryFailedPage()
        try await waitForPhase(.completed, model: model)
        XCTAssertEqual(model.job?.pages.map(\.pageIndex), [1])
        XCTAssertEqual(model.job?.completedCount, 1)
    }

    @MainActor
    func testUnreadableArchiveStopsRepairUntilExplicitRetry() async throws {
        var saved = ProcessingJob(pages: [page(1)])
        saved.phase = .completed
        saved.pages[0].phase = .completed
        try JobStore.save(saved)
        defer { clean(saved) }
        // Missing JPEG and an archive checkpoint that cannot be read as a file.
        let checkpoint = try ArchiveStore.url(for: saved)
        try FileManager.default.createDirectory(at: checkpoint, withIntermediateDirectories: false)
        let model = ProcessingModel(pipeline: SyntheticPageProcessor(failingIndex: 0),
                                    hasFullPhotoAccess: { true })
        for _ in 0..<200 {
            if !model.isRestoring { break }
            try await Task.sleep(for: .milliseconds(25))
        }
        XCTAssertTrue(model.storageFailed)
        XCTAssertNil(model.job)
        XCTAssertEqual(try JobStore.loadLatest()?.phase, .completed)

        try FileManager.default.removeItem(at: checkpoint)
        var archive = ArchiveState(jobId: saved.id)
        archive.phase = .ready
        try ArchiveStore.save(archive, job: saved)
        model.retryRestore()
        try await waitForPhase(.failed, model: model)
        XCTAssertFalse(model.storageFailed)
        XCTAssertEqual(model.job?.id, saved.id)
        XCTAssertEqual(try ArchiveStore.load(job: saved)?.phase, .paused)
    }

    @MainActor
    func testRestoringTwoDamagedPagesRequiresBothRepairsAndInvalidatesTheirOCR() async throws {
        var saved = ProcessingJob(pages: [page(1), page(2)])
        saved.phase = .completed
        for index in saved.pages.indices { saved.pages[index].phase = .completed }
        // Simulate a ready checkpoint whose two canonical files disappeared.
        try JobStore.save(saved)
        defer { clean(saved) }
        var archive = ArchiveState(jobId: saved.id)
        archive.phase = .ready
        for page in saved.pages {
            archive.ocrByPage[page.pageIndex] = .init(status: "ok", text: "old", blocks: [],
                                                      requestRevision: 3, languages: ["en-US"])
        }
        let identity = ZIPShareIdentity(jobId: saved.id, archiveId: archive.archiveId,
                                        filename: "synthetic.zip", sha256: "synthetic", fileNumber: 1)
        archive.zipShareReceipt = ZIPShareReceipt(identity: identity, reportedCompleted: true,
                                                   externalSaveConfirmed: true)
        try ArchiveStore.save(archive, job: saved)
        let model = ProcessingModel(pipeline: SyntheticPageProcessor(failingIndex: 0),
                                    hasFullPhotoAccess: { true })
        try await waitForPhase(.failed, model: model)
        XCTAssertEqual(model.job?.id, saved.id)
        let invalidated = try XCTUnwrap(ArchiveStore.load(job: saved))
        XCTAssertEqual(invalidated.phase, .paused)
        XCTAssertNil(invalidated.zipShareReceipt)
        XCTAssertTrue(invalidated.ocrByPage.isEmpty)

        model.retryFailedPage()
        try await waitForPhase(.failed, model: model)
        XCTAssertEqual(model.job?.completedCount, 1)
        XCTAssertEqual(model.job?.failedPage?.pageIndex, 2)
        model.retryFailedPage()
        try await waitForPhase(.completed, model: model)
        XCTAssertEqual(model.job?.completedCount, 2)
    }

    @MainActor
    func testCorruptMiddlePageCannotRenumberAnExistingLaterJPEG() {
        var job = ProcessingJob(pages: [page(1), page(2), page(3)])
        job.phase = .failed
        job.pages[0].phase = .completed
        job.pages[1].phase = .failed
        job.pages[2].phase = .completed
        XCTAssertFalse(job.canRemoveFailedPage)
        job.pages[2].phase = .pending
        XCTAssertTrue(job.canRemoveFailedPage)
    }

    @MainActor
    func testExplicitFailedPageRemovalExcludesAssetAndRenumbers() async throws {
        let synthetic = SyntheticPageProcessor(failingIndex: 2)
        let model = ProcessingModel(pipeline: synthetic, hasFullPhotoAccess: { true }, restoreExisting: false)
        try model.start(pages: [page(1), page(2), page(3)])
        defer { clean(model.job) }
        try await waitForPhase(.failed, model: model)
        XCTAssertEqual(model.job?.failedPage?.assetIdentifier, "synthetic-2")
        model.removeFailedPage() // The explicit user action represented by the model API.
        try await waitForPhase(.completed, model: model)
        XCTAssertEqual(model.job?.pages.map(\.assetIdentifier), ["synthetic-1", "synthetic-3"])
        XCTAssertEqual(model.job?.pages.map(\.pageIndex), [1, 2])
        XCTAssertEqual(model.job?.completedCount, 2)
    }

    @MainActor
    private func page(_ index: Int) -> JobPage {
        JobPage(frozen: FrozenPage(pageIndex: index, localIdentifier: "synthetic-\(index)",
                                   capturedAt: Date(timeIntervalSince1970: TimeInterval(index)),
                                   selectionIndex: index), isLivePhoto: false)
    }

    @MainActor
    private func waitForPhase(_ phase: JobPhase, model: ProcessingModel) async throws {
        for _ in 0..<200 {
            if model.job?.phase == phase { return }
            try await Task.sleep(for: .milliseconds(25))
        }
        XCTFail("Timed out waiting for phase \(phase)")
    }

    @MainActor
    private func clean(_ job: ProcessingJob?) {
        if let job, let url = try? JobStore.directory(for: job) {
            try? FileManager.default.removeItem(at: url)
        }
    }
}
