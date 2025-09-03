import tkinter as tk
from tkinter import ttk, messagebox, Toplevel, filedialog, scrolledtext
import json
from datetime import date, datetime, timedelta
from fpdf import FPDF
import webbrowser
import os
import sys
import shutil
import re
import pandas as pd
# Imports for standard functionality
import threading
import time
import requests
import urllib.request
import tempfile
import hashlib
import subprocess # NEW: For launching external processes (e.g., update scripts)

# --- Version Control Configuration ---
CURRENT_VERSION = "1.0.0" # Make sure this matches the version of your .py file
# GitHub Gist ID where we store the latest version info
VERSION_GIST_ID = "https://gist.githubusercontent.com/infossacorporations-byte/eb6c5b62960d81867cc7cfef661ea18c/raw/2bf3d0a675f73f2ddfb540dde39c54e274adbb53/version_info.json"  # <--- YOU MUST REPLACE THIS WITH YOUR ACTUAL GIST ID
VERSION_CHECK_URL = f"https://api.github.com/gists/{VERSION_GIST_ID}"

# --- Configuration ---
DATA_FILE = 'ease_accounts_data.json'
DEFAULT_BACKUP_DIR = 'ease_accounts_backups'
APP_TITLE = "EASE YOUR ACCOUNTS (Business Edition)"
WHATSAPP_LINK = "https://wa.me/message/LU4U7T3OAA6EL1?src=qr"
WHATSAPP_MESSAGE_TO_COPY = "Recent transaction"

# Global variable to hold all application data in memory
APP_DATA = {}

# ==============================================================================
#  1. JSON DATA HANDLING LAYER (Largely Unchanged)
# ==============================================================================

def get_default_data_structure():
    """Returns a clean, empty structure for the data file."""
    return {
        "company_profile": { "name": "Your Company Name", "address": "Your Address", "phone": "Your Phone", "email": "your.email@example.com", "gstin": "YOUR_GSTIN", "qr_path": "" },
        "app_settings": { "backup_path": "" },
        "entities": [],
        "inventory_items": [],
        "inventory_log": [],
        "invoices": [], # Will now store 'payment_status' and 'original_invoice_id' for returns
        "invoice_items": [],
        "payments": [],
        "estimates": [], # NEW for Estimator
        "estimate_items": [], # NEW for Estimator
        "_counters": {
            "entities": 0,
            "inventory_items": 0,
            "inventory_log": 0,
            "invoices": 0,
            "invoice_items": 0,
            "payments": 0,
            "estimates": 0, # NEW counter for Estimator
            "estimate_items": 0 # NEW counter for Estimator
        }
    }

def load_data():
    """Loads data from the JSON file into memory. Creates file if it doesn't exist."""
    global APP_DATA
    if not os.path.exists(DATA_FILE):
        APP_DATA = get_default_data_structure()
        save_data()
    else:
        with open(DATA_FILE, 'r') as f:
            APP_DATA = json.load(f)
            # Backward Compatibility checks
            APP_DATA.setdefault('app_settings', get_default_data_structure()['app_settings'])
            APP_DATA.setdefault('_counters', get_default_data_structure()['_counters'])
            APP_DATA.setdefault('estimates', []) # NEW
            APP_DATA.setdefault('estimate_items', []) # NEW

            if 'inventory_items' in APP_DATA:
                for item in APP_DATA['inventory_items']:
                    item.setdefault('unit', 'pcs')
                    item.pop('hsn_code', None)
                    item.pop('default_sale_price', None)

            if 'invoices' in APP_DATA:
                for inv in APP_DATA['invoices']:
                    inv.setdefault('payment_status', 'Credit') # Default old invoices to 'Credit' if status is missing
                    inv.setdefault('original_invoice_id', None) # NEW: For returns tracking

            # Ensure counters exist for new tables
            for counter_key in ['estimates', 'estimate_items']:
                APP_DATA['_counters'].setdefault(counter_key, 0)


def save_data():
    """Saves the current in-memory data to the JSON file safely with a timestamped backup."""
    backup_path = APP_DATA.get('app_settings', {}).get('backup_path', '') or DEFAULT_BACKUP_DIR
    if not os.path.exists(backup_path): os.makedirs(backup_path)
    if os.path.exists(DATA_FILE):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S"); backup_file = os.path.join(backup_path, f"ease_accounts_data_{timestamp}.json")
        try: shutil.copy2(DATA_FILE, backup_file)
        except Exception as e: print(f"Could not create backup: {e}")
    temp_file = DATA_FILE + '.tmp'
    try:
        with open(temp_file, 'w') as f: json.dump(APP_DATA, f, indent=4)
        os.replace(temp_file, DATA_FILE)
    except Exception as e:
        print(f"Error saving data: {e}")
        if os.path.exists(temp_file): os.remove(temp_file)

def get_next_id(table_name):
    APP_DATA['_counters'][table_name] = APP_DATA['_counters'].get(table_name, 0) + 1 # Ensure counter exists
    return APP_DATA['_counters'][table_name]

# ==============================================================================
#  2. BUSINESS & PROFIT/LOSS LOGIC
# ==============================================================================

# --- Standard Business Logic ---
def get_company_profile(): return APP_DATA.get('company_profile', {})
def save_company_profile(data): APP_DATA['company_profile'] = data; save_data()
def save_app_settings(data): APP_DATA['app_settings'] = data; save_data()
def get_entities(entity_type=None):
    entities = APP_DATA.get('entities', [])
    if entity_type: return sorted([e for e in entities if e['type'] == entity_type], key=lambda x: x['name'])
    return sorted(entities, key=lambda x: x['name'])
def get_entity_by_id(entity_id): return next((e for e in APP_DATA['entities'] if e['id'] == entity_id), None)
def add_entity(name, type, phone, email, address): entity_id = get_next_id('entities'); APP_DATA['entities'].append({'id': entity_id, 'name': name, 'type': type, 'phone': phone, 'email': email, 'address': address}); save_data()
def get_inventory_items(): return sorted(APP_DATA.get('inventory_items', []), key=lambda x: x['name'])
def get_item_by_name(name): return next((item for item in get_inventory_items() if item['name'].lower() == name.lower()), None)
def get_item_by_id(item_id): return next((item for item in get_inventory_items() if item['id'] == item_id), None)

def get_inventory_log(): return sorted(APP_DATA.get('inventory_log', []), key=lambda x: x['id'], reverse=True)

def add_inventory_item(name, unit):
    """Adds a new inventory item with only name and unit. Stock defaults to 0."""
    if get_item_by_name(name): return False # Item name must be unique
    item_id = get_next_id('inventory_items')
    APP_DATA['inventory_items'].append({'id': item_id, 'name': name, 'stock_quantity': 0, 'unit': unit})
    save_data()
    return True

# MODIFIED: Added payment_status and original_invoice_id for returns
def add_invoice(invoice_data):
    invoice_id = get_next_id('invoices')
    invoice_type = invoice_data['type']

    APP_DATA['invoices'].append({
        'id': invoice_id,
        'type': invoice_type,
        'entity_id': invoice_data['entity_id'],
        'invoice_date': str(date.today()),
        'total_amount': invoice_data['total_amount'],
        'payment_status': invoice_data.get('payment_status', 'Credit'), # Store Cash/Credit status
        'original_invoice_id': invoice_data.get('original_invoice_id', None) # NEW: For returns
    })

    for item_data in invoice_data['items']:
        item_master = get_item_by_name(item_data['name'])
        if not item_master: continue

        item_id_for_log = item_master['id']
        APP_DATA['invoice_items'].append({
            'id': get_next_id('invoice_items'),
            'invoice_id': invoice_id,
            'item_id': item_id_for_log,
            'quantity': item_data['quantity'],
            'unit_price': item_data['unit_price']
        })

        # MODIFIED: Inventory stock adjustment based on invoice type
        if invoice_type == 'Sale':
            item_master['stock_quantity'] -= item_data['quantity']
            log_type = 'OUT-Sale'
        elif invoice_type == 'Purchase':
            item_master['stock_quantity'] += item_data['quantity']
            log_type = 'IN-Purchase'
        elif invoice_type == 'Sale Return': # Goods returned TO US (stock increases)
            item_master['stock_quantity'] += item_data['quantity']
            log_type = 'IN-SaleReturn'
        elif invoice_type == 'Purchase Return': # Goods returned BY US (stock decreases)
            item_master['stock_quantity'] -= item_data['quantity']
            log_type = 'OUT-PurchaseReturn'
        else: # Should not happen with defined types
            log_type = 'UNKNOWN'

        APP_DATA['inventory_log'].append({
            'id': get_next_id('inventory_log'),
            'item_id': item_id_for_log,
            'transaction_date': str(date.today()),
            'transaction_type': log_type,
            'quantity': item_data['quantity'],
            'unit_price': item_data['unit_price'],
            'related_invoice_id': invoice_id
        })
    save_data()
    return invoice_id

def get_invoice_by_id(invoice_id):
    """Helper to get a specific invoice object by its ID."""
    return next((inv for inv in APP_DATA.get('invoices', []) if inv['id'] == invoice_id), None)

def get_invoice_items_for_invoice(invoice_id):
    """Helper to get items associated with a specific invoice."""
    return [item for item in APP_DATA.get('invoice_items', []) if item['invoice_id'] == invoice_id]


def get_invoices_with_details():
    invoices = sorted(APP_DATA.get('invoices', []), key=lambda x: x['id'], reverse=True)
    entities = {e['id']: e for e in APP_DATA.get('entities', [])}
    for inv in invoices:
        inv['entity_name'] = entities.get(inv['entity_id'], {}).get('name', 'Unknown')
        inv['payment_status'] = inv.get('payment_status', 'Credit')
        inv['original_invoice_id'] = inv.get('original_invoice_id', None) # NEW
    return invoices

def add_payment(entity_id, amount, mode, notes): APP_DATA['payments'].append({'id': get_next_id('payments'), 'entity_id': entity_id, 'payment_date': str(date.today()), 'amount': amount, 'payment_mode': mode, 'notes': notes}); save_data()
def get_payments():
    payments = APP_DATA.get('payments', []); entities = {e['id']: e for e in APP_DATA.get('entities', [])}
    for p in payments: p['entity_name'] = entities.get(p['entity_id'], {}).get('name', 'Unknown')
    return sorted(payments, key=lambda x: x['id'], reverse=True)

# MODIFIED: Logic to handle Cash/Credit and Returns for outstanding balance
def get_entity_statement(entity_id):
    """Calculate transaction history and balance for an entity."""
    entity = get_entity_by_id(entity_id)
    if not entity: return [], 0

    transactions = []
    balance = 0 # This balance represents the outstanding amount with the entity (Accounts Receivable/Payable)

    all_transactions_raw = []
    for inv in APP_DATA.get('invoices', []):
        if inv['entity_id'] == entity_id:
            all_transactions_raw.append({
                'date': inv['invoice_date'],
                'type': 'invoice',
                'data': inv
            })
    for pmt in APP_DATA.get('payments', []):
        if pmt['entity_id'] == entity_id:
            all_transactions_raw.append({
                'date': pmt['payment_date'],
                'type': 'payment',
                'data': pmt
            })

    # Sort all transactions chronologically by date
    sorted_transactions = sorted(all_transactions_raw, key=lambda x: datetime.strptime(x['date'], '%Y-%m-%d'))

    for t in sorted_transactions:
        trans_date = t['date']

        if t['type'] == 'invoice':
            inv = t['data']
            is_credit_transaction = inv.get('payment_status', 'Credit') == 'Credit'

            debit_val = 0
            credit_val = 0
            desc_status_text = inv.get('payment_status', 'Credit')

            if inv['type'] == 'Sale':
                debit_val = inv['total_amount']
                if is_credit_transaction:
                    balance += inv['total_amount']
                desc = f"Sale Invoice #{inv['id']} ({desc_status_text})"
            elif inv['type'] == 'Purchase':
                credit_val = inv['total_amount']
                if is_credit_transaction:
                    balance -= inv['total_amount']
                desc = f"Purchase Invoice #{inv['id']} ({desc_status_text})"
            elif inv['type'] == 'Sale Return': # Customer returns goods to us, reduces their debt
                credit_val = inv['total_amount']
                # Sale returns always reduce balance, regardless of original invoice payment status,
                # as it's a credit for the customer
                balance -= inv['total_amount']
                original_inv_info = f" (Original Inv #{inv['original_invoice_id']})" if inv['original_invoice_id'] else ""
                desc = f"Sale Return #{inv['id']}{original_inv_info}"
            elif inv['type'] == 'Purchase Return': # We return goods to supplier, reduces our debt
                debit_val = inv['total_amount']
                # Purchase returns always reduce balance owed to supplier
                balance += inv['total_amount']
                original_inv_info = f" (Original Inv #{inv['original_invoice_id']})" if inv['original_invoice_id'] else ""
                desc = f"Purchase Return #{inv['id']}{original_inv_info}"

            transactions.append({
                'date': trans_date,
                'desc': desc,
                'debit': debit_val,
                'credit': credit_val,
                'balance': balance
            })

        elif t['type'] == 'payment':
            pmt = t['data']
            debit_val = 0
            credit_val = 0

            if entity['type'] == 'Customer':
                credit_val = pmt['amount']
                balance -= pmt['amount']
                desc = f"Payment Received ({pmt['payment_mode']})"
            else: # Payment made to supplier
                debit_val = pmt['amount']
                balance += pmt['amount']
                desc = f"Payment Made ({pmt['payment_mode']})"

            transactions.append({
                'date': trans_date,
                'desc': desc,
                'debit': debit_val,
                'credit': credit_val,
                'balance': balance
            })

    return transactions, balance

