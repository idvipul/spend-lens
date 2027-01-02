import PhotosUI
import SwiftUI
import UIKit

/// This month's figures, adding a receipt, spend by month and the receipts.
struct HomeView: View {
    @Environment(AppModel.self) private var model
    @State private var photo: PhotosPickerItem?
    @State private var showCamera = false
    @State private var editingBudget = false
    @State private var budgetText = ""

    var body: some View {
        NavigationStack {
            List {
                Section {
                    figures
                } footer: {
                    if !model.who.isEmpty {
                        Text("Signed in as \(model.who)")
                    }
                }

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

                Section("Receipts") {
                    if model.receipts.isEmpty {
                        Text("No receipts yet. Add your first one with a photo.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(model.receipts) { receipt in
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(receipt.merchant)
                                    .font(.headline)
                                Spacer()
                                Text(Money.text(receipt.total))
                                    .monospacedDigit()
                            }
                            Text(receipt.date)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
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
            .sheet(isPresented: $showCamera) {
                CameraView { image in
                    Task { await model.upload(image: image) }
                }
                .ignoresSafeArea()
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

    /// Spent this month, its receipts, and what the budget leaves.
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
