import SwiftUI

@main
struct SpendLensApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(model)
                .tint(Color(red: 0.06, green: 0.46, blue: 0.43))
        }
    }
}
