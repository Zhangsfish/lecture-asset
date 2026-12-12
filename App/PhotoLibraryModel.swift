import Photos
import SwiftUI
import SelectionCore
#if DEBUG
import OSLog
#endif

@MainActor
final class PhotoLibraryModel: ObservableObject {
    @Published private(set) var authorization: PHAuthorizationStatus = .notDetermined
    @Published private(set) var assets: PHFetchResult<PHAsset>?
    @Published private(set) var selection = SelectionState()
    @Published var showsSelectionLimit = false

    @Published var showLibraryChange = false
    private var assetsByID: [String: PHAsset] = [:]

    init() {
        refreshAuthorization()
    }

    func refreshAuthorization(notifySelectionChanges: Bool = true) {
        let current = PHPhotoLibrary.authorizationStatus(for: .readWrite)
#if DEBUG
        Logger(subsystem: "com.zhangsfish.lectureasset", category: "S00Permission")
            .info("PhotoKit readWrite authorization status rawValue=\(current.rawValue, privacy: .public)")
#endif
        authorization = current
        if current == .authorized {
            reloadAssets(notifySelectionChanges: notifySelectionChanges)
        } else {
            showLibraryChange = false
            assets = nil
            assetsByID = [:]
            selection = SelectionState()
        }
    }

    func requestFullAccess() {
        Task {
            let result = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
#if DEBUG
            Logger(subsystem: "com.zhangsfish.lectureasset", category: "S00Permission")
                .info("PhotoKit readWrite request result rawValue=\(result.rawValue, privacy: .public)")
#endif
            refreshAuthorization()
        }
    }

    func reloadAssets(notifySelectionChanges: Bool = true) {
        guard authorization == .authorized else { return }
        let options = PHFetchOptions()
        options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        assets = PHAsset.fetchAssets(with: .image, options: options)
        // The gallery is lazy. Hold individual objects only for this selection.
        guard selection.count > 0 else { return }
        let selected = fetchSelection()
        var refreshed = selection
        for entry in selection.orderedPhotos {
            if notifySelectionChanges && !matchesReviewedAsset(entry, current: selected[entry.localIdentifier]) {
                showLibraryChange = true
            }
            if let asset = selected[entry.localIdentifier] {
                refreshed.refreshDate(asset.creationDate, for: entry.localIdentifier)
            } else {
                _ = refreshed.setSelected(false, identifier: entry.localIdentifier, creationDate: nil)
            }
        }
        assetsByID = selected
        selection = refreshed
    }

    private func matchesReviewedAsset(_ entry: SelectedPhoto, current: PHAsset?) -> Bool {
        guard let previous = assetsByID[entry.localIdentifier], let current else { return false }
        return current.creationDate == entry.creationDate &&
            current.modificationDate == previous.modificationDate &&
            current.mediaSubtypes.contains(.photoLive) == previous.mediaSubtypes.contains(.photoLive)
    }

    private func fetchSelection() -> [String: PHAsset] {
        let result = PHAsset.fetchAssets(withLocalIdentifiers: Array(selection.identifiers), options: nil)
        var selected: [String: PHAsset] = [:]
        result.enumerateObjects { asset, _, _ in
            if asset.mediaType == .image { selected[asset.localIdentifier] = asset }
        }
        return selected
    }

    func asset(for identifier: String) -> PHAsset? {
        assetsByID[identifier]
    }

    func isSelected(_ asset: PHAsset) -> Bool {
        selection.contains(asset.localIdentifier)
    }

    @discardableResult
    func toggle(_ asset: PHAsset) -> SelectionResult {
        let result = selection.toggle(identifier: asset.localIdentifier, creationDate: asset.creationDate)
        return apply(result, to: asset)
    }

    @discardableResult
    func visit(_ asset: PHAsset, sweep: inout SweepSelection) -> SelectionResult {
        let result = sweep.visit(
            identifier: asset.localIdentifier,
            creationDate: asset.creationDate,
            in: &selection
        )
        return apply(result, to: asset)
    }

    func removeOnConfirm(_ identifier: String) {
        assetsByID[identifier] = nil
        _ = selection.setSelected(false, identifier: identifier, creationDate: nil)
    }

    /// Re-read each selected PHAsset at confirmation time, then freeze one chronological page plan.
    /// The private identifiers are used only inside the resumable job ledger.
    func frozenJobPages() -> [JobPage]? {
        guard !showLibraryChange, PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized,
              selection.count > 0 else { return nil }
        let current = fetchSelection()
        var selected: [SelectedPhoto] = []
        var liveIDs = Set<String>()
        for entry in selection.orderedPhotos {
            guard let asset = current[entry.localIdentifier], matchesReviewedAsset(entry, current: asset) else {
                reloadAssets()
                showLibraryChange = true
                return nil
            }
            selected.append(SelectedPhoto(
                localIdentifier: asset.localIdentifier,
                creationDate: asset.creationDate,
                selectionIndex: entry.selectionIndex
            ))
            if asset.mediaSubtypes.contains(.photoLive) { liveIDs.insert(asset.localIdentifier) }
        }
        return FrozenPage.freeze(selected).map {
            JobPage(frozen: $0, isLivePhoto: liveIDs.contains($0.localIdentifier))
        }
    }

    private func apply(_ result: SelectionResult, to asset: PHAsset) -> SelectionResult {
        if result == .selected { assetsByID[asset.localIdentifier] = asset }
        if result == .deselected { assetsByID[asset.localIdentifier] = nil }
        if result == .limitReached { showsSelectionLimit = true }
        return result
    }
}
