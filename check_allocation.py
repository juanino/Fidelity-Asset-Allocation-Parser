"""
Asset Allocation Analysis Tool

Analyzes asset allocation from a Fidelity Excel export file, outputs summary tables, and logs all stdout to history.log with timestamps.
"""
import sys
import os
import argparse
import json
import datetime
import atexit
import pandas as pd
from rich.console import Console
from rich.table import Table
from pdf_report import generate_pdf

def print_usage():
    """Print usage information and exit."""
    print("\nUsage: python check_allocation.py [--account ACCOUNT [ACCOUNT ...]]\n")
    print("This tool analyzes asset allocation from a Fidelity Excel export file.")
    print("\nRequired files:")
    print("  - config.json: Configuration file containing excel_filename and cash_symbols")
    print("  - Excel file: The asset allocation export file specified in config.json\n")
    print("Options:")
    print("  --account ACCOUNT [ACCOUNT ...]  Analyze specific account(s) only")
    print("                                   Example: --account *1234 *5678\n")
    print("Example config.json format:")
    print("  {\"excel_filename\": \"AssetAllocation.xls\", \"cash_symbols\": [\"SPAXX\", \"FCASH\"]}\n")
    sys.exit(1)

# Load configuration
try:
    with open('config.json', 'r', encoding='utf-8') as f:
        config = json.load(f)
except FileNotFoundError:
    print("\nError: config.json file not found in the current directory.", file=sys.stderr)
    print_usage()
except json.JSONDecodeError as e:
    print(f"\nError: Failed to parse config.json: {e}", file=sys.stderr)
    print_usage()

# Validate configuration
try:
    excel_filename = config['excel_filename']
    cash_symbols = config['cash_symbols']
except KeyError as e:
    print(f"\nError: Missing required key in config.json: {e}", file=sys.stderr)
    print_usage()

# Check if Excel file exists
if not os.path.isfile(excel_filename):
    print(f"\nError: Excel file '{excel_filename}' not found.", file=sys.stderr)
    print("Please ensure the file exists in the current directory.", file=sys.stderr)
    print(f"Current directory: {os.getcwd()}\n", file=sys.stderr)
    print_usage()


def _clean_account_id(account_id):
    """Normalize account IDs for consistent nickname and CLI matching."""
    clean_id = str(account_id).strip().replace('*', '')
    if clean_id.isdigit():
        clean_id = clean_id.lstrip('0') or '0'
    return clean_id


def _match_csv_accounts(reference, csv_account_ids, allow_numeric_suffix=False):
    """Match an account ID or a masked numeric suffix against CSV accounts."""
    reference = reference.strip()
    suffix = reference.lstrip('*')
    masked = reference.startswith('*') and suffix.isdigit()
    if not masked:
        exact = [account for account in csv_account_ids
                 if _clean_account_id(account) == _clean_account_id(reference)]
        if exact or not (allow_numeric_suffix and reference.isdigit()):
            return exact
    return [account for account in csv_account_ids if account.endswith(suffix)]


# Load account nicknames (optional)
account_nicknames = {}
account_types = {}
# Convenience maps that match on cleaned account ids (asterisks removed)
account_nicknames_clean = {}
account_types_clean = {}
try:
    with open('account_nicknames.json', 'r', encoding='utf-8') as f:
        nicknames_data = json.load(f)
        account_nicknames_raw = nicknames_data.get('nicknames', {})

        # Support both old format (string) and new format (dict with name and type)
        for nickname_id, nickname_value in account_nicknames_raw.items():
            if isinstance(nickname_value, dict):
                # New format: {"name": "...", "type": "taxable|roth|tax-deferred"}
                account_nicknames[nickname_id] = nickname_value.get('name', nickname_id)
                account_types[nickname_id] = nickname_value.get('type', 'unknown')
            else:
                # Old format: just a string nickname
                account_nicknames[nickname_id] = nickname_value
                account_types[nickname_id] = 'unknown'

            # Populate cleaned lookup (remove asterisks)
            normalized_nickname_id = _clean_account_id(nickname_id)
            account_nicknames_clean[normalized_nickname_id] = account_nicknames[nickname_id]
            account_types_clean[normalized_nickname_id] = account_types[nickname_id]
except FileNotFoundError:
    pass  # Nicknames file is optional
