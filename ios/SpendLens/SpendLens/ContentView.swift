import SwiftUI

/// The sign-in screen until someone signs in on this iPhone. The home screen comes next.
struct ContentView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.signedIn {
            VStack(spacing: 12) {
                Text("Signed in")
                    .font(.title2.bold())
                Button("Sign out") {
                    model.signOut()
                }
            }
        } else {
            SignInView()
        }
    }
}
