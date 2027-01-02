import SwiftUI

/// Sign in with a 6-digit code sent to an email on the allow-list, as on the web.
struct SignInView: View {
    @Environment(AppModel.self) private var model
    @State private var email = ""
    @State private var code = ""
    @State private var codeSent = false
    @State private var working = false
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("See where your money goes")
                        .font(.title2.bold())
                    Text("Take a photo of a shop receipt, and SpendLens reads it, checks that it adds up, and keeps your spending in one place.")
                        .foregroundStyle(.secondary)
                }

                if codeSent {
                    Section("Enter the code") {
                        Text("If \(email) is on the list, a 6-digit code is on its way. It works for 10 minutes.")
                        TextField("6-digit code", text: $code)
                            .keyboardType(.numberPad)
                            .textContentType(.oneTimeCode)
                        Button("Sign in") {
                            Task { await verify() }
                        }
                        .disabled(working || code.count != 6)
                        Button("Use another email") {
                            codeSent = false
                            code = ""
                        }
                    }
                } else {
                    Section {
                        TextField("Your email", text: $email)
                            .keyboardType(.emailAddress)
                            .textContentType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        Button("Send code") {
                            Task { await sendCode() }
                        }
                        .disabled(working || !email.contains("@"))
                    } header: {
                        Text("Sign in with a code sent to your email")
                    } footer: {
                        Text("SpendLens is invite-only for now.")
                    }
                }

                if let problem = problem ?? model.problem {
                    Section {
                        Text(problem)
                            .foregroundStyle(.red)
                    }
                }
            }
            .navigationTitle("SpendLens")
        }
    }

    private func sendCode() async {
        working = true
        problem = nil
        defer { working = false }
        do {
            email = email.trimmingCharacters(in: .whitespaces)
            try await model.sendCode(to: email)
            codeSent = true
        } catch {
            problem = error.localizedDescription
        }
    }

    private func verify() async {
        working = true
        problem = nil
        defer { working = false }
        do {
            try await model.verify(email: email, code: code)
        } catch {
            problem = error.localizedDescription
        }
    }
}
