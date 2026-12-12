import SwiftUI
import UIKit
import PDFKit

struct ProcessingView: View {
    @Environment(\.scenePhase) private var scenePhase
    @ObservedObject var model: ProcessingModel
    @State private var showingRemoveConfirmation = false
    @StateObject private var archive = ArchiveModel()
    @State private var showingPDF = false
    @State private var presentedShare: SharePresentation?
    @State private var showingSaveConfirmation = false
    @State private var showingDeleteConfirmation = false
    @State private var showingDiscardConfirmation = false
    @State private var pendingDeleteSummary: SourceDeletionSummary?

    var body: some View {
        Group {
            if let job = model.job {
                ScrollView {
                    VStack(spacing: 18) {
                        if job.sourcesDeleted != true {
                            LectureCover(url: job.pages.first.flatMap { model.imageURL(for: $0) })
                        }
                        if job.phase != .completed || archive.state?.jobId != job.id {
                            Text(phaseKey(for: job.phase)).font(.title.bold())
                                .accessibilityIdentifier("processing-phase")
                        }
                        if job.phase != .completed {
                            ProgressView(value: Double(job.completedCount), total: Double(job.totalCount))
                            HStack {
                                Text("processing.current")
                                Text("\(job.failedPage?.pageIndex ?? job.nextPage?.pageIndex ?? job.totalCount) / \(job.totalCount)")
                            }
                            .accessibilityIdentifier("processing-progress")
                        }

                        if model.storageFailed {
                            Text("processing.storageFailed").foregroundStyle(.red)
                            Button("processing.retryCheckpoint") { model.retryCheckpoint() }
                        }
                        if job.sourcesDeleted == true {
                            Text("export.photosDeletedCleanupPending")
                            Button("export.retryPurge") { model.retryPurgeAfterPhotoDeletion() }
                                .buttonStyle(PrimaryAction())
                        }
                        if job.phase == .processing {
                            Button(model.pauseRequested ? "processing.pausePending" : "processing.pause") {
                                model.pauseAfterCurrentPage()
                            }
                            .disabled(model.pauseRequested)
                        }
                        if job.phase == .paused {
                            Button("processing.resume") { model.resume() }
                                .buttonStyle(PrimaryAction())
                        }
                        if let failed = job.failedPage {
                            Text(failureKey(for: failed.failure)).foregroundStyle(.red)
                            Button("processing.retry") { model.retryFailedPage() }
                                .buttonStyle(PrimaryAction())
                            if job.canRemoveFailedPage {
                                Button("processing.removeFailed", role: .destructive) {
                                    showingRemoveConfirmation = true
                                }
                            }
                        }
                        if job.phase == .completed && job.sourcesDeleted != true {
                            if let archiveState = archive.state, archiveState.jobId == job.id {
                                Text(archiveKey(for: archiveState.phase))
                                    .font(.title.bold())
                                    .accessibilityIdentifier("archive-phase")
                                if archiveState.phase == .processing {
                                    if archiveState.completedOCRCount == job.totalCount {
                                        ProgressView("archive.finishing")
                                            .accessibilityIdentifier("archive-progress")
                                    } else {
                                        Text("archive.processingDetail").foregroundStyle(.secondary)
                                        ProgressView(value: Double(archiveState.completedOCRCount),
                                                     total: Double(job.totalCount))
                                        Text("\(archiveState.completedOCRCount) / \(job.totalCount)")
                                            .font(.footnote.monospacedDigit())
                                            .accessibilityIdentifier("archive-progress")
                                    }
                                }
                                if archiveState.phase == .failed {
                                    Text("archive.failedDetail").foregroundStyle(.red)
                                    DisclosureGroup("archive.technicalDetails") {
                                        VStack(alignment: .leading, spacing: 8) {
                                            Text("archive.diagnosticStage")
                                            Text(verbatim: archiveState.failureStage ?? "—")
                                            Text("archive.diagnosticCode")
                                            Text(verbatim: archiveState.failureCode ?? "—")
                                        }
                                        .font(.caption.monospaced())
                                        .textSelection(.enabled)
                                        .accessibilityIdentifier("archive-safe-failure")
                                    }
                                    Button("archive.retry") { archive.startOrRetry(job: job) }
                                        .buttonStyle(PrimaryAction())
                                }
                                if archiveState.phase == .paused {
                                    Button("archive.resume") { archive.startOrRetry(job: job) }
                                        .buttonStyle(PrimaryAction())
                                }
                                if archiveState.phase == .ready {
                                    files(job: job, state: archiveState)
                                }
                            } else if archive.isBusy {
                                ProgressView("archive.verifying")
                            } else {
                                Text("processing.completeDetail").foregroundStyle(.secondary)
                                Button("archive.start") { archive.startOrRetry(job: job) }
                                    .buttonStyle(PrimaryAction())
                                    .accessibilityIdentifier("archive-start")
                            }
                        }

                        if let error = archive.exportError {
                            Text(exportErrorKey(for: error)).foregroundStyle(.red)
                                .accessibilityIdentifier("export-error")
                        }
                        if archive.exportBusy { ProgressView("export.busy") }

                        if job.phase != .processing && job.sourcesDeleted != true {
                            Divider()
                            Button("export.discardWorkCopy") {
                                showingDiscardConfirmation = true
                            }
                            .font(.subheadline.weight(.medium))
                            .frame(minHeight: 44)
                            .disabled(archive.isBusy || archive.exportBusy)
                            .accessibilityIdentifier("export-discard-work")
                        }
                    }
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 500)
                    .padding(.horizontal, 20).padding(.vertical, 18)
                    .frame(maxWidth: .infinity)
                }
                .scrollBounceBehavior(.basedOnSize)
                .background(Color.desk)
            }
        }
        .navigationTitle(model.job?.phase == .completed ? "" : "processing.title")
        .confirmationDialog("processing.removeConfirm", isPresented: $showingRemoveConfirmation, titleVisibility: .visible) {
            Button("processing.removeFailed", role: .destructive) {
                model.removeFailedPage()
            }
        }
        .confirmationDialog("export.saveConfirmTitle", isPresented: $showingSaveConfirmation, titleVisibility: .visible) {
            if let job = model.job {
                Button("export.saveConfirmAction") {
                    Task { await archive.confirmExternalSave(job: job) }
                }
            }
        }
        .confirmationDialog("export.deleteConfirmTitle", isPresented: $showingDeleteConfirmation, titleVisibility: .visible) {
            if let job = model.job, pendingDeleteSummary != nil {
                Button("export.deleteConfirmAction", role: .destructive) {
                    Task { await archive.deleteSourcesAfterConfirmation(job: job, processor: model) }
                }
            }
        } message: {
            if let summary = pendingDeleteSummary {
                Text("export.deleteConfirmCount") + Text(" \(summary.count). ") +
                Text("export.deleteLiveWarning") + Text(" \(summary.livePhotoCount). ") +
                Text("export.deleteICloudWarning")
            }
        }
        .confirmationDialog("export.discardConfirmTitle", isPresented: $showingDiscardConfirmation, titleVisibility: .visible) {
            Button("export.discardConfirmAction", role: .destructive) {
                model.discardWorkCopyKeepingPhotos()
            }
        } message: {
            Text("export.discardDetail")
        }
        .sheet(isPresented: $showingPDF) {
            if let state = archive.state, let name = state.pdfName,
               let job = model.job, let folder = try? ArchiveStore.outputDirectory(job: job) {
                CompanionPDFPreview(url: folder.appending(path: name))
            }
        }
        .sheet(item: $presentedShare) { presentation in
            SystemFileShareSheet(url: presentation.url) { completed in
                guard presentation.kind == .zip, let identity = presentation.zipIdentity,
                      let job = model.job else { return }
                Task { await archive.recordZIPShareResult(job: job, identity: identity,
                                                          completed: completed) }
            }
        }
        .onAppear {
            if let job = model.job, job.phase == .completed { archive.restore(job: job) }
        }
        .onChange(of: model.job?.phase) { _, phase in
            if phase == .completed, let job = model.job { archive.restore(job: job) }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active, let job = model.job,
               archive.state?.zipShareReceipt?.externalSaveConfirmed == true {
                Task { await archive.refreshDeletionEligibility(job: job) }
            }
        }
    }

    @ViewBuilder
    private func files(job: ProcessingJob, state: ArchiveState) -> some View {
        let shared = state.zipShareReceipt?.reportedCompleted == true
        let saved = state.zipShareReceipt?.externalSaveConfirmed == true
        Text(saved ? "export.savedConfirmed" : shared ? "export.shareCompleted" : "archive.readyDetail")
            .font(.subheadline)
            .foregroundStyle(.secondary)
        VStack(spacing: 12) {
            fileTitle("AI ZIP", symbol: "doc.zipper", color: .lectureBlue, detail: "export.zipDetail")
            Button {
                Task { presentedShare = await archive.prepareShare(kind: .zip, job: job) }
            } label: {
                Label("export.shareZIP", systemImage: "square.and.arrow.up")
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .font(.headline)
                    .foregroundStyle(shared ? Color.lectureBlue : .white)
                    .background(shared ? Color.lectureBlue.opacity(0.10) : Color(red: 0.15, green: 0.33, blue: 0.60),
                                in: RoundedRectangle(cornerRadius: 13))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("export-share-zip")
        }
        .padding(16)
        .background(Color.paper, in: RoundedRectangle(cornerRadius: 22))
        .disabled(archive.exportBusy)

        VStack(spacing: 12) {
            fileTitle("PDF", symbol: "doc.richtext", color: .orange, detail: "export.pdfDetail")
            Divider()
            ViewThatFits(in: .horizontal) {
                HStack { pdfButtons(job: job) }.fixedSize(horizontal: true, vertical: false)
                VStack { pdfButtons(job: job) }
            }
            .font(.subheadline.weight(.semibold))
        }
        .padding(16)
        .background(Color.paper, in: RoundedRectangle(cornerRadius: 22))
        .disabled(archive.exportBusy)

        if saved {
            if let summary = archive.deletionSummary {
                Button(role: .destructive) {
                    Task {
                        pendingDeleteSummary = await archive.refreshDeletionEligibility(job: job)
                        showingDeleteConfirmation = pendingDeleteSummary != nil
                    }
                } label: {
                    Text("export.deleteSources") + Text(verbatim: " \(summary.count)")
                }
                .frame(minHeight: 44)
                .disabled(archive.exportBusy)
                .accessibilityIdentifier("export-delete-sources")
            } else if archive.exportError != nil && !archive.exportBusy {
                Button("export.recheckSources") {
                    Task { await archive.retryDeletionCheck(job: job) }
                }
                .frame(minHeight: 44)
                .accessibilityIdentifier("export-recheck-sources")
            } else {
                Text("export.cleanupLockedHint").font(.footnote).foregroundStyle(.secondary)
            }
        } else if shared {
            Button("export.confirmSaved") { showingSaveConfirmation = true }
                .buttonStyle(PrimaryAction())
                .disabled(archive.exportBusy)
                .accessibilityIdentifier("export-confirm-saved")
        }
    }

    private func fileTitle(_ name: String, symbol: String, color: Color, detail: LocalizedStringKey) -> some View {
        HStack(spacing: 14) {
            Image(systemName: symbol)
                .font(.title2.weight(.medium))
                .foregroundStyle(color)
                .frame(width: 48, height: 52)
                .background(color.opacity(0.12), in: RoundedRectangle(cornerRadius: 13))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: name).font(.title3.bold())
                Text(detail).font(.subheadline).foregroundStyle(.secondary)
            }
            .multilineTextAlignment(.leading)
            Spacer(minLength: 0)
        }
    }

    @ViewBuilder
    private func pdfButtons(job: ProcessingJob) -> some View {
        Button("archive.previewPDF", systemImage: "book") { showingPDF = true }
            .frame(minHeight: 44)
            .padding(.horizontal, 8)
        Button("export.sharePDF", systemImage: "square.and.arrow.up") {
            Task { presentedShare = await archive.prepareShare(kind: .pdf, job: job) }
        }
        .frame(minHeight: 44)
        .padding(.horizontal, 8)
        .accessibilityIdentifier("export-share-pdf")
    }

    private func exportErrorKey(for error: SourceCleanupFailure) -> LocalizedStringKey {
        switch error {
        case .archiveChanged: "export.errorArchiveChanged"
        case .shareIncomplete: "export.errorShareIncomplete"
        case .permissionLost: "export.errorPermission"
        case .invalidLedger: "export.errorLedger"
        case .missingAsset: "export.errorMissing"
        case .deletionCancelledOrFailed: "export.errorDelete"
        case .localPurgeFailed: "export.errorPurge"
        }
    }

    private func archiveKey(for phase: ArchivePhase) -> LocalizedStringKey {
        switch phase {
        case .processing: "archive.processing"
        case .paused: "archive.paused"
        case .failed: "archive.failed"
        case .ready: "archive.ready"
        }
    }

    private func phaseKey(for phase: JobPhase) -> LocalizedStringKey {
        switch phase {
        case .processing: "processing.active"
        case .paused: "processing.paused"
        case .failed: "processing.failed"
        case .completed: "processing.completed"
        }
    }

    private func failureKey(for failure: PageFailure?) -> LocalizedStringKey {
        switch failure {
        case .notDownloaded: "processing.notDownloaded"
        case .permissionLost: "processing.permissionLost"
        case .assetUnavailable: "processing.assetUnavailable"
        case .degradedResult: "processing.degraded"
        case .checkpointInvalid: "processing.checkpointInvalid"
        case .photoKitFailed, .sourceInvalid, .dimensionChanged, .jpegFailed, .none:
            "processing.pageFailed"
        }
    }
}

private struct CompanionPDFPreview: View {
    let url: URL
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        NavigationStack {
            PDFDocumentView(url: url)
                .navigationTitle("archive.previewPDF")
                .toolbar { Button("common.done") { dismiss() } }
        }
    }
}

private struct PDFDocumentView: UIViewRepresentable {
    let url: URL
    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        view.autoScales = true
        view.displayMode = .singlePageContinuous
        view.document = PDFDocument(url: url)
        return view
    }
    func updateUIView(_ uiView: PDFView, context: Context) {}
}