# --- Profit Calculation and Ledger Data Functions ---
def get_average_purchase_price(item_id):
    """Calculates the weighted average purchase price for an item."""
    purchase_logs = [log for log in APP_DATA['inventory_log'] if log.get('item_id') == item_id and log.get('transaction_type') == 'IN-Purchase']
    if not purchase_logs: return 0
    total_cost = sum(log['quantity'] * log.get('unit_price', 0) for log in purchase_logs)
    total_quantity = sum(log['quantity'] for log in purchase_logs)
    return total_cost / total_quantity if total_quantity > 0 else 0

def get_invoice_profit_loss(invoice_id):
    """Calculates total profit/loss for a given sales invoice or sales return."""
    invoice = get_invoice_by_id(invoice_id)
    if not invoice or invoice['type'] not in ['Sale', 'Sale Return']:
        return 0 # Only calculate for sales and sales returns

    invoice_items = get_invoice_items_for_invoice(invoice_id)
    total_profit = 0
    for item in invoice_items:
        cost_price = get_average_purchase_price(item['item_id'])
        sale_price = item['unit_price']
        profit_per_item = sale_price - cost_price
        total_profit += item['quantity'] * profit_per_item

    # If it's a sales return, profit is negative (it reduces previous profit)
    if invoice['type'] == 'Sale Return':
        total_profit *= -1
    return total_profit


def get_ledger_data_for_date(target_date):
    """Gathers all transactions for a specific date for the Daily Ledger."""
    sales, purchases, payments_in, payments_out, sales_returns, purchase_returns = [], [], [], [], [], []
    entities_map = {e['id']: e for e in APP_DATA.get('entities', [])}

    # Invoices and Returns
    for inv in APP_DATA.get('invoices', []):
        if inv['invoice_date'] == target_date:
            entity_name = entities_map.get(inv['entity_id'], {}).get('name', 'Unknown')
            if inv['type'] == 'Sale':
                profit = get_invoice_profit_loss(inv['id'])
                sales.append({**inv, 'entity_name': entity_name, 'profit': profit})
            elif inv['type'] == 'Purchase':
                purchases.append({**inv, 'entity_name': entity_name})
            elif inv['type'] == 'Sale Return':
                # Profit/Loss for returns might be negative
                profit_impact = get_invoice_profit_loss(inv['id'])
                sales_returns.append({**inv, 'entity_name': entity_name, 'profit_impact': profit_impact})
            elif inv['type'] == 'Purchase Return':
                purchase_returns.append({**inv, 'entity_name': entity_name})

    # Payments
    for pmt in APP_DATA.get('payments', []):
        if pmt['payment_date'] == target_date:
            entity = entities_map.get(pmt['entity_id'])
            if entity:
                pmt_data = {**pmt, 'entity_name': entity.get('name', 'Unknown')}
                if entity.get('type') == 'Customer': payments_in.append(pmt_data)
                else: payments_out.append(pmt_data)

    return (sorted(sales, key=lambda x: x['id']),
            sorted(purchases, key=lambda x: x['id']),
            sorted(payments_in, key=lambda x: x['id']),
            sorted(payments_out, key=lambda x: x['id']),
            sorted(sales_returns, key=lambda x: x['id']), # NEW
            sorted(purchase_returns, key=lambda x: x['id'])) # NEW


# --- NEW: Estimator (Quotation) Logic ---
def add_estimate(estimate_data):
    estimate_id = get_next_id('estimates')
    APP_DATA['estimates'].append({
        'id': estimate_id,
        'entity_id': estimate_data['entity_id'],
        'estimate_date': str(date.today()),
        'total_amount': estimate_data['total_amount'],
        'status': 'Pending' # Default status
    })
    for item_data in estimate_data['items']:
        item_master = get_item_by_name(item_data['name'])
        if not item_master: continue # Item must exist in inventory
        APP_DATA['estimate_items'].append({
            'id': get_next_id('estimate_items'),
            'estimate_id': estimate_id,
            'item_id': item_master['id'],
            'quantity': item_data['quantity'],
            'unit_price': item_data['unit_price']
        })
    save_data()
    return estimate_id

def get_estimates_with_details():
    estimates = sorted(APP_DATA.get('estimates', []), key=lambda x: x['id'], reverse=True)
    entities = {e['id']: e for e in APP_DATA.get('entities', [])}
    for est in estimates:
        est['entity_name'] = entities.get(est['entity_id'], {}).get('name', 'Unknown')
    return estimates

def get_estimate_by_id(estimate_id):
    return next((est for est in APP_DATA.get('estimates', []) if est['id'] == estimate_id), None)

def get_estimate_items_for_estimate(estimate_id):
    return [item for item in APP_DATA.get('estimate_items', []) if item['estimate_id'] == estimate_id]





# ==============================================================================
#  3. PDF & OTHER LOGIC
# ==============================================================================
def create_statement_pdf(entity_id):
    entity = get_entity_by_id(entity_id)
    if not entity: return None

    transactions, final_balance = get_entity_statement(entity_id)
    profile = get_company_profile()

    pdf = FPDF('P', 'mm', 'A4')
    pdf.add_page()
    pdf.set_font('Arial', 'B', 16)
    pdf.cell(0, 10, 'Account Statement', 0, 1, 'C')

    pdf.set_font('Arial', 'B', 11)
    pdf.cell(100, 6, profile.get('name', ''))
    pdf.cell(90, 6, f"To: {entity['name']}", 0, 1, 'R')

    pdf.set_font('Arial', '', 9)
    pdf.cell(100, 5, profile.get('address', ''))
    pdf.cell(90, 5, entity['address'] or '', 0, 1, 'R')

    pdf.cell(100, 5, f"Phone: {profile.get('phone', '')}")
    pdf.cell(90, 5, f"Phone: {entity['phone'] or ''}", 0, 1, 'R')
    pdf.ln(10)

    pdf.set_font('Arial', 'B', 10)
    pdf.cell(30, 8, 'Date', 1, 0, 'C')
    pdf.cell(80, 8, 'Description', 1, 0, 'C')
    pdf.cell(25, 8, 'Debit', 1, 0, 'C')
    pdf.cell(25, 8, 'Credit', 1, 0, 'C')
    pdf.cell(30, 8, 'Balance', 1, 1, 'C')
    pdf.set_font('Arial', '', 9)

    for t in transactions:
        pdf.cell(30, 7, t['date'], 1)
        pdf.cell(80, 7, t['desc'], 1)
        pdf.cell(25, 7, f"{t['debit']:.2f}" if t['debit'] else '', 1, 0, 'R')
        pdf.cell(25, 7, f"{t['credit']:.2f}" if t['credit'] else '', 1, 0, 'R')
        pdf.cell(30, 7, f"{t['balance']:.2f}", 1, 1, 'R')

    pdf.ln(5)
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, f"Final Balance Due: Rs {final_balance:.2f}", 0, 1, 'R')

    filename = f"Statement-{entity['name'].replace(' ', '_')}.pdf"
    pdf.output(filename)
    return filename

# --- NEW: Function to generate POS receipt-style PDF (58mm) ---
def _generate_pos_receipt_pdf(doc_type_identifier, doc_id):
    """
    Generates a compact PDF receipt for POS thermal printers (58mm width),
    specifically formatted to match the "Item | Qty | Amount" table with borders.

    Args:
        doc_type_identifier (str): The type of document. Expected values:
                                   'sale', 'purchase', 'sale_return', 'purchase_return', 'estimate'.
        doc_id (int): The ID of the document (invoice_id or estimate_id).
    """
    company_profile = get_company_profile()
    item_map = {i['id']: i for i in get_inventory_items()}

    doc_data = None
    items_to_print = []

    if doc_type_identifier == 'estimate':
        doc_data = get_estimate_by_id(doc_id)
        if not doc_data: return None
        items_raw = get_estimate_items_for_estimate(doc_id)
    elif doc_type_identifier in ['sale', 'purchase', 'sale_return', 'purchase_return']:
        doc_data = get_invoice_by_id(doc_id)
        if not doc_data: return None
        items_raw = get_invoice_items_for_invoice(doc_id)

    if not doc_data:
        print(f"DEBUG: Document data not found for type {doc_type_identifier}, ID {doc_id}")
        return None

    # Prepare items data
    total_amount_from_items = 0.0
    for item in items_raw:
        item_master = item_map.get(item['item_id'])
        item_name = item_master['name'] if item_master else 'Unknown Item'
        qty = item['quantity']
        unit_price = item['unit_price']
        total_item_amount = qty * unit_price
        total_amount_from_items += total_item_amount
        items_to_print.append({
            'name': item_name,
            'qty': qty,
            'amount': total_item_amount
        })

    # Use the total amount stored in the document if available, otherwise use calculated total
    final_document_total = doc_data.get('total_amount', total_amount_from_items)

    # --- Receipt Layout (58mm) ---
    pdf = FPDF('P', 'mm', (58, 297)) # A4 height as max, it will break pages
    pdf.set_auto_page_break(auto=True, margin=3) # Minimal margins
    pdf.add_page()
    pdf.set_margins(left=2, top=2, right=2) # Even smaller margins

    # Set line width for borders
    pdf.set_line_width(0.4) # Adjust for thicker borders as seen in the image

    # Company Name (matching only the visible part in the image)
    # The provided image only shows the table itself, so company info is minimal for this output
    # If full header (name, address, phone) is required, re-add from previous version.
    pdf.set_font('Arial', 'B', 10)
    pdf.cell(0, 5, company_profile.get('name', 'XYZ STORE'), 0, 1, 'C') # Centered title
    pdf.ln(5) # Add some space before the table

    # Item Table Headers
    pdf.set_font('Arial', 'B', 9) # Font size for headers
    # Column widths for Item, Qty, Amount (total 50mm for 54mm usable width)
    col_width_item = 28 # Item Name
    col_width_qty = 10  # Quantity
    col_width_amount = 12 # Amount
    # Total: 28 + 10 + 12 = 50mm

    pdf.cell(col_width_item, 8, 'Item', 1, 0, 'L') # 1 for border
    pdf.cell(col_width_qty, 8, 'Qty', 1, 0, 'C')  # 1 for border
    pdf.cell(col_width_amount, 8, 'Amount', 1, 1, 'R') # 1 for border, 1 for new line

    # Items List
    pdf.set_font('Arial', '', 8) # Font size for item details
    for item in items_to_print:
        # Pass the same adjusted widths and add border=1
        pdf.cell(col_width_item, 8, item['name'], 1, 0, 'L')
        pdf.cell(col_width_qty, 8, str(item['qty']), 1, 0, 'C')
        pdf.cell(col_width_amount, 8, f"{item['amount']:.2f}", 1, 1, 'R')

    # Total Line
    pdf.ln(2) # Small line break before total
    pdf.set_font('Arial', 'B', 10) # Larger bold font for total
    # Calculate offset for "Total:" to be right-aligned with the 'Item' column end
    # and the amount to be right-aligned with the 'Amount' column end.

    # Calculate space for "Total:" label
    total_label_width = col_width_item + col_width_qty - pdf.get_string_width("Total: ") - 2 # 2 for padding

    # Empty cell for spacing, then "Total:" label
    pdf.cell(total_label_width, 8, '', 0, 0)
    pdf.cell(pdf.get_string_width("Total: ") + 2, 8, 'Total:', 0, 0, 'L')
    pdf.cell(col_width_amount, 8, f"{final_document_total:.2f}", 0, 1, 'R')


    # Save and return filename
    receipts_dir = 'receipts'
    if not os.path.exists(receipts_dir):
        os.makedirs(receipts_dir)

    filename = os.path.join(receipts_dir, f"Table_{doc_type_identifier.replace('_', '-').upper()}_{doc_id}.pdf")
    pdf.output(filename)
    return filename


