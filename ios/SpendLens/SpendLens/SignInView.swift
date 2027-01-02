import SwiftUI

/// Sign in with a 6-digit code sent to an email on the allow-list, as on the web.
/// Someone who isn't on the list yet can ask to join, which emails the owner.
struct SignInView: View {
    @Environment(AppModel.self) private var model
    @State private var step = Step.email
    @State private var email = ""
    @State private var code = ""
    @State private var name = ""
    @State private var working = false
    @State private var joinSent = false
    @State private var problem: String?
    @FocusState private var focused: Field?

    private enum Step { case email, code, join }
    private enum Field { case email, code, name }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    HStack(spacing: 14) {
                        Image("Logo")
                            .resizable()
                            .frame(width: 56, height: 56)
                        VStack(alignment: .leading, spacing: 4) {
                            Text("See where your money goes")
                                .font(.headline)
                            Text("Photograph a shop receipt. SpendLens reads it, checks that it adds up, and keeps your spending in one place.")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .padding(.vertical, 4)
                }

                switch step {
                case .email:
                    emailStep
                case .code:
                    codeStep
                case .join:
                    joinStep
                }

                if let problem = problem ?? model.problem {
                    Section {
                        Text(problem)
                            .foregroundStyle(.red)
                    }
                }
            }
            .navigationTitle("SpendLens")
            .onAppear { focused = .email }
        }
    }

    // Step 1: the email, then one clear button. Return on the keyboard sends it too.
    @ViewBuilder
    private var emailStep: some View {
        Section {
            emailField
                .submitLabel(.send)
                .onSubmit { Task { await sendCode() } }
        } header: {
            Text("Your email")
        } footer: {
            Text("We email you a 6-digit code to sign in. There's no password.")
        }

        Section {
            mainButton(working ? "Sending..." : "Email me a code", enabled: looksLikeEmail) {
                Task { await sendCode() }
            }
        }

        Section {
            Button("Ask to join") {
                problem = nil
                joinSent = false
                step = .join
            }
        } header: {
            Text("New to SpendLens?")
        } footer: {
            Text("SpendLens is invite-only for now. Ask, and the owner adds your email.")
        }
    }

    // Step 2: the code. It signs in by itself once all 6 digits are typed.
    @ViewBuilder
    private var codeStep: some View {
        Section {
            TextField("6-digit code", text: $code)
                .keyboardType(.numberPad)
                .textContentType(.oneTimeCode)
                .font(.title3.monospacedDigit())
                .focused($focused, equals: .code)
                .onChange(of: code) { _, typed in
                    let digits = String(typed.filter(\.isNumber).prefix(6))
                    if digits != typed {
                        code = digits
                        return
                    }
                    if digits.count == 6 {
                        Task { await verify() }
                    }
                }
        } header: {
            Text("Enter the code")
        } footer: {
            Text("If \(email) is on the list, the code is on its way and works for 10 minutes. It can take a minute, so check spam too.")
        }

        Section {
            mainButton(working ? "Signing in..." : "Sign in", enabled: code.count == 6) {
                Task { await verify() }
            }
        }

        Section {
            Button("Send a new code") {
                Task { await sendCode() }
            }
            .disabled(working)
            Button("Use another email") {
                code = ""
                problem = nil
                step = .email
            }
        }
    }

    // Asking to join: a name and an email go to the owner.
    @ViewBuilder
    private var joinStep: some View {
        if joinSent {
            Section {
                Text("Thanks. Your request is on its way to the owner, who will add your email and let you know. Then sign in here.")
            }
        } else {
            Section {
                TextField("Your name", text: $name)
                    .textContentType(.name)
                    .submitLabel(.next)
                    .focused($focused, equals: .name)
                    .onSubmit { focused = .email }
                emailField
                    .submitLabel(.send)
                    .onSubmit { Task { await askToJoin() } }
            } header: {
                Text("Ask to join SpendLens")
            } footer: {
                Text("The owner gets an email with your name and email address.")
            }

            Section {
                mainButton(working ? "Sending..." : "Send request", enabled: looksLikeEmail) {
                    Task { await askToJoin() }
                }
            }
        }

        Section {
            Button("Back to sign in") {
                problem = nil
                step = .email
            }
        }
    }

    private var emailField: some View {
        TextField("you@example.com", text: $email)
            .keyboardType(.emailAddress)
            .textContentType(.emailAddress)
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled()
            .focused($focused, equals: .email)
    }

    /// A full-width teal button, greyed out until it can be used.
    private func mainButton(_ title: String, enabled: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.headline)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
        }
        .buttonStyle(.borderedProminent)
        .disabled(!enabled || working)
        .listRowInsets(EdgeInsets())
        .listRowBackground(Color.clear)
    }

    private var looksLikeEmail: Bool {
        let trimmed = email.trimmingCharacters(in: .whitespaces)
        return trimmed.contains("@") && trimmed.contains(".")
    }

    private func sendCode() async {
        guard looksLikeEmail, !working else { return }
        working = true
        problem = nil
        model.problem = nil
        defer { working = false }
        do {
            email = email.trimmingCharacters(in: .whitespaces).lowercased()
            try await model.sendCode(to: email)
            code = ""
            step = .code
            focused = .code
        } catch {
            problem = error.localizedDescription
        }
    }

    private func verify() async {
        guard code.count == 6, !working else { return }
        working = true
        problem = nil
        defer { working = false }
        do {
            try await model.verify(email: email, code: code)
        } catch {
            problem = error.localizedDescription
            code = ""
        }
    }

    private func askToJoin() async {
        guard looksLikeEmail, !working else { return }
        working = true
        problem = nil
        defer { working = false }
        do {
            email = email.trimmingCharacters(in: .whitespaces).lowercased()
            try await model.askToJoin(email: email, name: name.trimmingCharacters(in: .whitespaces))
            joinSent = true
        } catch {
            problem = error.localizedDescription
        }
    }
}