except json.JSONDecodeError as e:
    print(f"\nWarning: Failed to parse account_nicknames.json: {e}", file=sys.stderr)
    print("Continuing without nicknames.\n", file=sys.stderr)

def get_account_display_name(account_id, include_type=False):
    """Get the display name for an account, using nickname if available.

    Args:
        account_id: The account ID to look up
        include_type: If True, append the account type in brackets

    Returns:
        Display name with optional type information
    """
    clean_id = _clean_account_id(account_id)

    # Try exact match first, then fall back to cleaned match
    nickname = account_nicknames.get(account_id)
    account_type = account_types.get(account_id, 'unknown')  # pylint: disable=redefined-outer-name
    if nickname is None and clean_id in account_nicknames_clean:
        nickname = account_nicknames_clean.get(clean_id)
        account_type = account_types_clean.get(clean_id, account_type)

    if nickname is None:
        nickname = clean_id

    if include_type and account_type != 'unknown':
        return f"{nickname} ({clean_id}) [{account_type}]"
    if account_type != 'unknown' and account_id in account_nicknames:
        return f"{nickname} ({clean_id}) [{account_type}]"
    if account_id in account_nicknames or clean_id in account_nicknames_clean:
        return f"{nickname} ({clean_id})"
    return clean_id


def get_account_type(account_id):
    """Return account type using exact or cleaned id lookup."""
    clean_id = _clean_account_id(account_id)
    if account_id in account_types:
        return account_types[account_id]
    if clean_id in account_types_clean:
        return account_types_clean[clean_id]
    return 'unknown'


# Set up command-line argument parser
parser = argparse.ArgumentParser(description='Analyze asset allocation from Excel file')
parser.add_argument('--account', type=str, nargs='+', default=None, help='Specify account(s) to analyze (default: all accounts). Use: --account *1234 or --account *1234 *5678')
args = parser.parse_args()

# Setup history log: capture stdout to a timestamped history.log (append mode)
HISTORY_PATH = 'history.log'

class TimestampedTee:
    """Write stdout to both terminal and a file, prefixing each line in the file with a timestamp."""
    def __init__(self, filepath):
        """Initialize tee with file path."""
        self.terminal = sys.stdout
        self._buf = ''
        self.filepath = filepath
        self.file = open(self.filepath, 'a', encoding='utf-8')

    def write(self, message):
        """Write message to terminal and to file with timestamp."""
        try:
            self.terminal.write(message)
        except (OSError, IOError) as err:
            print(f"Terminal write error: {err}", file=sys.__stderr__)
        text = self._buf + message
        lines = text.splitlines(True)
        if lines:
            for part in lines[:-1]:
                ts = datetime.datetime.now().isoformat(sep=' ', timespec='seconds')
                self.file.write(f"{ts} {part}")
            if lines[-1].endswith('\n'):
                ts = datetime.datetime.now().isoformat(sep=' ', timespec='seconds')
                self.file.write(f"{ts} {lines[-1]}")
                self._buf = ''
            else:
                self._buf = lines[-1]

    def flush(self):
        """Flush both terminal and file."""
        try:
            self.terminal.flush()
        except (OSError, IOError) as err:
            print(f"Terminal flush error: {err}", file=sys.__stderr__)
        try:
            if self.file and not self.file.closed:
                self.file.flush()
        except (OSError, IOError) as err:
            print(f"File flush error: {err}", file=sys.__stderr__)

    def close(self):
        """Flush buffer and close file."""
        if self._buf:
            ts = datetime.datetime.now().isoformat(sep=' ', timespec='seconds')
            self.file.write(f"{ts} {self._buf}\n")
            self._buf = ''
        try:
            self.file.close()
        except (OSError, IOError) as err:
            print(f"File close error: {err}", file=sys.__stderr__)

# Replace sys.stdout with the tee so all prints go to history.log as well
tee = TimestampedTee(HISTORY_PATH)
sys.stdout = tee

# Create rich console for formatted output
console = Console(file=sys.stdout, force_terminal=True)

# Ensure file is closed at exit and stdout restored
def _cleanup():
    """Flush and close the tee at exit."""
    try:
        tee.flush()
        tee.close()
    except (OSError, IOError) as err:
        print(f"Cleanup error: {err}", file=sys.__stderr__)

atexit.register(_cleanup)