# ==============================================================================
#  4. VERSION CONTROL AND UPDATE LOGIC (MODIFIED FOR EXE)
# ==============================================================================
def get_latest_version_info():
    """Fetches the latest version information from GitHub Gist for EASE YOUR ACCOUNTS"""
    try:
        response = requests.get(VERSION_CHECK_URL)
        response.raise_for_status()
        gist_data = response.json()
        # Assuming the version info is in the first file of the Gist, or a specific named file
        # You might need to adjust this if your Gist has multiple files
        version_file = next(iter(gist_data['files'].values())) # Gets the first file content
        version_info = json.loads(version_file['content'])
        return version_info
    except Exception as e:
        print(f"Error checking for updates: {e}")
        return None

def is_update_available():
    """Checks if a newer version is available"""
    try:
        latest_info = get_latest_version_info()
        if latest_info and 'version' in latest_info:
            latest_version = latest_info['version']
            # Simple string comparison assumes semantic versioning (e.g., "1.0.1" > "1.0.0")
            # For more robust comparison, you'd parse versions (e.g., packaging.version.parse)
            return latest_version > CURRENT_VERSION
        return False
    except Exception:
        return False

def backup_current_data():
    """Creates a backup of the current data file ('ease_accounts_data.json')."""
    backup_path = APP_DATA.get('app_settings', {}).get('backup_path', '') or DEFAULT_BACKUP_DIR
    if not os.path.exists(backup_path): os.makedirs(backup_path)
    if os.path.exists(DATA_FILE):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(backup_path, f"ease_accounts_data_{timestamp}.json")
        try:
            shutil.copy2(DATA_FILE, backup_file)
            return backup_file
        except Exception as e:
            print(f"Could not create backup of data file: {e}")
    return None

def download_and_install_update(version_info):
    """
    Downloads the new executable and prepares a self-replacement script.
    This function is designed to work when the application is compiled into an EXE.
    """
    new_exe_tmp_path = ""
    success = False
    message = "Unknown error during update."
    try:
        # Create a backup of the current application data file FIRST.
        backup_current_data() # This backs up 'ease_accounts_data.json'

        # Determine the path to the currently running executable
        # In a PyInstaller-frozen environment, sys.executable points to the .exe itself.
        current_executable_path = sys.executable

        if not os.path.exists(current_executable_path):
             raise FileNotFoundError(f"Current executable not found at: {current_executable_path}")

        # Download the new executable to a temporary file with a .exe extension
        with tempfile.NamedTemporaryFile(delete=False, suffix='.exe') as tmp_file:
            print(f"DEBUG: Downloading new executable from {version_info['download_url']} to {tmp_file.name}")
            response = requests.get(version_info['download_url'], stream=True)
            response.raise_for_status() # Raise an exception for HTTP errors
            for chunk in response.iter_content(chunk_size=8192):
                tmp_file.write(chunk)
            new_exe_tmp_path = tmp_file.name

        # Verify file hash if provided
        if 'file_hash' in version_info and version_info['file_hash']:
            with open(new_exe_tmp_path, 'rb') as f:
                file_hash = hashlib.sha256(f.read()).hexdigest()
                if file_hash != version_info['file_hash']:
                    os.remove(new_exe_tmp_path) # Clean up downloaded file
                    raise ValueError(f"File hash verification failed. Expected: {version_info['file_hash']}, Got: {file_hash}")

        # --- Prepare the self-replacement batch script (for Windows) ---
        # This script will run AFTER the current Python application exits.
        # It needs to:
        # 1. Wait a few seconds for the main app to fully release its file handle.
        # 2. Delete any previous ".old" version.
        # 3. Rename the currently running .exe to a temporary ".old" file.
        # 4. Move the newly downloaded .exe into the original .exe's place.
        # 5. Launch the new .exe.
        # 6. Delete itself (the batch script).

        batch_script_content = f"""
@echo off
setlocal

:: Get the path to the currently running executable
set "currentExePath={current_executable_path}"

:: Get the path to the newly downloaded executable
set "newExePath={new_exe_tmp_path}"

:: Path for the temporary batch script itself (which will self-delete)
set "updaterScriptPath=%~f0"

echo.
echo Waiting for the application to close completely...
timeout /t 5 /nobreak > NUL

echo.
echo Replacing old version with the new update...

:: Delete any previous .old backup if it exists
if exist "%currentExePath%.old" (
    del "%currentExePath%.old" > NUL 2>&1
)

:: Rename the old executable to .old (might fail if still locked, but timeout should help)
move /Y "%currentExePath%" "%currentExePath%.old" > NUL 2>&1
if ERRORLEVEL 1 (
    echo.
    echo WARNING: Could not rename old executable. It might still be in use.
    echo Trying to delete then move.
    del "%currentExePath%" > NUL 2>&1
    if ERRORLEVEL 1 (
        echo.
        echo ERROR: Failed to replace executable. Please manually replace "%currentExePath%" with "%newExePath%"
        pause
        goto :eof
    )
)

:: Move the new executable into place
move /Y "%newExePath%" "%currentExePath%" > NUL
if ERRORLEVEL 1 (
    echo.
    echo ERROR: Failed to move new executable into place.
    echo Please manually replace "%currentExePath%" with "%newExePath%"
    pause
    goto :eof
)

echo.
echo Launching the updated application...
start "" "%currentExePath%"

echo.
echo Cleaning up updater files...
:: Delete the temporary new executable backup (if move didn't delete it)
del "%newExePath%" 2>NUL

:: Self-delete the batch script
del "%updaterScriptPath%" > NUL 2>&1

endlocal
exit
"""
        # Save the batch script to a temporary file
        # Use tempfile.gettempdir() to ensure it's in a writable location.
        batch_script_path = os.path.join(tempfile.gettempdir(), f"EaseAccounts_Update_{int(time.time())}.bat")
        with open(batch_script_path, "w") as f:
            f.write(batch_script_content)

        # Inform the user that the app will restart and the update process will begin
        messagebox.showinfo("Update Initiated",
                            f"A new version of {APP_TITLE} has been downloaded.\n"
                            "The application will now close to install the update and then restart automatically.\n"
                            "Please do not manually close any pop-up windows until the application restarts.")

        # Launch the batch script using subprocess.Popen with DETACHED_PROCESS
        # This runs the batch script independently, allowing the main Python app to exit.
        subprocess.Popen(['cmd', '/c', batch_script_path], creationflags=subprocess.DETACHED_PROCESS)

        success = True
        message = "Update process started. Application will restart shortly."

    except requests.exceptions.RequestException as e:
        message = f"Failed to download update: {e}\nPlease check your internet connection or the update URL."
    except ValueError as e:
        message = f"Update verification failed: {e}\nThe downloaded file might be corrupt or tampered with."
    except Exception as e:
        message = f"An unexpected error occurred during update: {e}"
    finally:
        # Attempt to clean up partially downloaded executable if an error occurred and it's not the final new exe
        if not success and os.path.exists(new_exe_tmp_path):
            try:
                os.remove(new_exe_tmp_path)
                print(f"DEBUG: Cleaned up failed download: {new_exe_tmp_path}")
            except Exception as e:
                print(f"DEBUG: Failed to clean up temporary file {new_exe_tmp_path}: {e}")

    # If successful, the main application will call self.destroy() in perform_update.
    # If not successful, an error message has already been shown.
    return success, message


