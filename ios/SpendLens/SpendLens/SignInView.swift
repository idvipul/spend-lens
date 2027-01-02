import SwiftUI

/// Sign in with a 6-digit code sent to an email on the allow-list, or with an access key,
/// as on the web. Someone who isn't on the list yet can ask to join, which emails the owner.
struct SignInView: View {
    @Environment(AppModel.self) private var model
    @State private var step = Step.email
    @State private var email = ""
    @State private var code = ""
    @State private var name = ""
    @State private var key = ""
    @State private var working = false
    @State private var joinSent = false
    @State private var problem: String?
    @FocusState private var focused: Field?

    private enum Step { case email, code, join, key }
    private enum Field { case email, code, name, key }

    var body: some View {
        NavigationStack {
            Form {
                welcome

                switch step {
                case .email:
                    emailStep
                case .code:
                    codeStep
                case .join:
                    joinStep
                case .key:
                    keyStep
                }

                if let problem = problem ?? model.problem {
                    Section {
                        Text(problem)
                            .foregroundStyle(.red)
                    }
                }

                if let notice = model.notice {
                    Section {
                        Text(notice)
                    }
                }
            }
            .navigationTitle("SpendLens")
            .toolbar {
                if step != .email {
                    ToolbarItem(placement: .topBarLeading) {
                        Button {
                            back()
                        } label: {
                            HStack(spacing: 4) {
                                Image(systemName: "chevron.backward")
                                Text("Back")
                            }
                        }
                    }
                }
            }
            .onAppear { focused = .email }
        }
    }

    /// What SpendLens does, in the same words as the web page.
    private var welcome: some View {
        Section {
            HStack(alignment: .top, spacing: 14) {
                Image("Logo")
                    .resizable()
                    .frame(width: 56, height: 56)
                VStack(alignment: .leading, spacing: 4) {
                    Text("See where your money goes")
                        .font(.headline)
                    Text("Take a photo of a shop receipt or upload an order invoice. SpendLens reads it, checks that it adds up, and keeps your spending in one place.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(.vertical, 4)
            point("chart.bar", "Spend by month and by kind:", "shops, bills, food delivery and more.")
            point("gauge.with.needle", "A monthly budget:", "the bar turns orange as you get close.")
            point("lock", "Only yours:", "each person sees only their own receipts.")
        }
    }

    private func point(_ symbol: String, _ title: String, _ text: String) -> some View {
        Label {
            Text("\(Text(title).bold()) \(text)")
                .font(.subheadline)
        } icon: {
            Image(systemName: symbol)
                .foregroundStyle(.tint)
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
            Text("Sign in with your email")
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
            Button("Use an access key instead") {
                problem = nil
                step = .key
                focused = .key
            }
            Link("Privacy policy", destination: Server.base.appending(path: "privacy"))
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
            Text("If \(email) is on the list, the code is on its way and works for 10 minutes. It can take a minute, so check spam too. You can get one code a minute and 5 a day.")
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
    }

    // An access key from the owner, as on the web.
    @ViewBuilder
    private var keyStep: some View {
        Section {
            SecureField("Access key", text: $key)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.go)
                .focused($focused, equals: .key)
                .onSubmit { Task { await useKey() } }
        } header: {
            Text("Use an access key")
        } footer: {
            Text("Only if the owner gave you a key. It stays on this iPhone, in its Keychain.")
        }

        Section {
            mainButton(working ? "Signing in..." : "Sign in", enabled: !key.trimmingCharacters(in: .whitespaces).isEmpty) {
                Task { await useKey() }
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

    private func back() {
        problem = nil
        code = ""
        key = ""
        step = .email
        focused = .email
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

    private func useKey() async {
        guard !key.trimmingCharacters(in: .whitespaces).isEmpty, !working else { return }
        working = true
        problem = nil
        model.problem = nil
        defer { working = false }
        do {
            try await model.signIn(key: key)
            key = ""
        } catch {
            problem = error.localizedDescription
        }
    }
}
