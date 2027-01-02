import SwiftUI

/// The sign-in screen until someone signs in on this iPhone, then the home screen.
struct ContentView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.signedIn {
            HomeView()
        } else {
            SignInView()
        }
    }
}
