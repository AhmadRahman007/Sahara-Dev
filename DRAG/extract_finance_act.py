import camelot

tables = camelot.read_pdf(
    "source_docs2026-08/finance_act_2026.pdf",
    pages="all",
    flavor="lattice"
)

print(f"Found {len(tables)} tables")

for i, t in enumerate(tables):
    print(f"\n--- Table {i} (page {t.page}) ---")
    print(t.df.head())