def _parse_currency(value):
    """Convert a formatted currency string to a float."""
    if pd.isna(value):
        return 0.0
    text = str(value).strip().replace('$', '').replace(',', '')
    if text in ('', '--', '-'):
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _parse_percentage(value):
    """Convert a percentage string or number to a percentage value."""
    if pd.isna(value):
        return 0.0
    text = str(value).strip().replace('%', '').replace(',', '')
    if text in ('', '--', '-'):
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def read_asset_allocation(filename):
    """Read a Fidelity XLS/XLSX or CSV asset-allocation export."""
    suffix = os.path.splitext(filename)[1].lower()

    if suffix == '.csv':
        data = pd.read_csv(filename, encoding='utf-8-sig', dtype={'Account': str})
        data.columns = [str(col).strip() for col in data.columns]

        required_columns = {'Symbol', 'Description', 'Account', 'Total Value'}
        missing_columns = required_columns.difference(data.columns)
        if missing_columns:
            raise ValueError(
                f"CSV is missing required columns: {', '.join(sorted(missing_columns))}"
            )

        data = data.dropna(subset=['Symbol', 'Account', 'Total Value'])
        data = data[data['Symbol'].astype(str).str.strip() != '']

        column_aliases = {'Short Term': 'Short_term'}
        allocation_columns = [
            'Domestic Stock', 'Foreign Stock', 'Bonds', 'Short_term',
            'Unknown', 'Other', 'Convertibles', 'Preferred'
        ]

        data = data.rename(columns=column_aliases)
        for column in allocation_columns:
            if column not in data.columns:
                data[column] = 0.0

        data['Total Value'] = data['Total Value'].apply(_parse_currency)
        for column in allocation_columns:
            percentage = data[column].apply(_parse_percentage)
            data[column] = percentage / 100.0 * data['Total Value']

        data['Account'] = data['Account'].astype(str).str.strip()
        data = data[['Symbol', 'Description', 'Account'] + allocation_columns].copy()
        return data

    data = pd.read_excel(filename)
    if len(data) == 0:
        raise ValueError('The Excel file contains no data')

    data.columns = data.iloc[0]
    data = data.iloc[1:].reset_index(drop=True)
    data.columns = [str(col).strip() for col in data.columns]
    data = data.dropna(subset=['Symbol'])
    data = data[data['Account'].astype(str).str.strip().str.lower() != 'subtotal']
    return data


# Read the asset-allocation export into a pandas dataframe
try:
    df = read_asset_allocation(excel_filename)
except (FileNotFoundError, PermissionError, ValueError, ImportError) as e:
    print(f"\nError: Failed to read input file '{excel_filename}': {e}", file=sys.stderr)
    sys.exit(1)

df_original = df.copy()
is_csv = os.path.splitext(excel_filename)[1].lower() == '.csv'
if is_csv:
    csv_accounts = df['Account'].dropna().unique().tolist()
    resolved_nicknames = {}
    resolved_types = {}
    for configured_id, configured_nickname in account_nicknames.items():
        matches = _match_csv_accounts(configured_id, csv_accounts)
        if len(matches) > 1:
            print(f"Error: Account nickname '{configured_id}' is ambiguous; "
                  "use a full account ID in account_nicknames.json.", file=sys.stderr)
            sys.exit(1)
        if matches:
            matched_id = matches[0]
            if matched_id in resolved_nicknames:
                print("Error: Multiple nickname entries match the same CSV account; "
                      "keep only one entry per account.", file=sys.stderr)
                sys.exit(1)
            resolved_nicknames[matched_id] = configured_nickname
            resolved_types[matched_id] = account_types[configured_id]
    account_nicknames = resolved_nicknames
    account_types = resolved_types
    account_nicknames_clean = {}
    account_types_clean = {}

# Filter by account if specified
if args.account:
    if is_csv:
        selected_accounts = set()
        for requested_account in args.account:
            matches = _match_csv_accounts(requested_account, csv_accounts, allow_numeric_suffix=True)
            if not matches:
                print(f"Error: Account '{requested_account}' was not found in the CSV.", file=sys.stderr)
                sys.exit(1)
            if len(matches) > 1:
                print(f"Error: Account '{requested_account}' is ambiguous; "
                      "use a full account ID.", file=sys.stderr)
                sys.exit(1)
            selected_accounts.add(matches[0])
        df = df[df['Account'].isin(selected_accounts)]
    else:
        account_patterns = [_clean_account_id(acc) for acc in args.account]
        df = df[df['Account'].map(_clean_account_id).isin(account_patterns)]
    print(f"Analyzing accounts: {', '.join(args.account)}")
    print("=" * 120)
