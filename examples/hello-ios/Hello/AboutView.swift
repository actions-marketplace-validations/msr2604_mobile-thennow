import SwiftUI

/// Who we are and when we are open.
struct AboutView: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("A small café on the corner, since 2026.")
            Text("Open every day, 7 to 3.")
                .foregroundStyle(.secondary)
            Spacer()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(24)
        .navigationTitle("About")
    }
}
