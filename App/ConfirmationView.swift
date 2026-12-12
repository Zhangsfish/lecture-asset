@preconcurrency import Photos
import SwiftUI
import UIKit

struct ConfirmationView: View {
    @Environment(\.dismiss) private var dismiss
    @ObservedObject var model: PhotoLibraryModel
    @ObservedObject var processor: ProcessingModel
    @State private var startFailed = false
    private let columns = Array(repeating: GridItem(.flexible(), spacing: 8), count: 3)

    var body: some View {
        Group {
            if model.authorization != .authorized {
                Text("permission.blocked")
                    .padding()
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        Label("confirm.instructions", systemImage: "clock")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                            .padding(.bottom, 4)
                        if model.selection.count == 0 {
                            ContentUnavailableView("confirm.empty", systemImage: "photo.stack")
                        }
                        LazyVGrid(columns: columns, spacing: 8) {
                            ForEach(Array(model.selection.orderedPhotos.enumerated()), id: \.element.localIdentifier) { index, entry in
                                if let asset = model.asset(for: entry.localIdentifier) {
                                    Button {
                                        model.removeOnConfirm(entry.localIdentifier)
                                    } label: {
                                        VStack(spacing: 5) {
                                            ConfirmationThumbnail(asset: asset)
                                                .id(asset.modificationDate)
                                                .aspectRatio(1, contentMode: .fit)
                                            HStack {
                                                Text(verbatim: String(format: "%02d", index + 1))
                                                    .font(.caption.bold().monospacedDigit())
                                                    .foregroundStyle(Color.lectureBlue)
                                                Spacer()
                                                Image(systemName: "xmark.circle.fill")
                                                    .font(.body)
                                                    .foregroundStyle(.secondary)
                                            }
                                            .padding(.horizontal, 5)
                                            .padding(.bottom, 3)
                                        }
                                        .padding(5)
                                        .background(Color.desk, in: RoundedRectangle(cornerRadius: 12))
                                        .contentShape(Rectangle())
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityLabel(Text("confirm.remove") + Text(verbatim: " \(index + 1)"))
                                }
                            }
                        }
                    }
                    .padding()
                }
            }
        }
        .navigationTitle("confirm.title")
        .safeAreaInset(edge: .bottom) {
            if model.authorization == .authorized {
                BatchBar(count: model.selection.count) {
                    Button("confirm.start") {
                        guard let pages = model.frozenJobPages() else {
                            startFailed = !model.showLibraryChange
                            return
                        }
                        do {
                            try processor.start(pages: pages)
                            dismiss()
                        } catch {
                            startFailed = true
                        }
                    }
                    .accessibilityIdentifier("processing-start")
                }
            }
        }
        .alert("confirm.startFailed", isPresented: $startFailed) {
            Button("common.ok", role: .cancel) {}
        }
    }
}

private struct ConfirmationThumbnail: View {
    let asset: PHAsset
    @State private var image: UIImage?
    @State private var request: PHImageRequestID = PHInvalidImageRequestID

    var body: some View {
        GeometryReader { geometry in
            Group {
                if let image {
                    Image(uiImage: image).resizable().scaledToFit()
                } else {
                    Rectangle().fill(.quaternary)
                }
            }
            .frame(width: geometry.size.width, height: geometry.size.height)
            .onAppear {
                let options = PHImageRequestOptions()
                options.deliveryMode = .opportunistic
                options.resizeMode = .fast
                options.isNetworkAccessAllowed = false
                let scale = UIScreen.main.scale
                let size = CGSize(width: geometry.size.width * scale, height: geometry.size.height * scale)
                request = PHImageManager.default().requestImage(for: asset, targetSize: size,
                    contentMode: .aspectFit, options: options) { result, _ in
                    DispatchQueue.main.async { if let result { image = result } }
                }
            }
            .onDisappear {
                PHImageManager.default().cancelImageRequest(request)
                image = nil
            }
        }
    }
}