else:
    print("Analyzing all accounts")
    print("=" * 120)

print()

# Get the asset allocation columns (everything except Symbol, Description, and Account)
asset_columns = [
    col for col in df.columns
    if col not in ['Symbol', 'Description', 'Account', 'Quantity', 'Total Value']
]

# Convert asset allocation columns to numeric
for col in asset_columns:
    df[col] = pd.to_numeric(df[col], errors='coerce')

# Create a pivot table with asset types as columns
pivot_table = df[['Symbol', 'Description'] + asset_columns].copy()

# Display the full table
print("\nAsset Allocation Summary:")
print("=" * 120)
table = Table(title="Asset Allocation Details", show_header=True, header_style="bold magenta")
for col in pivot_table.columns:
    table.add_column(col, style="cyan" if col in ['Symbol', 'Description'] else "green")
for _, row in pivot_table.iterrows():
    table.add_row(*[str(val) for val in row])
console.print(table)

# Also create a summary showing total allocation by asset class
print(
    "\n\nTotal Allocation by Asset Class:"
)
print("=" * 70)
summary = df[asset_columns].sum()
print(summary)

# Create a detailed summary with dollars and percentages
print("\n\nDetailed Allocation Summary:")
print("=" * 70)
total_value = summary.sum()

summary_df = pd.DataFrame({
    'Asset Class': summary.index,
    'Dollars': summary.values,
    'Percentage': (summary.values / total_value * 100).round(2)
})

# Format the output nicely with rich table
table = Table(title="Detailed Allocation Summary", show_header=True, header_style="bold cyan")
table.add_column("Asset Class", style="yellow", width=20)
table.add_column("Dollars", style="green", justify="right")
table.add_column("Percentage", style="magenta", justify="right")
for _, row in summary_df.iterrows():
    table.add_row(
        row['Asset Class'],
        f"${row['Dollars']:,.2f}",
        f"{row['Percentage']:.2f}%"
    )
table.add_row("TOTAL", f"${total_value:,.2f}", "100.00%", style="bold white")
console.print(table)

# Cash positions by account and symbol
print("\n\nUninvested Money by Account and Symbol:")
print("=" * 70)

# Get cash positions from the current dataframe (could be filtered by account)
df_cash = df[df['Symbol'].isin(cash_symbols)].copy()

# Convert asset columns to numeric for cash dataframe
for col in asset_columns:
    df_cash[col] = pd.to_numeric(df_cash[col], errors='coerce')

# Calculate total value for each cash position
df_cash['Total'] = df_cash[asset_columns].sum(axis=1)

# Group by Account and Symbol, summing the totals
if len(df_cash) > 0:
    cash_by_account = df_cash.groupby(['Account', 'Symbol'])['Total'].sum().reset_index()
    cash_by_account = cash_by_account.sort_values(['Account', 'Total'], ascending=[True, False])
else:
    cash_by_account = pd.DataFrame()

# Create table
table = Table(title="Uninvested Money by Account and Symbol", show_header=True, header_style="bold cyan")
table.add_column("Account", style="yellow", width=20)
table.add_column("Symbol", style="cyan", width=10)
table.add_column("Dollars", style="green", justify="right")

if len(cash_by_account) > 0:
    for _, row in cash_by_account.iterrows():
        table.add_row(
            get_account_display_name(str(row['Account'])),
            str(row['Symbol']),
            f"${row['Total']:,.2f}"
        )
    # Add total row
    total_cash_by_account = cash_by_account['Total'].sum()
    table.add_row("TOTAL", "", f"${total_cash_by_account:,.2f}", style="bold white")
else:
    table.add_row("No cash positions", "", "", style="dim")

console.print(table)

# Cash totals by account
print("\n\nCash in Each Account:")
print("=" * 70)

