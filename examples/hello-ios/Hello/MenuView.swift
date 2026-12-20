import SwiftUI

/// The first screen: today's coffee and two ways on.
struct MenuView: View {
    var body: some View {
        VStack(spacing: 20) {
            Text("☕️")
                .font(.system(size: 72))
            Text("Hello Café")
                .font(.largeTitle.bold())
            Text("Fresh coffee, every morning.")
                .foregroundStyle(.secondary)

            VStack(alignment: .leading, spacing: 6) {
                Text("Today's coffee")
                    .font(.headline)
                Text("Flat white with oat milk")
                Text("$4.50")
                    .foregroundStyle(.brown)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding()
            .background(.brown.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))

            NavigationLink("Order a coffee") {
                OrderView()
            }
            .buttonStyle(.borderedProminent)
            .tint(.brown)

            NavigationLink("About us") {
                AboutView()
            }
            .buttonStyle(.bordered)

            Spacer()
        }
        .padding(24)
    }
}
