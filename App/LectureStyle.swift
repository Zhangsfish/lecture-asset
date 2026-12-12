import SwiftUI
import ImageIO
import UIKit

extension UIColor {
    static let lectureBlue = UIColor { traits in
        traits.userInterfaceStyle == .dark
            ? UIColor(red: 0.55, green: 0.74, blue: 1, alpha: 1)
            : UIColor(red: 0.15, green: 0.33, blue: 0.60, alpha: 1)
    }
}

extension Color {
    static let lectureBlue = Color(uiColor: .lectureBlue)
    static let paper = Color(uiColor: .secondarySystemGroupedBackground)
    static let desk = Color(uiColor: .systemGroupedBackground)
}

struct PrimaryAction: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .multilineTextAlignment(.center)
            .padding(.horizontal, 16)
            .padding(.vertical, 15)
            .frame(maxWidth: .infinity, minHeight: 54)
            .foregroundStyle(enabled ? Color.white : Color.secondary)
            .background(enabled ? Color(red: 0.15, green: 0.33, blue: 0.60) :
                        Color.secondary.opacity(0.12), in: RoundedRectangle(cornerRadius: 17))
            .opacity(configuration.isPressed ? 0.76 : 1)
            .contentShape(Rectangle())
    }
}

struct BatchBar<Action: View>: View {
    let count: Int
    @ViewBuilder let action: () -> Action
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        let layout = type.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 10))
            : AnyLayout(HStackLayout(spacing: 18))
        layout {
            VStack(alignment: .leading, spacing: 2) {
                Text("selection.selected").font(.caption).foregroundStyle(.secondary)
                HStack(alignment: .firstTextBaseline, spacing: 3) {
                    Text(verbatim: "\(count)").font(.title2.bold())
                    Text(verbatim: "/ 200").font(.footnote).foregroundStyle(.secondary)
                }.monospacedDigit()
            }.fixedSize().accessibilityElement(children: .combine)
            action().buttonStyle(PrimaryAction()).disabled(count == 0)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 12)
        .background(.regularMaterial)
    }
}

struct LectureMark: View {
    var body: some View {
        HStack(spacing: 7) {
            Image(systemName: "photo.stack.fill").foregroundStyle(Color.lectureBlue)
            Text("app.title").font(.headline)
        }
    }
}

/// A small on-device cover. Decode only the first page, at preview resolution.
struct LectureCover: View {
    let url: URL?
    @State private var cover: UIImage?

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 15)
                .fill(Color.lectureBlue.opacity(0.32))
                .rotationEffect(.degrees(-11)).offset(x: -16, y: 2)
            RoundedRectangle(cornerRadius: 15)
                .fill(Color.lectureBlue)
                .rotationEffect(.degrees(9)).offset(x: 13, y: 3)
            ZStack {
                RoundedRectangle(cornerRadius: 15).fill(Color.paper)
                if let cover {
                    Image(uiImage: cover).resizable().scaledToFit()
                        .padding(8)
                } else {
                    Image(systemName: "photo.on.rectangle.angled")
                        .font(.system(size: 42, weight: .medium))
                        .foregroundStyle(Color.lectureBlue)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: 15))
            .shadow(color: .black.opacity(0.14), radius: 10, y: 5)
        }
        .frame(width: 162, height: 119)
        .padding(.vertical, 22)
        .accessibilityHidden(true)
        .task(id: url) {
            cover = nil
            guard let url else { return }
            let image = await Task.detached(priority: .utility) { () -> UIImage? in
                guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
                let options: [CFString: Any] = [
                    kCGImageSourceCreateThumbnailFromImageAlways: true,
                    kCGImageSourceCreateThumbnailWithTransform: true,
                    kCGImageSourceThumbnailMaxPixelSize: 512
                ]
                guard let thumbnail = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
                else { return nil }
                return UIImage(cgImage: thumbnail)
            }.value
            if !Task.isCancelled { cover = image }
        }
    }
}