if len(df_cash) > 0:
    cash_by_account_totals = df_cash.groupby('Account')['Total'].sum().reset_index()
    cash_by_account_totals = cash_by_account_totals.sort_values('Total', ascending=False)

    table = Table(title="Cash in Each Account", show_header=True, header_style="bold cyan")
    table.add_column("Account", style="yellow", width=20)
    table.add_column("Cash Amount", style="green", justify="right")

    for _, row in cash_by_account_totals.iterrows():
        table.add_row(
            get_account_display_name(str(row['Account'])),
            f"${row['Total']:,.2f}"
        )
    total_cash = cash_by_account_totals['Total'].sum()
    table.add_row("TOTAL", f"${total_cash:,.2f}", style="bold white")
    console.print(table)
else:
    print("No cash positions found")

# Detailed Allocation Minus Cash
print("\n\nDetailed Allocation Minus Cash:")
print("=" * 70)
df_minus_cash = df[~df['Symbol'].isin(cash_symbols)]
summary_minus_cash = df_minus_cash[asset_columns].sum()
total_value_minus_cash = summary_minus_cash.sum()

summary_minus_cash_df = pd.DataFrame({
    'Asset Class': summary_minus_cash.index,
    'Dollars': summary_minus_cash.values,
    'Percentage': (summary_minus_cash.values / total_value_minus_cash * 100).round(2)
})

table = Table(title="Detailed Allocation Minus Cash", show_header=True, header_style="bold cyan")
table.add_column("Asset Class", style="yellow", width=20)
table.add_column("Dollars", style="green", justify="right")
table.add_column("Percentage", style="magenta", justify="right")
for _, row in summary_minus_cash_df.iterrows():
    table.add_row(
        row['Asset Class'],
        f"${row['Dollars']:,.2f}",
        f"{row['Percentage']:.2f}%"
    )
table.add_row("TOTAL", f"${total_value_minus_cash:,.2f}", "100.00%", style="bold white")
console.print(table)

# Final table: Stock and Bonds/CDs aggregation
print("\n\nFinal Aggregated Table (Stock vs Bonds or CDs):")
print("=" * 70)

# Aggregate columns
stock_total = summary_minus_cash_df.loc[summary_minus_cash_df['Asset Class'].isin(['Domestic Stock', 'Foreign Stock']), 'Dollars'].sum()
cash_total = summary_minus_cash_df.loc[summary_minus_cash_df['Asset Class'].isin(['Bonds', 'Short_term']), 'Dollars'].sum()
other_total = summary_minus_cash_df.loc[~summary_minus_cash_df['Asset Class'].isin(['Domestic Stock', 'Foreign Stock', 'Bonds', 'Short_term']), 'Dollars'].sum()
total_agg = stock_total + cash_total + other_total

agg_df = pd.DataFrame({
    'Category': ['Stock', 'Bonds or CDs', 'Other'],
    'Dollars': [stock_total, cash_total, other_total],
    'Percentage': [round(stock_total/total_agg*100,2), round(cash_total/total_agg*100,2), round(other_total/total_agg*100,2)]
})

table = Table(title="Stock vs Bonds or CDs", show_header=True, header_style="bold cyan")
table.add_column("Category", style="yellow", width=20)
table.add_column("Dollars", style="green", justify="right")
table.add_column("Percentage", style="magenta", justify="right")
for _, row in agg_df.iterrows():
    table.add_row(
        row['Category'],
        f"${row['Dollars']:,.2f}",
        f"{row['Percentage']:.2f}%"
    )
table.add_row("TOTAL", f"${total_agg:,.2f}", "100.00%", style="bold white")
console.print(table)

# US vs International Stocks (Minus Cash)
print("\n\nUS vs International Stocks (Minus Cash):")
print("=" * 70)

# Compute US vs International based on non-cash holdings
domestic_total = float(summary_minus_cash_df.loc[summary_minus_cash_df['Asset Class'] == 'Domestic Stock', 'Dollars'].sum())
foreign_total = float(summary_minus_cash_df.loc[summary_minus_cash_df['Asset Class'] == 'Foreign Stock', 'Dollars'].sum())
us_intl_total = domestic_total + foreign_total

if us_intl_total > 0:
    US_PCT = round(domestic_total / us_intl_total * 100, 2)
    INTL_PCT = round(foreign_total / us_intl_total * 100, 2)
else:
    US_PCT = 0.0
    INTL_PCT = 0.0