# ==============================================================================
#  5. GUI APPLICATION LOGIC
# ==============================================================================
class EaseYourAccountsApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.excel_file_path_var = tk.StringVar()
        load_data()
        self.company_profile = get_company_profile()
        self.title(self.company_profile.get('name', APP_TITLE))
        self.geometry("1300x850")

        self.current_invoice_items_ui = []
        self.current_return_items_ui = []
        self.current_estimate_items_ui = []

        self.configure_styles()

        try:
            self.create_menu()
        except AttributeError as e:
            raise # Re-raise the error to stop execution

        self.notebook = ttk.Notebook(self); self.notebook.pack(pady=10, padx=10, expand=True, fill='both')

        self.create_home_tab()
        self.create_daily_ledger_tab()
        self.create_invoice_tab()
        self.create_returns_tab() # NEW
        self.create_estimates_tab() # NEW
        self.create_inventory_tab()
        self.create_statements_tab()
        self.create_payments_tab()
        self.create_entities_tab()

        self.update_all_views()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.populate_ledger_view()

    def configure_styles(self):
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure("Treeview.Heading", font=("Arial", 10, "bold"))

        style.configure("Dashboard.Grey.TFrame", background="#6F787F")
        style.configure("Dashboard.Blue.TFrame", background="#2F4D5F")
        style.configure("Dashboard.White.TFrame", background="white")
        style.configure("DashboardCard.TFrame", background="white")
        style.configure("WhiteDot.TLabel", background="white", foreground="black")

    def on_closing(self):
        if messagebox.askokcancel("Quit", "Do you want to quit?"): self.destroy()

    def update_all_views(self):
        self.load_invoice_history()
        self.refresh_invoice_form_combos()
        self.load_inventory_log()
        self.load_current_stock_levels()
        self.load_payments_history()
        self.load_entities_list()

        self.load_returns_history() # NEW
        self.load_estimate_history() # NEW

        entities = [f"{e['id']}: {e['name']}" for e in get_entities()]
        self.statement_entity_combo['values'] = entities
        self.payment_entity_combo['values'] = entities

        self.returns_customer_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Customer')] # NEW
        self.returns_supplier_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Supplier')] # NEW

        self.estimate_customer_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Customer')] # NEW

        self.populate_ledger_view()

    def create_menu(self):
        menu_bar = tk.Menu(self)
        file_menu = tk.Menu(menu_bar, tearoff=0)
        file_menu.add_command(label="Dashboard", command=lambda: self.switch_to_tab('Home'))
        file_menu.add_command(label="Company Profile...", command=self.open_company_profile_window)
        file_menu.add_command(label="Settings...", command=self.open_settings_window)
        file_menu.add_separator()
        file_menu.add_command(label=f"Current Version: {CURRENT_VERSION}", state="disabled")
        file_menu.add_command(label="Check for Updates", command=self.check_for_updates)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_closing)
        menu_bar.add_cascade(label="File", menu=file_menu)
        self.config(menu=menu_bar)

        # Schedule periodic update checks
        self.after(300000, self.periodic_update_check)  # Check every 5 minutes

    def open_company_profile_window(self):
        win = Toplevel(self)
        win.title("Company Profile")
        win.geometry("600x400")

        frame = ttk.Frame(win, padding="20")
        frame.pack(fill='both', expand=True)

        fields = {
            'name': ('Company Name', 40), 'address': ('Address', 40),
            'phone': ('Phone', 15), 'email': ('Email', 30),
            'gstin': ('GSTIN', 20), 'qr_path': ('QR Code Path', 40)
        }

        row = 0; entries = {}
        for key, (label, width) in fields.items():
            ttk.Label(frame, text=f"{label}:").grid(row=row, column=0, sticky='w', padx=5, pady=5)
            entry = ttk.Entry(frame, width=width)
            entry.insert(0, self.company_profile.get(key, ''))
            entry.grid(row=row, column=1, sticky='ew', padx=5, pady=5)
            entries[key] = entry

            if key == 'qr_path':
                ttk.Button(frame, text="Browse...",
                          command=lambda e=entry: e.insert(0, filedialog.askopenfilename(
                              title="Select QR Code Image", filetypes=[("Image files", "*.png *.jpg *.jpeg *.gif *.bmp")])
                          )).grid(row=row, column=2, padx=5)
            row += 1

        def save_profile():
            new_profile = {key: entry.get().strip() for key, entry in entries.items()}
            save_company_profile(new_profile)
            self.company_profile = new_profile
            self.title(self.company_profile.get('name', APP_TITLE))
            self.load_qr_code()
            messagebox.showinfo("Success", "Company profile updated successfully!", parent=win)
            win.destroy()

        ttk.Button(frame, text="Save Profile", command=save_profile).grid(row=row, column=0, columnspan=3, pady=20)

    def open_settings_window(self):
        win = Toplevel(self); win.title("Application Settings"); frame = ttk.Frame(win, padding=20); frame.pack(fill='both', expand=True); ttk.Label(frame, text="Backup Folder Path:").grid(row=0, column=0, sticky='w', pady=5); settings = APP_DATA.get('app_settings', {}); backup_path_var = tk.StringVar(value=settings.get('backup_path', '')); ttk.Entry(frame, textvariable=backup_path_var, width=60).grid(row=1, column=0, sticky='ew'); ttk.Button(frame, text="Browse...", command=lambda: backup_path_var.set(filedialog.askdirectory(title="Select Backup Folder"))).grid(row=1, column=1, padx=5)
        def save_settings_action(): new_settings = {'backup_path': backup_path_var.get()}; save_app_settings(new_settings); messagebox.showinfo("Success", "Settings saved.", parent=win); win.destroy()
        ttk.Button(frame, text="Save Settings", command=save_settings_action).grid(row=2, columnspan=2, pady=20)

    # --- Home Tab (Dashboard) ---
    def create_home_tab(self):
        home_tab = ttk.Frame(self.notebook, padding=20)
        self.notebook.add(home_tab, text='Home')

        card_container = ttk.Frame(home_tab)
        card_container.pack(expand=True, fill='both', padx=50, pady=50)

        card_container.grid_columnconfigure(0, weight=1)
        card_container.grid_columnconfigure(1, weight=1)
        card_container.grid_columnconfigure(2, weight=1)
        card_container.grid_rowconfigure(0, weight=1)
        card_container.grid_rowconfigure(1, weight=1)
        card_container.grid_rowconfigure(2, weight=1)
        card_container.grid_rowconfigure(3, weight=1) # Extra row for new cards

        # MODIFIED: Cards data to include Returns, Estimates, and Voice Commands
        cards_data = [
            ("Daily Ledger", "#6F787F", 0, 0),
            ("Create Invoice", "#2F4D5F", 0, 1),
            ("Returns", "#6F787F", 0, 2),
            ("Estimates", "#2F4D5F", 1, 0),
            ("Inventory", "#6F787F", 1, 1),
            ("Statements", "#6F787F", 1, 2),
            ("Payments", "#2F4D5F", 2, 0),
            ("Entities", "#2F4D5F", 2, 1),
            ("Voice Commands", "#6F787F", 2, 2) # NEW: Voice Commands Card
        ]

        for tab_name, color, row, col in cards_data:
            self._create_dashboard_card(card_container, tab_name, color, row, col)

    def _create_dashboard_card(self, parent_frame, tab_name, color, row, col):
        card_frame = ttk.Frame(parent_frame, relief="raised", borderwidth=1, cursor="hand2", style="DashboardCard.TFrame")
        card_frame.grid(row=row, column=col, padx=15, pady=15, sticky="nsew")
        card_frame.grid_propagate(False)

        top_frame = ttk.Frame(card_frame, style=f"Dashboard.{'Grey' if color == '#6F787F' else 'Blue'}.TFrame")
        top_frame.pack(fill="x", expand=False, ipady=10)

        dot_label = ttk.Label(top_frame, background="white", width=1)
        dot_label.pack(anchor='nw', padx=10, pady=10)

        bottom_frame = ttk.Frame(card_frame, style="Dashboard.White.TFrame")
        bottom_frame.pack(fill="both", expand=True)

        main_label = ttk.Label(bottom_frame, text=tab_name, font=("Arial", 14, "bold"), foreground="black", background="white")
        main_label.pack(expand=True)

        for widget in [card_frame, top_frame, dot_label, bottom_frame, main_label]:
            widget.bind("<Button-1>", lambda e, name=tab_name: self.switch_to_tab(name))
            widget.bind("<Enter>", lambda e, w=card_frame: w.config(relief="ridge"))
            widget.bind("<Leave>", lambda e, w=card_frame: w.config(relief="raised"))

        return card_frame

    def switch_to_tab(self, tab_name):
        """Switches the notebook to the specified tab name."""
        # Special handling for Entities card as its tab name is longer
        if tab_name == "Entities": tab_name = "Entities (Customers/Suppliers)"

        for i, tab_id in enumerate(self.notebook.tabs()):
            if self.notebook.tab(tab_id, "text") == tab_name:
                self.notebook.select(i)
                break

    # --- Daily Ledger Tab and Details Window ---
    def create_daily_ledger_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text='Daily Ledger')

        top_frame = ttk.Frame(tab); top_frame.pack(fill='x', pady=5)
        ttk.Label(top_frame, text="Ledger Date (YYYY-MM-DD):").pack(side='left', padx=(0, 5))
        self.ledger_date_var = tk.StringVar(value=str(date.today()))
        ttk.Entry(top_frame, textvariable=self.ledger_date_var, width=15).pack(side='left', padx=5)
        ttk.Button(top_frame, text="<", width=2, command=lambda: self.change_ledger_date(-1)).pack(side='left')
        ttk.Button(top_frame, text=">", width=2, command=lambda: self.change_ledger_date(1)).pack(side='left')
        ttk.Button(top_frame, text="View", command=self.populate_ledger_view).pack(side='left', padx=10)

        main_pane = ttk.PanedWindow(tab, orient=tk.VERTICAL)
        main_pane.pack(fill='both', expand=True, pady=10)

        # Top section for Sales, Purchases, Returns
        top_section_pane = ttk.PanedWindow(main_pane, orient=tk.HORIZONTAL)
        main_pane.add(top_section_pane, weight=1)

        # Nested pane for Sales and Sales Returns
        sales_pane = ttk.PanedWindow(top_section_pane, orient=tk.VERTICAL)
        top_section_pane.add(sales_pane, weight=1)

        # Sales Frame
        sales_frame = ttk.LabelFrame(sales_pane, text="Daily Sales"); sales_pane.add(sales_frame, weight=1)
        sales_cols = ('ID', 'Customer', 'Amount', 'Profit/Loss', 'Status'); self.ledger_sales_tree = ttk.Treeview(sales_frame, columns=sales_cols, show='headings'); self.ledger_sales_tree.pack(fill='both', expand=True)
        for col in sales_cols: self.ledger_sales_tree.heading(col, text=col)
        self.ledger_sales_tree.column('ID', width=50); self.ledger_sales_tree.bind("<Double-1>", lambda e: self.show_invoice_details(self.ledger_sales_tree, 'Sale'))
        self.daily_sales_total_var = tk.StringVar(value="Total Sales: ₹0.00 | Total Profit: ₹0.00"); ttk.Label(sales_frame, textvariable=self.daily_sales_total_var, font=("Arial", 10, "bold")).pack(side='bottom', fill='x', pady=5)

        # Sales Returns Frame (NEW)
        sales_returns_frame = ttk.LabelFrame(sales_pane, text="Daily Sales Returns"); sales_pane.add(sales_returns_frame, weight=1)
        sr_cols = ('ID', 'Customer', 'Original Inv', 'Amount', 'P/L Impact'); self.ledger_sales_returns_tree = ttk.Treeview(sales_returns_frame, columns=sr_cols, show='headings'); self.ledger_sales_returns_tree.pack(fill='both', expand=True)
        for col in sr_cols: self.ledger_sales_returns_tree.heading(col, text=col)
        self.ledger_sales_returns_tree.column('ID', width=50); self.ledger_sales_returns_tree.bind("<Double-1>", lambda e: self.show_invoice_details(self.ledger_sales_returns_tree, 'Sale Return'))


        # Nested pane for Purchases and Purchase Returns
        purchases_pane = ttk.PanedWindow(top_section_pane, orient=tk.VERTICAL)
        top_section_pane.add(purchases_pane, weight=1)

        # Purchases Frame
        purchases_frame = ttk.LabelFrame(purchases_pane, text="Daily Purchases"); purchases_pane.add(purchases_frame, weight=1)
        purch_cols = ('ID', 'Supplier', 'Amount', 'Status'); self.ledger_purchases_tree = ttk.Treeview(purchases_frame, columns=purch_cols, show='headings'); self.ledger_purchases_tree.pack(fill='both', expand=True)
        for col in purch_cols: self.ledger_purchases_tree.heading(col, text=col)
        self.ledger_purchases_tree.column('ID', width=50); self.ledger_purchases_tree.bind("<Double-1>", lambda e: self.show_invoice_details(self.ledger_purchases_tree, 'Purchase'))

        # Purchase Returns Frame (NEW)
        purchase_returns_frame = ttk.LabelFrame(purchases_pane, text="Daily Purchase Returns"); purchases_pane.add(purchase_returns_frame, weight=1)
        pr_cols = ('ID', 'Supplier', 'Original Inv', 'Amount'); self.ledger_purchase_returns_tree = ttk.Treeview(purchase_returns_frame, columns=pr_cols, show='headings'); self.ledger_purchase_returns_tree.pack(fill='both', expand=True)
        for col in pr_cols: self.ledger_purchase_returns_tree.heading(col, text=col)
        self.ledger_purchase_returns_tree.column('ID', width=50); self.ledger_purchase_returns_tree.bind("<Double-1>", lambda e: self.show_invoice_details(self.ledger_purchase_returns_tree, 'Purchase Return'))


        # Bottom half for payments
        bottom_half_pane = ttk.PanedWindow(main_pane, orient=tk.HORIZONTAL); main_pane.add(bottom_half_pane, weight=1)
        payments_in_frame = ttk.LabelFrame(bottom_half_pane, text="Payments Received (from Customers)"); bottom_half_pane.add(payments_in_frame, weight=1)
        pmt_in_cols = ('ID', 'Customer', 'Amount', 'Mode'); self.ledger_pmt_in_tree = ttk.Treeview(payments_in_frame, columns=pmt_in_cols, show='headings'); self.ledger_pmt_in_tree.pack(fill='both', expand=True)
        for col in pmt_in_cols: self.ledger_pmt_in_tree.heading(col, text=col)

        payments_out_frame = ttk.LabelFrame(bottom_half_pane, text="Payments Made (to Suppliers)"); bottom_half_pane.add(payments_out_frame, weight=1)
        pmt_out_cols = ('ID', 'Supplier', 'Amount', 'Mode'); self.ledger_pmt_out_tree = ttk.Treeview(payments_out_frame, columns=pmt_out_cols, show='headings'); self.ledger_pmt_out_tree.pack(fill='both', expand=True)
        for col in pmt_out_cols: self.ledger_pmt_out_tree.heading(col, text=col)

    def populate_ledger_view(self):
        target_date = self.ledger_date_var.get()
        try: datetime.strptime(target_date, '%Y-%m-%d')
        except ValueError: messagebox.showerror("Error", "Invalid date format. Please use YYYY-MM-DD."); return

        sales, purchases, payments_in, payments_out, sales_returns, purchase_returns = get_ledger_data_for_date(target_date)

        # Clear trees
        for tree in [self.ledger_sales_tree, self.ledger_purchases_tree, self.ledger_pmt_in_tree, self.ledger_pmt_out_tree, self.ledger_sales_returns_tree, self.ledger_purchase_returns_tree]:
            [tree.delete(i) for i in tree.get_children()]

        # Populate Sales
        total_sales = 0; total_profit = 0
        for s in sales:
            self.ledger_sales_tree.insert('', 'end', values=(s['id'], s['entity_name'], f"{s['total_amount']:.2f}", f"{s['profit']:.2f}", s.get('payment_status', 'Credit')))
            total_sales += s['total_amount']; total_profit += s['profit']

        # Populate Sales Returns (NEW)
        for sr in sales_returns:
            total_profit += sr['profit_impact'] # Returns decrease overall profit
            self.ledger_sales_returns_tree.insert('', 'end', values=(sr['id'], sr['entity_name'], sr['original_invoice_id'] if sr['original_invoice_id'] else 'N/A', f"{sr['total_amount']:.2f}", f"{sr['profit_impact']:.2f}"))

        self.daily_sales_total_var.set(f"Total Sales: ₹{total_sales:.2f} | Total Profit: ₹{total_profit:.2f}") # Update total profit to include returns

        # Populate Purchases
        for p in purchases:
            self.ledger_purchases_tree.insert('', 'end', values=(p['id'], p['entity_name'], f"{p['total_amount']:.2f}", p.get('payment_status', 'Credit')))

        # Populate Purchase Returns (NEW)
        for pr in purchase_returns:
            self.ledger_purchase_returns_tree.insert('', 'end', values=(pr['id'], pr['entity_name'], pr['original_invoice_id'] if pr['original_invoice_id'] else 'N/A', f"{pr['total_amount']:.2f}"))

        for pi in payments_in: self.ledger_pmt_in_tree.insert('', 'end', values=(pi['id'], pi['entity_name'], f"{pi['amount']:.2f}", pi['payment_mode']))
        for po in payments_out: self.ledger_pmt_out_tree.insert('', 'end', values=(po['id'], po['entity_name'], f"{po['amount']:.2f}", po['payment_mode']))

    def change_ledger_date(self, days):
        current_date = datetime.strptime(self.ledger_date_var.get(), '%Y-%m-%d').date()
        new_date = current_date + timedelta(days=days)
        self.ledger_date_var.set(str(new_date))
        self.populate_ledger_view()

    def show_invoice_details(self, tree, inv_type):
        if not tree.focus(): return
        selected_item = tree.item(tree.focus())
        invoice_id = int(selected_item['values'][0])

        win = Toplevel(self); win.title(f"{inv_type} Details #{invoice_id}")
        win.geometry("800x400")

        detail_frame = ttk.LabelFrame(win, text="Transaction Items", padding=10)
        detail_frame.pack(fill='both', expand=True, padx=10, pady=10)

        # Define columns based on transaction type
        if inv_type in ['Sale', 'Sale Return']:
            cols = ('Item', 'Qty', 'Unit Price', 'Total', 'Cost Price', 'Total Cost', 'Profit/Loss')
        else: # Purchase, Purchase Return
            cols = ('Item', 'Qty', 'Unit Price', 'Total')

        details_tree = ttk.Treeview(detail_frame, columns=cols, show='headings')
        details_tree.pack(fill='both', expand=True)
        for col in cols: details_tree.heading(col, text=col)

        # Populate with data
        transaction_items = get_invoice_items_for_invoice(invoice_id)
        grand_total = 0
        for item in transaction_items:
            item_master = get_item_by_id(item['item_id'])
            item_name = item_master['name'] if item_master else "N/A"
            qty = item['quantity']; price = item['unit_price']
            total = qty * price
            grand_total += total

            if inv_type in ['Sale', 'Sale Return']:
                cost_price = get_average_purchase_price(item['item_id'])
                total_cost = qty * cost_price
                profit = total - total_cost
                details_tree.insert('', 'end', values=(item_name, qty, f"{price:.2f}", f"{total:.2f}", f"{cost_price:.2f}", f"{total_cost:.2f}", f"{profit:.2f}"))
            else:
                details_tree.insert('', 'end', values=(item_name, qty, f"{price:.2f}", f"{total:.2f}"))

        ttk.Label(win, text=f"Grand Total: ₹{grand_total:.2f}", font=("Arial", 12, "bold")).pack(pady=5, anchor='e', padx=10)

        # NEW: Add Print Button to this details window
        print_button = ttk.Button(win, text=f"Print {inv_type} (POS 58mm)",
                                  command=lambda: self._print_pos_receipt_from_details(invoice_id, inv_type))
        print_button.pack(pady=5, padx=10, anchor='e')


    # --- Create Invoice Tab ---
    def create_invoice_tab(self):
        tab = ttk.PanedWindow(self.notebook, orient=tk.VERTICAL); self.notebook.add(tab, text='Create Invoice'); form_pane = ttk.Frame(tab, padding=10); tab.add(form_pane, weight=2); controls_frame = ttk.Frame(form_pane); controls_frame.pack(side='left', fill='y', padx=(0, 20));

        # Invoice Type Selection
        self.invoice_type_var = tk.StringVar(value="Sale");
        type_frame = ttk.LabelFrame(controls_frame, text="Invoice Type");
        type_frame.pack(fill='x', pady=(0, 10));
        ttk.Radiobutton(type_frame, text="Sale", variable=self.invoice_type_var, value="Sale", command=self.on_invoice_type_change).pack(anchor='w');
        ttk.Radiobutton(type_frame, text="Purchase", variable=self.invoice_type_var, value="Purchase", command=self.on_invoice_type_change).pack(anchor='w');

        # Payment Status Selection (Cash/Credit)
        self.invoice_payment_status_var = tk.StringVar(value="Credit"); # Default to Credit
        payment_status_frame = ttk.LabelFrame(controls_frame, text="Payment Status");
        payment_status_frame.pack(fill='x', pady=(0, 10));
        ttk.Radiobutton(payment_status_frame, text="Cash", variable=self.invoice_payment_status_var, value="Cash").pack(anchor='w');
        ttk.Radiobutton(payment_status_frame, text="Credit", variable=self.invoice_payment_status_var, value="Credit").pack(anchor='w');

        self.entity_label_var = tk.StringVar(value="Customer:");
        ttk.Label(controls_frame, textvariable=self.entity_label_var).pack(anchor='w');
        self.invoice_entity_combo = ttk.Combobox(controls_frame, width=35);
        self.invoice_entity_combo.pack(fill='x', pady=(0, 10));
        ttk.Label(controls_frame, text="Item:").pack(anchor='w');
        self.invoice_item_combo = ttk.Combobox(controls_frame, width=35);
        self.invoice_item_combo.pack(fill='x', pady=(0, 10));
        entry_frame = ttk.Frame(controls_frame);
        entry_frame.pack(fill='x', pady=(0, 10));
        ttk.Label(entry_frame, text="Qty:").pack(side='left');
        self.invoice_qty_entry = ttk.Entry(entry_frame, width=8);
        self.invoice_qty_entry.pack(side='left', padx=5);
        self.invoice_qty_entry.insert(0, "1");
        ttk.Label(entry_frame, text="Price:").pack(side='left');
        self.invoice_price_entry = ttk.Entry(entry_frame, width=12);
        self.invoice_price_entry.pack(side='left', padx=5);
        ttk.Button(controls_frame, text="Add Item ->", command=self.add_item_to_invoice_ui).pack(fill='x', pady=10);
        bill_frame = ttk.LabelFrame(form_pane, text="Current Bill");
        bill_frame.pack(side='left', fill='both', expand=True);
        cols = ("Item Name", "Qty", "Unit", "Price", "Amount");
        self.invoice_items_tree = ttk.Treeview(bill_frame, columns=cols, show="headings");
        self.invoice_items_tree.pack(fill='both', expand=True);
        [self.invoice_items_tree.heading(c, text=c) for c in cols];
        self.invoice_items_tree.column("Item Name", width=250);
        total_frame = ttk.Frame(bill_frame);
        total_frame.pack(fill='x', pady=5);
        self.invoice_total_var = tk.StringVar(value="Total: ₹ 0.00");
        ttk.Label(total_frame, textvariable=self.invoice_total_var, font=("Arial", 14, "bold")).pack(side='right', padx=10);
        action_frame = ttk.Frame(bill_frame);
        action_frame.pack(fill='x', pady=5);
        ttk.Button(action_frame, text="Remove Selected Item", command=self.remove_item_from_invoice_ui).pack(side='left', padx=5);
        ttk.Button(action_frame, text="SAVE INVOICE", command=self.save_invoice_action).pack(side='right', padx=5);

        history_pane = ttk.LabelFrame(tab, text="Invoice History", padding=10);
        tab.add(history_pane, weight=1);
        hist_cols = ('ID', 'Type', 'Date', 'Entity Name', 'Amount', 'Status');
        self.invoice_history_tree = ttk.Treeview(history_pane, columns=hist_cols, show='headings');
        self.invoice_history_tree.pack(fill='both', expand=True);
        [self.invoice_history_tree.heading(c, text=c) for c in hist_cols]

        # Add Print Button for Invoice History
        invoice_print_frame = ttk.Frame(history_pane);
        invoice_print_frame.pack(fill='x', pady=5);
        ttk.Button(invoice_print_frame, text="Print Selected Invoice (POS 58mm)",
                   command=lambda: self._print_selected_from_history(self.invoice_history_tree, 'invoice')).pack(side='left', padx=5)

    # --- NEW: Returns Tab ---
    def create_returns_tab(self):
        tab = ttk.PanedWindow(self.notebook, orient=tk.VERTICAL); self.notebook.add(tab, text='Returns'); form_pane = ttk.Frame(tab, padding=10); tab.add(form_pane, weight=2); controls_frame = ttk.Frame(form_pane); controls_frame.pack(side='left', fill='y', padx=(0, 20));

        self.returns_type_var = tk.StringVar(value="Sale Return");
        type_frame = ttk.LabelFrame(controls_frame, text="Return Type");
        type_frame.pack(fill='x', pady=(0, 10));
        ttk.Radiobutton(type_frame, text="Sale Return (from Customer)", variable=self.returns_type_var, value="Sale Return", command=self.on_returns_type_change).pack(anchor='w');
        ttk.Radiobutton(type_frame, text="Purchase Return (to Supplier)", variable=self.returns_type_var, value="Purchase Return", command=self.on_returns_type_change).pack(anchor='w');

        # Select Original Invoice or Entity
        original_inv_frame = ttk.LabelFrame(controls_frame, text="Link to Original (Optional)");
        original_inv_frame.pack(fill='x', pady=(0,10))
        ttk.Label(original_inv_frame, text="Original Invoice ID:").pack(anchor='w')
        self.returns_original_inv_id_entry = ttk.Entry(original_inv_frame, width=15)
        self.returns_original_inv_id_entry.pack(fill='x', pady=(0,5))
        ttk.Label(original_inv_frame, text="OR Select Customer/Supplier:").pack(anchor='w')

        self.returns_entity_label_var = tk.StringVar(value="Customer:");
        ttk.Label(controls_frame, textvariable=self.returns_entity_label_var).pack(anchor='w');
        self.returns_customer_combo = ttk.Combobox(controls_frame, width=35); # For Sale Return
        self.returns_customer_combo.pack(fill='x', pady=(0, 10));
        self.returns_supplier_combo = ttk.Combobox(controls_frame, width=35); # For Purchase Return

        # Initial state for entity combos
        self.returns_supplier_combo.pack_forget()
        self.returns_customer_combo.pack(fill='x', pady=(0,10)) # Default visible

        ttk.Label(controls_frame, text="Item:").pack(anchor='w');
        self.returns_item_combo = ttk.Combobox(controls_frame, width=35);
        self.returns_item_combo.pack(fill='x', pady=(0, 10));
        entry_frame = ttk.Frame(controls_frame);
        entry_frame.pack(fill='x', pady=(0, 10));
        ttk.Label(entry_frame, text="Qty:").pack(side='left');
        self.returns_qty_entry = ttk.Entry(entry_frame, width=8);
        self.returns_qty_entry.pack(side='left', padx=5);
        self.returns_qty_entry.insert(0, "1");
        ttk.Label(entry_frame, text="Price:").pack(side='left');
        self.returns_price_entry = ttk.Entry(entry_frame, width=12);
        self.returns_price_entry.pack(side='left', padx=5);
        ttk.Button(controls_frame, text="Add Item ->", command=self.add_item_to_returns_ui).pack(fill='x', pady=10);

        bill_frame = ttk.LabelFrame(form_pane, text="Current Return Items");
        bill_frame.pack(side='left', fill='both', expand=True);
        cols = ("Item Name", "Qty", "Unit", "Price", "Amount");
        self.returns_items_tree = ttk.Treeview(bill_frame, columns=cols, show="headings");
        self.returns_items_tree.pack(fill='both', expand=True);
        [self.returns_items_tree.heading(c, text=c) for c in cols];
        self.returns_items_tree.column("Item Name", width=250);
        total_frame = ttk.Frame(bill_frame);
        total_frame.pack(fill='x', pady=5);
        self.returns_total_var = tk.StringVar(value="Total: ₹ 0.00");
        ttk.Label(total_frame, textvariable=self.returns_total_var, font=("Arial", 14, "bold")).pack(side='right', padx=10);
        action_frame = ttk.Frame(bill_frame);
        action_frame.pack(fill='x', pady=5);
        ttk.Button(action_frame, text="Remove Selected Item", command=self.remove_item_from_returns_ui).pack(side='left', padx=5);
        ttk.Button(action_frame, text="SAVE RETURN", command=self.save_returns_action).pack(side='right', padx=5);

        history_pane = ttk.LabelFrame(tab, text="Return History", padding=10);
        tab.add(history_pane, weight=1);
        hist_cols = ('ID', 'Type', 'Date', 'Entity Name', 'Original Inv ID', 'Amount');
        self.returns_history_tree = ttk.Treeview(history_pane, columns=hist_cols, show='headings');
        self.returns_history_tree.pack(fill='both', expand=True);
        [self.returns_history_tree.heading(c, text=c) for c in hist_cols]
        self.returns_history_tree.bind("<Double-1>", self.on_returns_history_double_click)

        # Add Print Button for Returns History
        returns_print_frame = ttk.Frame(history_pane);
        returns_print_frame.pack(fill='x', pady=5);
        ttk.Button(returns_print_frame, text="Print Selected Return (POS 58mm)",
                   command=lambda: self._print_selected_from_history(self.returns_history_tree, 'return')).pack(side='left', padx=5)


    def on_returns_history_double_click(self, event):
        selected_item_id = self.returns_history_tree.focus()
        if not selected_item_id:
            return

        item_values = self.returns_history_tree.item(selected_item_id, 'values')
        invoice_id = int(item_values[0])
        invoice_type = item_values[1] # "Sale Return" or "Purchase Return"
        self.show_invoice_details(self.returns_history_tree, invoice_type)


    def on_returns_type_change(self):
        ret_type = self.returns_type_var.get()
        if ret_type == "Sale Return":
            self.returns_entity_label_var.set("Customer:");
            self.returns_supplier_combo.pack_forget()
            self.returns_customer_combo.pack(fill='x', pady=(0,10))
            self.returns_customer_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Customer')]
            self.returns_customer_combo.set('')
        else: # Purchase Return
            self.returns_entity_label_var.set("Supplier:");
            self.returns_customer_combo.pack_forget()
            self.returns_supplier_combo.pack(fill='x', pady=(0,10))
            self.returns_supplier_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Supplier')]
            self.returns_supplier_combo.set('')

    def add_item_to_returns_ui(self):
        item_str = self.returns_item_combo.get(); qty_str = self.returns_qty_entry.get(); price_str = self.returns_price_entry.get()
        if not all([item_str, qty_str, price_str]): messagebox.showwarning("Input Error", "Please select an item and enter quantity/price."); return
        try: qty = int(qty_str); price = float(price_str)
        except ValueError: messagebox.showerror("Input Error", "Quantity and Price must be valid numbers."); return
        item_name = item_str.split(' (')[0]; item_master = get_item_by_name(item_name)
        if not item_master: messagebox.showerror("Input Error", f"Item '{item_name}' does not exist."); return

        self.current_return_items_ui.append({'name': item_name, 'quantity': qty, 'unit_price': price});
        self.update_returns_items_tree();
        self.returns_item_combo.set('');
        self.returns_qty_entry.delete(0, tk.END); self.returns_qty_entry.insert(0, "1")
        self.returns_price_entry.delete(0, tk.END)

    def remove_item_from_returns_ui(self):
        selected_iid=self.returns_items_tree.focus();
        if selected_iid:
            self.current_return_items_ui.pop(self.returns_items_tree.index(selected_iid))
        else:
            messagebox.showwarning("Selection Error","Please select an item to remove.");
        self.update_returns_items_tree()

    def update_returns_items_tree(self):
        [self.returns_items_tree.delete(r) for r in self.returns_items_tree.get_children()];
        total = sum(i['quantity']*i['unit_price'] for i in self.current_return_items_ui)
        for item_data in self.current_return_items_ui:
            item_master = get_item_by_name(item_data['name']);
            unit = item_master['unit'] if item_master else 'N/A';
            self.returns_items_tree.insert('','end',values=(item_data['name'],item_data['quantity'],unit,f"{item_data['unit_price']:.2f}",f"{item_data['quantity']*item_data['unit_price']:.2f}"))
        self.returns_total_var.set(f"Total: ₹ {total:.2f}")

    def save_returns_action(self):
        return_type = self.returns_type_var.get()
        entity_combo = self.returns_customer_combo if return_type == "Sale Return" else self.returns_supplier_combo
        entity_str = entity_combo.get()
        original_inv_id_str = self.returns_original_inv_id_entry.get().strip()
        original_invoice_id = int(original_inv_id_str) if original_inv_id_str.isdigit() else None

        if not entity_str:
            messagebox.showerror("Error",f"Please select a {return_type.split(' ')[0]} entity.");
            return
        if not self.current_return_items_ui:
            messagebox.showerror("Error","Cannot save an empty return.");
            return

        entity_id = int(entity_str.split(':')[0])

        return_id = add_invoice({
            'type': return_type,
            'entity_id': entity_id,
            'items': self.current_return_items_ui,
            'total_amount': sum(i['quantity']*i['unit_price'] for i in self.current_return_items_ui),
            'payment_status': 'Credit', # Returns are usually "credit" transactions for the balance
            'original_invoice_id': original_invoice_id
        })

        messagebox.showinfo("Success",f"{return_type} #{return_id} recorded successfully!");
        self.clear_returns_form();
        self.update_all_views()

    def clear_returns_form(self):
        self.current_return_items_ui.clear()
        self.returns_type_var.set("Sale Return")
        self.on_returns_type_change() # Reset entity combo based on type
        self.returns_original_inv_id_entry.delete(0, tk.END)
        self.returns_item_combo.set('');
        self.returns_qty_entry.delete(0,'end');self.returns_qty_entry.insert(0,"1");
        self.returns_price_entry.delete(0,'end');
        self.update_returns_items_tree()

    def load_returns_history(self):
        [self.returns_history_tree.delete(i) for i in self.returns_history_tree.get_children()]
        all_invoices = get_invoices_with_details()
        returns = [inv for inv in all_invoices if inv['type'] in ['Sale Return', 'Purchase Return']]
        for ret in returns:
            self.returns_history_tree.insert("","end",values=(
                ret['id'], ret['type'], ret['invoice_date'], ret['entity_name'],
                ret['original_invoice_id'] if ret['original_invoice_id'] else 'N/A',
                f"{ret['total_amount']:.2f}"
            ))


    # --- NEW: Estimates Tab ---
    def create_estimates_tab(self):
        tab = ttk.PanedWindow(self.notebook, orient=tk.VERTICAL); self.notebook.add(tab, text='Estimates'); form_pane = ttk.Frame(tab, padding=10); tab.add(form_pane, weight=2); controls_frame = ttk.Frame(form_pane); controls_frame.pack(side='left', fill='y', padx=(0, 20));

        ttk.Label(controls_frame, text="Customer:").pack(anchor='w');
        self.estimate_customer_combo = ttk.Combobox(controls_frame, width=35);
        self.estimate_customer_combo.pack(fill='x', pady=(0, 10));
        self.estimate_customer_combo['values'] = [f"{e['id']}: {e['name']}" for e in get_entities('Customer')] # Only customers for estimates

        ttk.Label(controls_frame, text="Item:").pack(anchor='w');
        self.estimate_item_combo = ttk.Combobox(controls_frame, width=35);
        self.estimate_item_combo.pack(fill='x', pady=(0, 10));
        self.estimate_item_combo['values'] = [f"{i['name']} (Unit: {i['unit']}, Stock: {i['stock_quantity']})" for i in get_inventory_items()]

        entry_frame = ttk.Frame(controls_frame);
        entry_frame.pack(fill='x', pady=(0, 10));
        ttk.Label(entry_frame, text="Qty:").pack(side='left');
        self.estimate_qty_entry = ttk.Entry(entry_frame, width=8);
        self.estimate_qty_entry.pack(side='left', padx=5);
        self.estimate_qty_entry.insert(0, "1");
        ttk.Label(entry_frame, text="Price:").pack(side='left');
        self.estimate_price_entry = ttk.Entry(entry_frame, width=12);
        self.estimate_price_entry.pack(side='left', padx=5);
        ttk.Button(controls_frame, text="Add Item ->", command=self.add_item_to_estimate_ui).pack(fill='x', pady=10);

        bill_frame = ttk.LabelFrame(form_pane, text="Current Estimate Items");
        bill_frame.pack(side='left', fill='both', expand=True);
        cols = ("Item Name", "Qty", "Unit", "Price", "Amount");
        self.estimate_items_tree = ttk.Treeview(bill_frame, columns=cols, show="headings");
        self.estimate_items_tree.pack(fill='both', expand=True);
        [self.estimate_items_tree.heading(c, text=c) for c in cols];
        self.estimate_items_tree.column("Item Name", width=250);
        total_frame = ttk.Frame(bill_frame);
        total_frame.pack(fill='x', pady=5);
        self.estimate_total_var = tk.StringVar(value="Total: ₹ 0.00");
        ttk.Label(total_frame, textvariable=self.estimate_total_var, font=("Arial", 14, "bold")).pack(side='right', padx=10);
        action_frame = ttk.Frame(bill_frame);
        action_frame.pack(fill='x', pady=5);
        ttk.Button(action_frame, text="Remove Selected Item", command=self.remove_item_from_estimate_ui).pack(side='left', padx=5);
        ttk.Button(action_frame, text="SAVE ESTIMATE", command=self.save_estimate_action).pack(side='right', padx=5);

        history_pane = ttk.LabelFrame(tab, text="Estimate History", padding=10);
        tab.add(history_pane, weight=1);
        hist_cols = ('ID', 'Date', 'Customer Name', 'Amount', 'Status');
        self.estimate_history_tree = ttk.Treeview(history_pane, columns=hist_cols, show='headings');
        self.estimate_history_tree.pack(fill='both', expand=True);
        [self.estimate_history_tree.heading(c, text=c) for c in hist_cols]
        self.estimate_history_tree.bind("<Button-3>", self.show_estimate_context_menu)

        # Add Print Button for Estimate History
        estimate_print_frame = ttk.Frame(history_pane);
        estimate_print_frame.pack(fill='x', pady=5);
        ttk.Button(estimate_print_frame, text="Print Selected Estimate (POS 58mm)",
                   command=lambda: self._print_selected_from_history(self.estimate_history_tree, 'estimate')).pack(side='left', padx=5)


    def add_item_to_estimate_ui(self):
        item_str = self.estimate_item_combo.get(); qty_str = self.estimate_qty_entry.get(); price_str = self.estimate_price_entry.get()
        if not all([item_str, qty_str, price_str]): messagebox.showwarning("Input Error", "Please select an item and enter quantity/price."); return
        try: qty = int(qty_str); price = float(price_str)
        except ValueError: messagebox.showerror("Input Error", "Quantity and Price must be valid numbers."); return
        item_name = item_str.split(' (')[0]; item_master = get_item_by_name(item_name)
        if not item_master: messagebox.showerror("Input Error", f"Item '{item_name}' does not exist."); return

        self.current_estimate_items_ui.append({'name': item_name, 'quantity': qty, 'unit_price': price});
        self.update_estimate_items_tree();
        self.estimate_item_combo.set('');
        self.estimate_qty_entry.delete(0, tk.END); self.estimate_qty_entry.insert(0, "1")
        self.estimate_price_entry.delete(0, tk.END)

    def remove_item_from_estimate_ui(self):
        selected_iid=self.estimate_items_tree.focus();
        if selected_iid:
            self.current_estimate_items_ui.pop(self.estimate_items_tree.index(selected_iid))
        else:
            messagebox.showwarning("Selection Error","Please select an item to remove.");
        self.update_estimate_items_tree()

    def update_estimate_items_tree(self):
        [self.estimate_items_tree.delete(r) for r in self.estimate_items_tree.get_children()];
        total = sum(i['quantity']*i['unit_price'] for i in self.current_estimate_items_ui)
        for item_data in self.current_estimate_items_ui:
            item_master = get_item_by_name(item_data['name']);
            unit = item_master['unit'] if item_master else 'N/A';
            self.estimate_items_tree.insert('','end',values=(item_data['name'],item_data['quantity'],unit,f"{item_data['unit_price']:.2f}",f"{item_data['quantity']*item_data['unit_price']:.2f}"))
        self.estimate_total_var.set(f"Total: ₹ {total:.2f}")

    def save_estimate_action(self):
        entity_str=self.estimate_customer_combo.get()
        if not entity_str: messagebox.showerror("Error","Please select a Customer for the estimate."); return
        if not self.current_estimate_items_ui: messagebox.showerror("Error","Cannot save an empty estimate."); return

        estimate_id=add_estimate({
            'entity_id':int(entity_str.split(':')[0]),
            'items':self.current_estimate_items_ui,
            'total_amount':sum(i['quantity']*i['unit_price'] for i in self.current_estimate_items_ui),
        });
        messagebox.showinfo("Success",f"Estimate #{estimate_id} saved successfully!");
        self.clear_estimate_form();
        self.update_all_views()

    def clear_estimate_form(self):
        self.current_estimate_items_ui.clear()
        self.estimate_customer_combo.set('')
        self.estimate_item_combo.set('');
        self.estimate_qty_entry.delete(0,'end');self.estimate_qty_entry.insert(0,"1");
        self.estimate_price_entry.delete(0,'end');
        self.update_estimate_items_tree()

    def load_estimate_history(self):
        [self.estimate_history_tree.delete(i) for i in self.estimate_history_tree.get_children()]
        for est in get_estimates_with_details():
            self.estimate_history_tree.insert("","end",values=(
                est['id'], est['estimate_date'], est['entity_name'],
                f"{est['total_amount']:.2f}", est['status']
            ))

    def show_estimate_context_menu(self, event):
        selected_item_id = self.estimate_history_tree.focus()
        if not selected_item_id:
            return

        context_menu = tk.Menu(self, tearoff=0)
        context_menu.add_command(label="Convert to Invoice", command=lambda: self.convert_estimate_to_invoice(selected_item_id))
        context_menu.add_command(label="Print Estimate (POS 58mm)", command=lambda: self._print_selected_from_history(self.estimate_history_tree, 'estimate'))
        context_menu.tk_popup(event.x_root, event.y_root)

    def convert_estimate_to_invoice(self, selected_item_id):
        item_values = self.estimate_history_tree.item(selected_item_id, 'values')
        estimate_id = int(item_values[0])

        estimate_data = get_estimate_by_id(estimate_id)
        if not estimate_data:
            messagebox.showerror("Error", "Estimate not found.")
            return

        estimate_items = get_estimate_items_for_estimate(estimate_id)
        if not estimate_items:
            messagebox.showwarning("Warning", "This estimate has no items to convert to an invoice.")
            return

        self.clear_invoice_form()

        self.invoice_type_var.set("Sale")
        self.on_invoice_type_change()

        entity_id_str = f"{estimate_data['entity_id']}: {estimate_data['entity_name']}"
        self.invoice_entity_combo.set(entity_id_str)
        self.invoice_payment_status_var.set("Credit")

        for item in estimate_items:
            item_master = get_item_by_id(item['item_id'])
            if item_master:
                self.current_invoice_items_ui.append({
                    'name': item_master['name'],
                    'quantity': item['quantity'],
                    'unit_price': item['unit_price']
                })
        self.update_invoice_items_tree()

        self.switch_to_tab('Create Invoice')
        messagebox.showinfo("Conversion Ready", f"Estimate #{estimate_id} has been loaded into 'Create Invoice' tab. Please review and save.")


    # --- Inventory Tab ---
    def create_inventory_tab(self):
        tab = ttk.Frame(self.notebook); self.notebook.add(tab, text='Inventory'); view_notebook = ttk.Notebook(tab); view_notebook.pack(fill='both', expand=True, pady=10, padx=10); manage_tab = ttk.Frame(view_notebook, padding=10); view_notebook.add(manage_tab, text="Manage Items")

        add_item_frame = ttk.LabelFrame(manage_tab, text="Add New Inventory Item (Manual)"); add_item_frame.pack(fill='x', pady=(0, 10))
        self.item_entries = {};
        item_fields = {"Name": 40, "Unit (e.g., pcs, kg)": 15};
        for i, (text, width) in enumerate(item_fields.items()):
            ttk.Label(add_item_frame, text=f"{text}:").grid(row=0, column=i*2, padx=5, pady=5, sticky='w')
            key = text.split(' ')[0].lower()
            entry = ttk.Entry(add_item_frame, width=width)
            entry.grid(row=0, column=i*2+1, padx=5, pady=5, sticky='ew')
            self.item_entries[key] = entry
        ttk.Button(add_item_frame, text="Add Item", command=self.add_inventory_item_action).grid(row=1, columnspan=len(item_fields)*2, pady=10)

        excel_upload_frame = ttk.LabelFrame(manage_tab, text="Upload Items from Excel (.xlsx)"); excel_upload_frame.pack(fill='x', pady=(10, 10))

        ttk.Label(excel_upload_frame, text="Excel File Path:").grid(row=0, column=0, padx=5, pady=5, sticky='w')
        ttk.Entry(excel_upload_frame, textvariable=self.excel_file_path_var, width=50, state='readonly').grid(row=0, column=1, padx=5, pady=5, sticky='ew')
        ttk.Button(excel_upload_frame, text="Browse...", command=self.browse_excel_file).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(excel_upload_frame, text="Upload Items", command=self.upload_items_from_excel).grid(row=1, columnspan=3, pady=10)
        ttk.Label(excel_upload_frame, text="Expected columns in Excel: 'ITEMS CODE', 'QTY. UNIT'\n(Case-insensitive and trimmed. Existing items will be skipped)", foreground="gray").grid(row=2, columnspan=3, padx=5, pady=5)

        stock_levels_tab = ttk.Frame(view_notebook); view_notebook.add(stock_levels_tab, text="Current Stock Levels"); stock_cols = ('ID', 'Item Name', 'Unit', 'Quantity In Stock'); self.stock_levels_tree = ttk.Treeview(stock_levels_tab, columns=stock_cols, show='headings'); self.stock_levels_tree.pack(fill='both', expand=True); [self.stock_levels_tree.heading(c, text=c) for c in stock_cols]; log_tab = ttk.Frame(view_notebook); view_notebook.add(log_tab, text="Transaction Log"); log_cols = ('ID', 'Date', 'Item Name', 'Type', 'Qty', 'Unit', 'Price'); self.inventory_log_tree = ttk.Treeview(log_tab, columns=log_cols, show='headings'); self.inventory_log_tree.pack(fill='both', expand=True); [self.inventory_log_tree.heading(c, text=c) for c in log_cols]

    def create_statements_tab(self):
        tab=ttk.Frame(self.notebook,padding=10);self.notebook.add(tab,text='Statements'); top_frame=ttk.Frame(tab);top_frame.pack(fill='x',pady=5);ttk.Label(top_frame,text="Select Entity:").pack(side='left',padx=5);self.statement_entity_combo=ttk.Combobox(top_frame,width=40);self.statement_entity_combo.pack(side='left',padx=5); ttk.Button(top_frame,text="Generate Statement",command=self.generate_statement_action).pack(side='left',padx=10); statement_frame=ttk.LabelFrame(tab,text="Account Statement");statement_frame.pack(fill='both',expand=True,pady=10);cols=('Date','Description','Debit','Credit','Balance');self.statement_tree=ttk.Treeview(statement_frame,columns=cols,show='headings');self.statement_tree.pack(side='left',fill='both',expand=True); [self.statement_tree.heading(c,text=c) for c in cols]; action_frame=ttk.Frame(statement_frame);action_frame.pack(side='right',fill='y',padx=10);self.balance_var=tk.StringVar(value="Balance: ₹ 0.00");ttk.Label(action_frame,textvariable=self.balance_var,font=("Arial",14,"bold")).pack(pady=10); ttk.Button(action_frame,text="Generate PDF",command=self.statement_pdf_action).pack(fill='x',pady=5)
    def create_payments_tab(self):
        tab=ttk.PanedWindow(self.notebook,orient=tk.HORIZONTAL);self.notebook.add(tab,text='Payments'); left_pane=ttk.Frame(tab,padding=20);tab.add(left_pane,weight=2);ttk.Label(left_pane,text="Enter Payment",font=("Arial",16,"bold")).pack(anchor='w',pady=(0,20));ttk.Label(left_pane,text="Select Entity:").pack(anchor='w');self.payment_entity_combo=ttk.Combobox(left_pane,width=40);self.payment_entity_combo.pack(fill='x',pady=(0,10)); ttk.Label(left_pane,text="Amount:").pack(anchor='w');self.payment_amount_entry=ttk.Entry(left_pane,width=40);self.payment_amount_entry.pack(fill='x',pady=(0,10));self.payment_mode_var=tk.StringVar(value="Online");ttk.Radiobutton(left_pane,text="Cash",variable=self.payment_mode_var,value="Cash").pack(anchor='w');ttk.Radiobutton(left_pane,text="Online",variable=self.payment_mode_var,value="Online").pack(anchor='w'); ttk.Button(left_pane,text="Add Payment Entry",command=self.add_payment_action).pack(pady=20); right_pane=ttk.Frame(tab);tab.add(right_pane,weight=3);qr_frame=ttk.Frame(right_pane);qr_frame.pack(fill='x',pady=10);self.qr_photo=None;self.qr_label=ttk.Label(qr_frame,text="QR Code not found.");self.qr_label.pack(side='left',padx=20);self.load_qr_code(); ttk.Button(qr_frame,text="Send on WhatsApp",command=self.open_whatsapp_with_copy).pack(side='left'); history_frame=ttk.LabelFrame(right_pane,text="Payment History");history_frame.pack(fill='both',expand=True,pady=10);cols=('ID','Date','Name','Amount','Mode');self.payments_tree=ttk.Treeview(history_frame,columns=cols,show='headings');self.payments_tree.pack(fill='both',expand=True); [self.payments_tree.heading(c, text=c) for c in cols]
    def create_entities_tab(self):
        tab=ttk.Frame(self.notebook,padding=10);self.notebook.add(tab,text='Entities (Customers/Suppliers)'); form=ttk.LabelFrame(tab,text="Add New Entity");form.pack(fill="x",padx=10,pady=5); self.entity_entries={}; fields={"Name":30,"Phone":20,"Email":30,"Address":40};
        for i,(text,width) in enumerate(fields.items()): ttk.Label(form,text=f"{text}:").grid(row=i//2,column=(i%2)*3,padx=5,pady=5,sticky='w'); entry=ttk.Entry(form,width=width);entry.grid(row=i//2,column=(i%2)*3+1,padx=5,pady=5,sticky='ew');self.entity_entries[text.lower()]=entry
        self.entity_type_var=tk.StringVar(value="Customer");type_frame=ttk.Frame(form);type_frame.grid(row=len(fields)//2,column=0,columnspan=2,pady=5); ttk.Radiobutton(type_frame,text="Customer",variable=self.entity_type_var,value="Customer").pack(side='left',padx=5); ttk.Radiobutton(type_frame,text="Supplier",variable=self.entity_type_var,value="Supplier").pack(side='left',padx=5); ttk.Button(form,text="Add Entity",command=self.add_entity_action).grid(row=len(fields)//2,column=3,padx=10); list_frame=ttk.LabelFrame(tab,text="Entity List");list_frame.pack(fill="both",expand=True,padx=10,pady=5); cols=("ID","Name","Type","Phone","Email","Address");self.entity_tree=ttk.Treeview(list_frame,columns=cols,show="headings");self.entity_tree.pack(fill="both",expand=True); [self.entity_tree.heading(c, text=c) for c in cols]



    def add_entity_action(self): name=self.entity_entries['name'].get(); add_entity(name,self.entity_type_var.get(),self.entity_entries['phone'].get(),self.entity_entries['email'].get(),self.entity_entries['address'].get()) if name else messagebox.showerror("Error","Entity Name is required."); [e.delete(0,'end') for e in self.entity_entries.values()]; self.update_all_views()
    def load_entities_list(self): [self.entity_tree.delete(i) for i in self.entity_tree.get_children()]; [self.entity_tree.insert("","end",values=(e['id'],e['name'],e['type'],e['phone'],e['email'],e['address'])) for e in get_entities()]

    def on_invoice_type_change(self):
        inv_type=self.invoice_type_var.get();
        entity_type="Customer" if inv_type=="Sale" else "Supplier";
        self.entity_label_var.set(f"{entity_type}:");
        self.invoice_entity_combo['values']=[f"{e['id']}: {e['name']}" for e in get_entities(entity_type)];
        self.invoice_entity_combo.set('')

    def refresh_invoice_form_combos(self):
        self.on_invoice_type_change();
        items=[f"{i['name']} (Unit: {i['unit']}, Stock: {i['stock_quantity']})" for i in get_inventory_items()];
        self.invoice_item_combo['values']=items;
        self.invoice_item_combo.set('')

        self.returns_item_combo['values'] = items
        self.estimate_item_combo['values'] = items


    def add_item_to_invoice_ui(self):
        item_str = self.invoice_item_combo.get(); qty_str = self.invoice_qty_entry.get(); price_str = self.invoice_price_entry.get()
        if not all([item_str, qty_str, price_str]): messagebox.showwarning("Input Error", "Please select an item and enter quantity/price."); return
        try: qty = int(qty_str); price = float(price_str)
        except ValueError: messagebox.showerror("Input Error", "Quantity and Price must be valid numbers."); return
        item_name = item_str.split(' (')[0]; item_master = get_item_by_name(item_name)
        if not item_master: messagebox.showerror("Input Error", f"Item '{item_name}' does not exist."); return
        if self.invoice_type_var.get() == "Sale" and item_master['stock_quantity'] < qty: messagebox.showerror("Stock Error", f"Not enough stock for {item_name}. Only {item_master['stock_quantity']} available."); return
        self.current_invoice_items_ui.append({'name': item_name, 'quantity': qty, 'unit_price': price}); self.update_invoice_items_tree(); self.invoice_item_combo.set('')
    def remove_item_from_invoice_ui(self): selected_iid=self.invoice_items_tree.focus(); self.current_invoice_items_ui.pop(self.invoice_items_tree.index(selected_iid)) if selected_iid else messagebox.showwarning("Selection Error","Please select an item to remove."); self.update_invoice_items_tree()
    def update_invoice_items_tree(self):
        [self.invoice_items_tree.delete(r) for r in self.invoice_items_tree.get_children()]; total = sum(i['quantity']*i['unit_price'] for i in self.current_invoice_items_ui)
        for item_data in self.current_invoice_items_ui: item_master = get_item_by_name(item_data['name']); unit = item_master['unit'] if item_master else 'N/A'; self.invoice_items_tree.insert('','end',values=(item_data['name'],item_data['quantity'],unit,f"{item_data['unit_price']:.2f}",f"{item_data['quantity']*item_data['unit_price']:.2f}"))
        self.invoice_total_var.set(f"Total: ₹ {total:.2f}")

    def save_invoice_action(self):
        entity_str=self.invoice_entity_combo.get()
        if not entity_str: messagebox.showerror("Error",f"Please select a {self.invoice_type_var.get()}."); return
        if not self.current_invoice_items_ui: messagebox.showerror("Error","Cannot save an empty invoice."); return

        invoice_id=add_invoice({
            'type':self.invoice_type_var.get(),
            'entity_id':int(entity_str.split(':')[0]),
            'items':self.current_invoice_items_ui,
            'total_amount':sum(i['quantity']*i['unit_price'] for i in self.current_invoice_items_ui),
            'payment_status': self.invoice_payment_status_var.get()
        });
        messagebox.showinfo("Success",f"{self.invoice_type_var.get()} Invoice #{invoice_id} saved successfully!");
        self.clear_invoice_form();
        self.update_all_views()

    def clear_invoice_form(self):
        self.current_invoice_items_ui.clear();
        self.invoice_entity_combo.set('');
        self.invoice_item_combo.set('');
        self.invoice_qty_entry.delete(0,'end');self.invoice_qty_entry.insert(0,"1");
        self.invoice_price_entry.delete(0,'end');
        self.invoice_payment_status_var.set("Credit")
        self.update_invoice_items_tree()

    def load_invoice_history(self):
        [self.invoice_history_tree.delete(i) for i in self.invoice_history_tree.get_children()];
        all_invoices = get_invoices_with_details()
        # Filter out returns from the main invoice history to avoid duplication with 'Return History'
        non_return_invoices = [inv for inv in all_invoices if inv['type'] not in ['Sale Return', 'Purchase Return']]
        [self.invoice_history_tree.insert("","end",values=(inv['id'],inv['type'],inv['invoice_date'],inv['entity_name'],f"{inv['total_amount']:.2f}", inv['payment_status'])) for inv in non_return_invoices]

    def _print_pos_receipt_from_details(self, doc_id, doc_type_from_ledger):
        """
        Helper for printing directly from the daily ledger details pop-up.
        doc_type_from_ledger will be 'Sale', 'Purchase', 'Sale Return', 'Purchase Return'.
        """
        # Convert the display type to the identifier expected by _generate_pos_receipt_pdf
        actual_doc_type_identifier = doc_type_from_ledger.replace(' ', '_').lower()

        try:
            pdf_file = _generate_pos_receipt_pdf(actual_doc_type_identifier, doc_id)
            if pdf_file:
                messagebox.showinfo("Print Initiated", f"Opening {doc_type_from_ledger} #{doc_id} for printing. "
                                   "Please ensure your POS printer is selected in the print dialog.")
                webbrowser.open_new(pdf_file)
            else:
                messagebox.showerror("Print Error", f"Could not generate PDF for {doc_type_from_ledger} #{doc_id}.")
        except Exception as e:
            messagebox.showerror("Print Error", f"An error occurred while trying to print: {e}")

    def _print_selected_from_history(self, tree, doc_type_key):
        """
        Generic function to print selected document from any history tree.
        doc_type_key can be 'invoice', 'return', or 'estimate'.
        """
        selected_item_id = tree.focus()
        if not selected_item_id:
            messagebox.showwarning("No Selection", "Please select an item from the list to print.")
            return

        item_values = tree.item(selected_item_id, 'values')
        doc_id = int(item_values[0])

        actual_doc_type_identifier = ""
        if doc_type_key == 'return':
            # item_values[1] holds the specific type for returns history ('Sale Return' or 'Purchase Return')
            actual_doc_type_identifier = item_values[1].replace(' ', '_').lower() # e.g., 'sale_return', 'purchase_return'
        elif doc_type_key == 'invoice':
            # item_values[1] holds the specific type for invoice history ('Sale' or 'Purchase')
            actual_doc_type_identifier = item_values[1].lower() # e.g., 'sale', 'purchase'
        elif doc_type_key == 'estimate':
            actual_doc_type_identifier = 'estimate'
        else:
            messagebox.showerror("Print Error", "Could not determine document type for printing.")
            return

        try:
            pdf_file = _generate_pos_receipt_pdf(actual_doc_type_identifier, doc_id)
            if pdf_file:
                messagebox.showinfo("Print Initiated", f"Opening {actual_doc_type_identifier.replace('_', ' ').title()} #{doc_id} for printing. "
                                   "Please ensure your POS printer is selected in the print dialog.")
                webbrowser.open_new(pdf_file)
            else:
                messagebox.showerror("Print Error", f"Could not generate PDF for {actual_doc_type_identifier.replace('_', ' ').title()} #{doc_id}.")
        except Exception as e:
            messagebox.showerror("Print Error", f"An error occurred while trying to print: {e}")


    def add_inventory_item_action(self):
        name = self.item_entries['name'].get().strip();
        unit = self.item_entries['unit'].get().strip();

        if not all([name, unit]):
            messagebox.showerror("Error", "Name and Unit are required for new inventory items.");
            return

        if add_inventory_item(name, unit):
            messagebox.showinfo("Success", f"Item '{name}' added successfully.");
            [e.delete(0, 'end') for e in self.item_entries.values()];
            self.update_all_views()
        else:
            messagebox.showerror("Error", f"An item with the name '{name}' already exists.")

    def browse_excel_file(self):
        file_path = filedialog.askopenfilename(
            title="Select Excel File",
            filetypes=[("Excel files", "*.xlsx")]
        )
        if file_path:
            self.excel_file_path_var.set(file_path)

    def upload_items_from_excel(self):
        file_path = self.excel_file_path_var.get()
        if not file_path:
            messagebox.showwarning("No File Selected", "Please select an Excel file first.");
            return

        added_count = 0
        skipped_count = 0
        errors = []

        try:
            df = pd.read_excel(file_path)

            normalized_to_original_cols = {col.strip().upper(): col for col in df.columns}

            required_normalized_cols = ['ITEMS CODE', 'QTY. UNIT']

            if not all(col in normalized_to_original_cols for col in required_normalized_cols):
                missing_cols = [col for col in required_normalized_cols if col not in normalized_to_original_cols]
                messagebox.showerror("Excel Format Error",
                                     f"Excel file must contain columns: {', '.join(missing_cols)}. "
                                     f"Please ensure column headers are exactly as expected (case-insensitive and trimmed spaces).");
                return

            item_code_col_actual = normalized_to_original_cols['ITEMS CODE']
            qty_unit_col_actual = normalized_to_original_cols['QTY. UNIT']

            for index, row in df.iterrows():
                item_code = str(row[item_code_col_actual]).strip()
                unit = str(row[qty_unit_col_actual]).strip()

                if not item_code or not unit:
                    errors.append(f"Row {index+2}: '{item_code_col_actual}' or '{qty_unit_col_actual}' is empty. Skipping entry.")
                    continue

                if add_inventory_item(item_code, unit):
                    added_count += 1
                else:
                    skipped_count += 1
                    errors.append(f"Row {index+2}: Item '{item_code}' already exists. Skipping.")

            if added_count > 0 or skipped_count > 0:
                summary_msg = f"Excel Upload Complete:\nAdded {added_count} new items.\nSkipped {skipped_count} existing items."
                if errors:
                    summary_msg += "\n\nDetails:\n" + "\n".join(errors[:5])
                    if len(errors) > 5:
                        summary_msg += f"\n...and {len(errors) - 5} more."
                messagebox.showinfo("Upload Summary", summary_msg)
            else:
                messagebox.showinfo("Upload Summary", "No new items found or added from the Excel file.")

            self.excel_file_path_var.set("")
            self.update_all_views()

        except FileNotFoundError:
            messagebox.showerror("File Error", "Selected Excel file not found.")
        except pd.errors.EmptyDataError:
            messagebox.showerror("Excel Error", "The Excel file is empty.")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred during Excel processing: {str(e)}")


    def load_inventory_log(self):
        [self.inventory_log_tree.delete(i) for i in self.inventory_log_tree.get_children()]; item_details = {item['id']: {'name': item['name'], 'unit': item.get('unit', 'pcs')} for item in get_inventory_items()}
        for row in get_inventory_log(): details = item_details.get(row['item_id'], {'name': 'N/A', 'unit': 'N/A'}); self.inventory_log_tree.insert('','end',values=(row['id'],row['transaction_date'],details['name'],row['transaction_type'],row['quantity'],details['unit'],f"{row.get('unit_price',0):.2f}"))
    def load_current_stock_levels(self): [self.stock_levels_tree.delete(i) for i in self.stock_levels_tree.get_children()]; [self.stock_levels_tree.insert('', 'end', values=(row['id'], row['name'], row.get('unit', 'pcs'), row['stock_quantity'])) for row in get_inventory_items()]
    def generate_statement_action(self):
        entity_str=self.statement_entity_combo.get();
        if not entity_str:return
        entity_id=int(entity_str.split(':')[0]);transactions,balance=get_entity_statement(entity_id); [self.statement_tree.delete(i) for i in self.statement_tree.get_children()]; [self.statement_tree.insert('','end',values=(t['date'],t['desc'],f"{t['debit']:.2f}",f"{t['credit']:.2f}",f"{t['balance']:.2f}")) for t in transactions]; self.balance_var.set(f"Balance: ₹ {balance:.2f}")
    def statement_pdf_action(self): entity_str=self.statement_entity_combo.get(); filename=create_statement_pdf(int(entity_str.split(':')[0])) if entity_str else messagebox.showwarning("Warning","Please generate a statement first."); messagebox.showinfo("Success",f"Statement PDF '{filename}' created.") if filename else None
    def open_whatsapp_with_copy(self): self.clipboard_clear(); self.clipboard_append(WHATSAPP_MESSAGE_TO_COPY); self.update(); webbrowser.open(WHATSAPP_LINK); messagebox.showinfo("Message Copied", f"The message '{WHATSAPP_MESSAGE_TO_COPY}' has been copied.\nPlease paste it into the WhatsApp chat.")
    def add_payment_action(self):
        entity_str=self.payment_entity_combo.get();amount_str=self.payment_amount_entry.get()
        if not all([entity_str,amount_str]): messagebox.showerror("Error","Please select an entity and enter an amount."); return
        try: add_payment(int(entity_str.split(':')[0]),float(amount_str),self.payment_mode_var.get(),""); messagebox.showinfo("Success","Payment recorded.")
        except ValueError: messagebox.showerror("Input Error","Amount must be a number.")
        finally: self.payment_amount_entry.delete(0,'end'); self.update_all_views()
    def load_payments_history(self): [self.payments_tree.delete(i) for i in self.payments_tree.get_children()]; [self.payments_tree.insert('','end',values=(row['id'],row['payment_date'],row['entity_name'],f"{row['amount']:.2f}",row['payment_mode'])) for row in get_payments()]
    def load_qr_code(self):
        qr_path=self.company_profile.get('qr_path')
        if qr_path and os.path.exists(qr_path):
            try: from PIL import Image,ImageTk;img=Image.open(qr_path);img.thumbnail((150,150));self.qr_photo=ImageTk.PhotoImage(img); self.qr_label.config(image=self.qr_photo,text="")
            except ImportError: self.qr_label.config(text="Pillow library not installed.")

    def check_for_updates(self):
        """Manually triggered update check"""
        try:
            if is_update_available():
                if messagebox.askyesno("Update Available",
                    "A new version is available. Would you like to update now?"):
                    self.perform_update()
            else:
                messagebox.showinfo("No Updates",
                    f"You are running the latest version ({CURRENT_VERSION}).")
        except Exception as e:
            messagebox.showerror("Update Check Failed",
                f"Could not check for updates: {str(e)}")

    def periodic_update_check(self):
        """Automatic update check that runs periodically"""
        try:
            if is_update_available():
                response = messagebox.askyesno("Update Available",
                    "A new version is available. Would you like to update now?")
                if response:
                    self.perform_update()
        except Exception:
            pass  # Silent failure for automatic checks
        finally:
            # Schedule next check
            self.after(300000, self.periodic_update_check)  # Check every 5 minutes

    def perform_update(self):
        """Handles the update process."""
        try:
            version_info = get_latest_version_info()
            if not version_info:
                messagebox.showerror("Update Failed", "Could not retrieve update information.")
                return

            # download_and_install_update will launch a separate batch script
            # and expects the current application to terminate.
            success, message = download_and_install_update(version_info)

            if success:
                self.destroy() # Close the current application instance for the update to proceed.
                # The batch script will take over from here to replace the EXE and restart the new version.
            else:
                messagebox.showerror("Update Failed", message)

        except Exception as e:
            messagebox.showerror("Update Failed", f"Error during update process: {str(e)}")

# ==============================================================================
#  5. MAIN EXECUTION BLOCK
# ==============================================================================
if __name__ == "__main__":
    app = EaseYourAccountsApp()
    app.mainloop()