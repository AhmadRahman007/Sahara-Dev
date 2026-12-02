"""Category order is also the model output order."""
INFLOWS = tuple("salary business_receipt bank_profit dividend asset_sale_proceeds gift_received loan_received foreign_remittance refund other_in".split())
OUTFLOWS = tuple("household_expense utility_bill tax_paid zakat donation asset_purchase gift_given loan_given_or_repaid investment cash_withdrawal other_out".split())
CATEGORIES = INFLOWS + OUTFLOWS + ("own_transfer",)