us_intl_df = pd.DataFrame({
    'Category': ['US (Domestic)', 'International (Foreign)'],
    'Dollars': [domestic_total, foreign_total],
    'Percentage': [US_PCT, INTL_PCT]
})

table = Table(title="US vs International Stocks (Minus Cash)", show_header=True, header_style="bold cyan")
table.add_column("Category", style="yellow", width=28)
table.add_column("Dollars", style="green", justify="right")
table.add_column("Percentage", style="magenta", justify="right")
for _, row in us_intl_df.iterrows():
    table.add_row(
        row['Category'],
        f"${row['Dollars']:,.2f}",
        f"{row['Percentage']:.2f}%"
    )
table.add_row("TOTAL", f"${us_intl_total:,.2f}", "100.00%", style="bold white")
console.print(table)

# Display list of accounts for reference
print("\n\nAvailable Accounts:")
print("=" * 70)
print("Use --account option to analyze a specific account:")
print("Example: python check_allocation.py --account \"*1234\"")
print("=" * 70)

# Get unique accounts and their holdings
accounts = df_original['Account'].dropna().unique()
account_df = pd.DataFrame({
    'Account': accounts,
    'Account_ID': [str(acc) for acc in accounts],
    'Holdings': [len(df_original[df_original['Account'] == acc]) for acc in accounts]
})
account_df['Account_Type'] = account_df['Account_ID'].map(get_account_type)
account_df['Account'] = account_df['Account_ID'].map(get_account_display_name)

table = Table(title="Available Accounts", show_header=True, header_style="bold cyan")
table.add_column("Account", style="yellow", width=25)
table.add_column("Type", style="magenta", width=12)
table.add_column("Holdings", style="green", justify="right")
for _, row in account_df.iterrows():
    table.add_row(row['Account'], row['Account_Type'], str(int(row['Holdings'])))
console.print(table)

print("\nAccounts by Type:")
print("=" * 70)
table = Table(title="Accounts by Type", show_header=True, header_style="bold cyan")
table.add_column("Type", style="magenta")
table.add_column("Account", style="yellow")
table.add_column("Count", style="green", justify="right")
for group_type, account_group in account_df.groupby('Account_Type', dropna=False):
    table.add_row(str(group_type), "", str(len(account_group)), style="bold")
    for account_name in account_group['Account']:
        table.add_row("", str(account_name), "")
table.add_row("TOTAL", "", str(len(account_df)), style="bold white")
console.print(table)

# ===== ASSET LOCATION TABLE (Tax Efficiency Planning) =====
print("\n\nAsset Location (Tax Efficiency Planning):")
print("=" * 70)

# Create a copy of the working dataframe for asset location analysis
df_for_location = df.copy()
for col in asset_columns:
    df_for_location[col] = pd.to_numeric(df_for_location[col], errors='coerce')

# Define stock and bond symbols
# Domestic Stock patterns
domestic_stock_classes = ['Domestic Stock']
# Foreign Stock patterns
foreign_stock_classes = ['Foreign Stock']
# All stocks
stock_classes = domestic_stock_classes + foreign_stock_classes
# Bond patterns
bond_classes = ['Bonds', 'Short_term']

# Create a helper function to categorize holdings
def categorize_holding(asset_class):
    """Categorize a holding as Stock or Bond."""
    if asset_class in stock_classes:
        return 'Stock'
    if asset_class in bond_classes:
        return 'Bond'
    return 'Other'

# Add categorization to dataframe
df_for_location['Category'] = df_for_location['Asset Class'].apply(categorize_holding) if 'Asset Class' in df_for_location.columns else 'Other'

# For now, we'll use the column names to infer categories
# Stocks: Domestic Stock, Foreign Stock
# Bonds: Bonds, Short_term
df_for_location['Asset_Type'] = 'Other'
if 'Domestic Stock' in df_for_location.columns:
    df_for_location.loc[df_for_location['Domestic Stock'].notna(), 'Asset_Type'] = 'Stock'
if 'Foreign Stock' in df_for_location.columns:
    df_for_location.loc[df_for_location['Foreign Stock'].notna(), 'Asset_Type'] = 'Stock'
if 'Bonds' in df_for_location.columns:
    df_for_location.loc[df_for_location['Bonds'].notna(), 'Asset_Type'] = 'Bond'
if 'Short_term' in df_for_location.columns:
    df_for_location.loc[df_for_location['Short_term'].notna(), 'Asset_Type'] = 'Bond'

