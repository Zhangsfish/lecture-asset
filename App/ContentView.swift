import Photos
import SwiftUI
import UIKit

struct ContentView: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var model: PhotoLibraryModel
    @StateObject private var processor: ProcessingModel
    @State private var showingAbout = false
    @State private var showingTutorial = false
    @State private var firstVisit: Bool

    init() {
        // Reserve first visit before ProcessingModel restores any private job.
        _firstVisit = State(initialValue: TutorialVisitStore.reserveFirstVisit())
        _model = StateObject(wrappedValue: PhotoLibraryModel())
        _processor = StateObject(wrappedValue: ProcessingModel())
    }

    var body: some View {
        NavigationStack {
            Group {
                if processor.isRestoring {
                    ProgressView()
                } else if processor.job != nil {
                    ProcessingView(model: processor)
                } else if processor.storageFailed {
                    VStack(spacing: 16) {
                        Text("processing.storageFailed")
                        Button("processing.retryRestore") { processor.retryRestore() }
                            .buttonStyle(PrimaryAction())
                    }
                    .padding()
                } else if model.authorization == .authorized {
                    gallery
                } else {
                    permissionGate
                }
            }
            .navigationTitle("app.title")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) { LectureMark() }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("about.title", systemImage: "info.circle") { showingAbout = true }
                        .accessibilityIdentifier("about-open")
                }
            }
        }
        .tint(.lectureBlue)
        .alert("selection.changed", isPresented: $model.showLibraryChange) {
            Button("common.ok", role: .cancel) {}
        }
        .onChange(of: processor.job?.id) { previous, current in
            if previous != nil && current == nil {
                // Successful cleanup intentionally removes the just-processed photos.
                model.refreshAuthorization(notifySelectionChanges: false)
            }
        }
        .sheet(isPresented: $showingAbout) { AboutSupportView() }
        .sheet(isPresented: $showingTutorial) { TutorialView() }
        .task(id: processor.isRestoring) {
            guard !processor.isRestoring, firstVisit else { return }
            firstVisit = false
            showingTutorial = processor.job == nil && !processor.storageFailed && model.authorization == .notDetermined
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { model.refreshAuthorization(notifySelectionChanges: processor.job == nil) }
            if phase == .background { processor.pauseAfterCurrentPage() }
        }
    }

    private var gallery: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 6) {
                Text("selection.title").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                Text("selection.hint").font(.subheadline).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 20).padding(.vertical, 14)
            PhotoGridView(model: model)
                .overlay {
                    if model.assets?.count == 0 {
                        ContentUnavailableView("selection.empty", systemImage: "photo.on.rectangle")
                    }
                }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            BatchBar(count: model.selection.count) {
                NavigationLink {
                    ConfirmationView(model: model, processor: processor)
                } label: {
                    Text("selection.confirm")
                }
                .accessibilityIdentifier("selection-confirm")
            }
        }
        .overlay(alignment: .top) {
            if model.showsSelectionLimit {
                Text("selection.limit")
                    .padding(12)
                    .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12))
                    .padding()
                    .onTapGesture { model.showsSelectionLimit = false }
                    .accessibilityAddTraits(.isStaticText)
            }
        }
        .onChange(of: model.showsSelectionLimit) { _, visible in
            if visible {
                Task { @MainActor in
                    try? await Task.sleep(for: .seconds(3))
                    model.showsSelectionLimit = false
                }
            }
        }
    }

    private var permissionGate: some View {
        ScrollView {
            VStack(spacing: 18) {
                LectureCover(url: nil)
                Text("permission.title")
                    .font(.title.bold()).multilineTextAlignment(.center)
                Text(model.authorization == .notDetermined ? "permission.explanation" :
                     model.authorization == .restricted ? "permission.restricted" : "permission.blocked")
                    .multilineTextAlignment(.center)
                    .foregroundStyle(.secondary)
                switch model.authorization {
                case .notDetermined:
                    Button("permission.allow") { model.requestFullAccess() }
                        .buttonStyle(PrimaryAction())
                        .accessibilityIdentifier("permission-allow")
                case .limited, .denied:
                    Button("permission.settings") {
                        guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
                        UIApplication.shared.open(url)
                    }
                    .buttonStyle(PrimaryAction())
                case .restricted:
                    EmptyView()
                case .authorized:
                    EmptyView()
                @unknown default:
                    Text("permission.blocked")
                }
            }
            .padding(28)
            .frame(maxWidth: 520)
        }
        .scrollBounceBehavior(.basedOnSize)
        .defaultScrollAnchor(.center, for: .alignment)
        .background(Color.desk)
    }
}
