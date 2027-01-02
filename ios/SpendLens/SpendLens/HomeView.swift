import PhotosUI
import SwiftUI
import UIKit

/// This month's figures, adding a receipt, spend by kind and by month, the receipts and
/// the CSV download: the same things as the web page.
struct HomeView: View {
    @Environment(AppModel.self) private var model
    @State private var photo: PhotosPickerItem?
    @State private var showCamera = false
    @State private var editingBudget = false
    @State private var budgetText = ""
    @State private var toDelete: Receipt?
    @State private var csvFile: URL?
    @State private var confirmingDeleteAccount = false

    var body: some View {
        NavigationStack {
            List {
                figuresSection
                addSection
                kindsSection
                monthsSection
                receiptsSection
                downloadSection
                accountSection
            }
            .navigationTitle("SpendLens")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Sign out") {
                        model.signOut()
                    }
                }
            }
            .refreshable {
                await model.refresh()
            }
            .task {
                await model.refresh()
            }
            .onChange(of: photo) { _, item in
                Task { await load(item) }
            }
            .onChange(of: model.receipts.count) { _, _ in
                csvFile = nil
            }
            .sheet(isPresented: $showCamera) {
                CameraView { image in
                    Task { await model.upload(image: image) }
                }
                .ignoresSafeArea()
            }
            .confirmationDialog(
                "Delete this receipt?",
                isPresented: deleting,
                titleVisibility: .visible,
                presenting: toDelete
            ) { receipt in
                Button("Delete \(receipt.merchant), \(Money.text(receipt.total))", role: .destructive) {
                    Task { await model.delete(receipt) }
                }
            } message: { _ in
                Text("This removes the receipt and its photo from SpendLens, on the web too.")
            }
            .alert("Delete your account?", isPresented: $confirmingDeleteAccount) {
                Button("Delete my account", role: .destructive) {
                    Task { await model.deleteAccount() }
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("All your receipts, their photos and your budget are deleted, on the web too. This can't be undone.")
            }
            .alert("Monthly budget", isPresented: $editingBudget) {
                TextField("Rupees, like 5000", text: $budgetText)
                    .keyboardType(.numberPad)
                Button("Save") {
                    Task { await model.setBudget(budgetText) }
                }
                if model.budget?.monthly != nil {
                    Button("Remove budget", role: .destructive) {
                        Task { await model.removeBudget() }
                    }
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("How much you want to spend in a month, in rupees.")
            }
        }
    }

    // Spent this month, its receipts, and what the budget leaves.

    private var figuresSection: some View {
        Section {
            figures
        } footer: {
            if !model.who.isEmpty {
                Text("Signed in as \(model.who)")
            }
        }
    }

    @ViewBuilder
    private var figures: some View {
        if let budget = model.budget {
            LabeledContent("Spent this month", value: Money.text(budget.spent))
            LabeledContent("Receipts this month", value: "\(receiptsThisMonth)")
            if budget.monthly == nil {
                LabeledContent("Monthly budget", value: "Not set")
                Button("Set budget") {
                    budgetText = ""
                    editingBudget = true
                }
            } else {
                let over = budget.state == "over"
                LabeledContent(
                    over ? "Over budget by" : "Left in budget",
                    value: Money.text(over ? budget.overBy : budget.left)
                )
                .foregroundStyle(color(for: budget.state))
                ProgressView(value: Double(min(budget.percent ?? 0, 100)), total: 100)
                    .tint(color(for: budget.state))
                Button("Change budget") {
                    budgetText = ""
                    editingBudget = true
                }
            }
        } else {
            ProgressView()
        }
    }

    // Adding a receipt from the photos or, on a real iPhone, the camera.

    private var addSection: some View {
        Section("Add a receipt") {
            PhotosPicker(selection: $photo, matching: .images) {
                Label("Choose a photo", systemImage: "photo.on.rectangle")
            }
            .disabled(model.busy)
            if UIImagePickerController.isSourceTypeAvailable(.camera) {
                Button {
                    showCamera = true
                } label: {
                    Label("Take a photo", systemImage: "camera")
                }
                .disabled(model.busy)
            }
            if model.busy {
                ProgressView()
            }
            if let message = model.message {
                Text(message)
            }
            if let problem = model.problem {
                Text(problem)
                    .foregroundStyle(.red)
            }
            if let usage = model.usage {
                Text("\(usage.left) of \(usage.limit) uploads left today")
                    .foregroundStyle(.secondary)
            }
        }
    }

    // This month split by kind, biggest first, as on the web.

    @ViewBuilder
    private var kindsSection: some View {
        if !model.kinds.isEmpty {
            Section("This month by kind") {
                ForEach(model.kinds) { kind in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(kind.name)
                            Text(kind.orders == 1 ? "1 receipt" : "\(kind.orders) receipts")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Text(Money.text(kind.total))
                            .monospacedDigit()
                    }
                }
            }
        }
    }

    private var monthsSection: some View {
        Section("Spend by month") {
            ForEach(model.months) { month in
                HStack {
                    Text(Dates.monthName(month.month))
                    Spacer()
                    Text(Money.text(month.total))
                        .monospacedDigit()
                }
            }
        }
    }

    // The receipts, newest first. Swipe one to the left to delete it.

    private var receiptsSection: some View {
        Section {
            if model.receipts.isEmpty {
                Text("No receipts yet. Add your first one with a photo.")
                    .foregroundStyle(.secondary)
            }
            ForEach(model.receipts) { receipt in
                ReceiptRow(receipt: receipt)
                    .swipeActions {
                        Button("Delete", role: .destructive) {
                            toDelete = receipt
                        }
                    }
            }
        } header: {
            Text("Receipts")
        } footer: {
            if !model.receipts.isEmpty {
                Text("Swipe a receipt to the left to delete it.")
            }
        }
    }

    // The receipts as a CSV file, shown once there is a receipt, as on the web.

    @ViewBuilder
    private var downloadSection: some View {
        if !model.receipts.isEmpty {
            Section {
                if let csvFile {
                    ShareLink(item: csvFile) {
                        Label("Share spendlens-receipts.csv", systemImage: "square.and.arrow.up")
                    }
                } else {
                    Button {
                        Task { csvFile = await model.receiptsFile() }
                    } label: {
                        Label("Get the receipts as a CSV", systemImage: "tablecells")
                    }
                }
            } header: {
                Text("Download")
            } footer: {
                Text("One row per receipt, for Excel or Google Sheets.")
            }
        }
    }

    // The privacy policy, and deleting the account with everything in it.
    private var accountSection: some View {
        Section {
            Link(destination: Server.base.appending(path: "privacy")) {
                Label("Privacy policy", systemImage: "hand.raised")
            }
            Button(role: .destructive) {
                confirmingDeleteAccount = true
            } label: {
                Label("Delete my account", systemImage: "trash")
            }
        } header: {
            Text("Your account")
        } footer: {
            Text("Deleting your account deletes all your receipts, their photos and your budget, on the web too.")
        }
    }

    private var deleting: Binding<Bool> {
        Binding(
            get: { toDelete != nil },
            set: { if !$0 { toDelete = nil } }
        )
    }

    private var receiptsThisMonth: Int {
        model.months.first { $0.month == model.budget?.month }?.orders ?? 0
    }

    /// Orange from 80% of the budget, red past it, as on the web.
    private func color(for state: String?) -> Color {
        switch state {
        case "over": .red
        case "near": .orange
        default: .primary
        }
    }

    private func load(_ item: PhotosPickerItem?) async {
        guard let item else { return }
        photo = nil
        guard let data = try? await item.loadTransferable(type: Data.self),
              let image = UIImage(data: data)
        else {
            model.problem = "That photo couldn't be read."
            return
        }
        await model.upload(image: image)
    }
}

/// One receipt: the shop and total, then the date and kind.
private struct ReceiptRow: View {
    let receipt: Receipt

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(receipt.merchant)
                    .font(.headline)
                Spacer()
                Text(Money.text(receipt.total))
                    .monospacedDigit()
            }
            Text("\(receipt.date) · \(receipt.kindName)")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }
}