# Create asset location table: by account and asset type
asset_location_by_account = []

for account in df_for_location['Account'].unique():
    account_data = df_for_location[df_for_location['Account'] == account]

    # Exclude cash symbols from bond calculations
    account_data_no_cash = account_data[~account_data['Symbol'].isin(cash_symbols)]

    # Calculate stocks total (Domestic + Foreign)
    stocks_total = 0.0  # pylint: disable=invalid-name
    if 'Domestic Stock' in asset_columns:
        stocks_total += account_data['Domestic Stock'].sum()
    if 'Foreign Stock' in asset_columns:
        stocks_total += account_data['Foreign Stock'].sum()

    # Calculate bonds total (Bonds + Short_term), excluding cash symbols
    bonds_total = 0.0  # pylint: disable=invalid-name
    if 'Bonds' in asset_columns:
        bonds_total += account_data_no_cash['Bonds'].sum()
    if 'Short_term' in asset_columns:
        bonds_total += account_data_no_cash['Short_term'].sum()

    total = stocks_total + bonds_total
    account_type = get_account_type(str(account))

    asset_location_by_account.append({
        'Account': get_account_display_name(str(account)),
        'Account_ID': str(account),
        'Account_Type': account_type,
        'Stocks': stocks_total,
        'Bonds': bonds_total,
        'Total': total
    })

asset_location_df = pd.DataFrame(asset_location_by_account)
# Filter out accounts with $0 total (no stocks or bonds)
asset_location_df = asset_location_df[asset_location_df['Total'] > 0].copy()
# Sort by account type (custom order) then by Total desc within type
type_order = ['taxable', 'tax-deferred', 'roth', 'unknown']
type_rank = {t: i for i, t in enumerate(type_order)}
asset_location_df['__type_rank'] = asset_location_df['Account_Type'].map(lambda t: type_rank.get(str(t), len(type_order)))
asset_location_df = asset_location_df.sort_values(['__type_rank', 'Total'], ascending=[True, False]).reset_index(drop=True)

# Display asset location table in console
table = Table(title="Asset Location (Tax Efficiency Planning)", show_header=True, header_style="bold cyan")
table.add_column("Account", style="yellow", width=30)
table.add_column("Type", style="magenta", width=12)
table.add_column("Stocks", style="green", justify="right")
table.add_column("Bonds", style="blue", justify="right")
table.add_column("Total", style="magenta", justify="right")

for _, row in asset_location_df.iterrows():
    table.add_row(
        row['Account'],
        row['Account_Type'],
        f"${row['Stocks']:,.2f}",
        f"${row['Bonds']:,.2f}",
        f"${row['Total']:,.2f}"
    )

# Add totals row
total_stocks = asset_location_df['Stocks'].sum()
total_bonds = asset_location_df['Bonds'].sum()
total_all = asset_location_df['Total'].sum()
table.add_row("TOTAL", "", f"${total_stocks:,.2f}", f"${total_bonds:,.2f}", f"${total_all:,.2f}", style="bold white")
console.print(table)

# Grouped by account type
print("\nAsset Location by Account Type:")
print("=" * 70)
asset_location_by_type_df = asset_location_df.groupby('Account_Type', dropna=False)[['Stocks','Bonds','Total']].sum().reset_index()
asset_location_by_type_df = asset_location_by_type_df.sort_values('Total', ascending=False).reset_index(drop=True)

# Calculate efficiency: bonds in tax-deferred and Roth accounts are efficient
total_bonds_all_types = asset_location_by_type_df['Bonds'].sum()
def calc_efficiency(row):  # pylint: disable=redefined-outer-name
    """Calculate tax efficiency rating for bond placement per account type total."""
    if row['Bonds'] == 0:
        return "N/A"
    if row['Account_Type'] in ('tax-deferred', 'roth'):
        return "Efficient"
    # Percentage of this account type's total that is bonds (inefficient placement)
    if row['Total'] > 0:
        pct = round(float((row['Bonds'] / row['Total']) * 100), 1)
        if pct == 0:
            return "Efficient"
        return f"{pct:.1f}% Inefficient"
    return "N/A"

asset_location_by_type_df['Efficiency'] = asset_location_by_type_df.apply(calc_efficiency, axis=1)

table = Table(title="Asset Location by Account Type", show_header=True, header_style="bold cyan")
table.add_column("Type", style="magenta", width=16)
table.add_column("Stocks", style="green", justify="right")
table.add_column("Bonds", style="blue", justify="right")
table.add_column("Total", style="magenta", justify="right")
table.add_column("Efficiency", width=18)
for _, type_row in asset_location_by_type_df.iterrows():
    # Color the efficiency text directly
    if type_row['Efficiency'] == "Efficient":
        efficiency_text = "[green]Efficient[/green]"  # pylint: disable=invalid-name
    elif type_row['Efficiency'] == "N/A":
        efficiency_text = "[dim]N/A[/dim]"  # pylint: disable=invalid-name
    else:
        efficiency_text = f"[red]{type_row['Efficiency']}[/red]"  # pylint: disable=invalid-name

    table.add_row(
        str(type_row['Account_Type']),
        f"${type_row['Stocks']:,.2f}",
        f"${type_row['Bonds']:,.2f}",
        f"${type_row['Total']:,.2f}",
        efficiency_text
    )
table.add_row("TOTAL", f"${asset_location_by_type_df['Stocks'].sum():,.2f}", f"${asset_location_by_type_df['Bonds'].sum():,.2f}", f"${asset_location_by_type_df['Total'].sum():,.2f}", "", style="bold white")
console.print(table)

# Invested vs Not Invested summary
print("\n\nInvested vs Not Invested:")
print("=" * 70)

# Calculate cash (not invested) and invested amounts
cash_amount = df[df['Symbol'].isin(cash_symbols)][asset_columns].sum().sum()
invested_amount = total_value - cash_amount

invested_df = pd.DataFrame({
    'Status': ['Invested', 'Not Invested (Cash)'],
    'Dollars': [invested_amount, cash_amount],
    'Percentage': [round(invested_amount/total_value*100, 2), round(cash_amount/total_value*100, 2)]
})

table = Table(title="Invested vs Not Invested", show_header=True, header_style="bold cyan")
table.add_column("Status", style="yellow", width=25)
table.add_column("Dollars", style="green", justify="right")
table.add_column("Percentage", style="magenta", justify="right")
for _, row in invested_df.iterrows():
    table.add_row(
        row['Status'],
        f"${row['Dollars']:,.2f}",
        f"{row['Percentage']:.2f}%"
    )
table.add_row("TOTAL", f"${total_value:,.2f}", "100.00%", style="bold white")
console.print(table)

# Generate PDF report
print("\n\nGenerating PDF Report...")
print("=" * 70)
try:
    # Prepare account_df for PDF with only needed columns
    account_df_pdf = account_df[['Account', 'Account_Type', 'Holdings']].copy()
    # Prepare asset location df for PDF with only needed columns (preserve current sort)
    asset_location_df_pdf = asset_location_df[['Account', 'Account_Type', 'Stocks', 'Bonds', 'Total', '__type_rank']].copy()
    asset_location_df_pdf = asset_location_df_pdf.sort_values(['__type_rank','Total'], ascending=[True, False]).drop(columns='__type_rank')
    # Prepare grouped-by-type for PDF (include Efficiency column)
    asset_location_by_type_df_pdf = asset_location_by_type_df[['Account_Type', 'Stocks', 'Bonds', 'Total', 'Efficiency']].copy()

    pdf_data = {
        'summary_data': summary_df,
        'total_val': total_value,
        'cash_data': cash_by_account,
        'cash_totals_data': cash_by_account_totals if len(df_cash) > 0 else pd.DataFrame(),
        'summary_minus_cash_data': summary_minus_cash_df,
        'total_minus_cash': total_value_minus_cash,
        'agg_data': agg_df,
        'total_agg_val': total_agg,
            'us_intl_data': us_intl_df,
            'total_us_intl': us_intl_total,
        'invested_data': invested_df,
        'accounts_data': account_df_pdf,
        'asset_location_data': asset_location_df_pdf,
        'asset_location_by_type_data': asset_location_by_type_df_pdf
    }
    print(f"PDF report successfully generated: {generate_pdf(pdf_data, get_account_display_name, accounts_filter=args.account)}")
except (IOError, OSError, ValueError) as e:
    print(f"Error generating PDF: {e}", file=sys.stderr)
