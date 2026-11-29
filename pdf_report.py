"""PDF rendering for asset allocation reports."""

import datetime
import os
from html import escape
from itertools import zip_longest

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table as RLTable, TableStyle, Paragraph, Spacer, PageBreak

def _create_pdf_table(data, has_total_row=True):
    """Create a styled ReportLab table."""
    pdf_table = RLTable(data)
    style = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4a90e2')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('GRID', (0, 0), (-1, -1), 1, colors.grey),
    ]
    if has_total_row:
        style.extend([
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e8f4f8')),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ])
    pdf_table.setStyle(TableStyle(style))
    return pdf_table

def _add_allocation_summary(elements, heading_style, summary_data, total_val, title_text):
    """Add allocation summary section to PDF."""
    elements.append(Paragraph(title_text, heading_style))
    data = [['Asset Class', 'Dollars', 'Percentage']]
    for _, item in summary_data.iterrows():
        data.append([item['Asset Class'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    data.append(['TOTAL', f"${total_val:,.2f}", "100.00%"])
    elements.append(_create_pdf_table(data))
    elements.append(Spacer(1, 0.3*inch))

def _add_allocation_summaries_side_by_side(elements, heading_style, data_dict):
    """Add allocation summary and allocation minus cash tables side by side."""
    # Build left table (Detailed Allocation Summary)
    left_heading = Paragraph("Detailed Allocation Summary", heading_style)
    left_data = [['Asset Class', 'Dollars', 'Percentage']]
    for _, item in data_dict['summary_data'].iterrows():
        left_data.append([item['Asset Class'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    left_data.append(['TOTAL', f"${data_dict['total_val']:,.2f}", "100.00%"])
    left_table = _create_pdf_table(left_data)

    # Build right table (Detailed Allocation Minus Cash)
    right_heading = Paragraph("Detailed Allocation Minus Cash", heading_style)
    right_data = [['Asset Class', 'Dollars', 'Percentage']]
    for _, item in data_dict['summary_minus_cash_data'].iterrows():
        right_data.append([item['Asset Class'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    right_data.append(['TOTAL', f"${data_dict['total_minus_cash']:,.2f}", "100.00%"])
    right_table = _create_pdf_table(right_data)

    # Create a container table to hold both tables side by side
    container_data = [
        [left_heading, right_heading],
        [left_table, right_table]
    ]
    container_table = RLTable(container_data, colWidths=[4.25*inch, 4.25*inch])
    container_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ]))
    elements.append(container_table)
    elements.append(Spacer(1, 0.3*inch))

def _add_cash_tables_side_by_side(elements, heading_style, cash_data, cash_totals_data, account_display_name):
    """Add cash summary and cash by account tables side by side on a new page."""
    # Page title
    elements.append(Paragraph("Cash Analysis", heading_style))
    elements.append(Spacer(1, 0.2*inch))

    # Build left table (Uninvested Money by Account and Symbol)
    left_heading = Paragraph("Uninvested Money by Account and Symbol", heading_style)
    if len(cash_data) > 0:
        left_data = [['Account', 'Symbol', 'Dollars']]
        for _, item in cash_data.iterrows():
            left_data.append([account_display_name(str(item['Account'])), str(item['Symbol']), f"${item['Total']:,.2f}"])
        left_data.append(['TOTAL', '', f"${cash_data['Total'].sum():,.2f}"])
    else:
        left_data = [['Account', 'Symbol', 'Dollars'], ['No cash positions', '', '']]
    left_table = _create_pdf_table(left_data)

    # Build right table (Cash in Each Account)
    right_heading = Paragraph("Cash in Each Account", heading_style)
    if len(cash_totals_data) > 0:
        right_data = [['Account', 'Cash Amount']]
        for _, item in cash_totals_data.iterrows():
            right_data.append([account_display_name(str(item['Account'])), f"${item['Total']:,.2f}"])
        cash_sum = cash_totals_data['Total'].sum()
        right_data.append(['TOTAL', f"${cash_sum:,.2f}"])
    else:
        right_data = [['Account', 'Cash Amount'], ['No cash positions', '']]
    right_table = _create_pdf_table(right_data)

    # Create a container table to hold both tables side by side
    container_data = [
        [left_heading, right_heading],
        [left_table, right_table]
    ]
    container_table = RLTable(container_data, colWidths=[5*inch, 3.5*inch])
    container_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ]))
    elements.append(container_table)
    elements.append(Spacer(1, 0.3*inch))

def _add_aggregated_table(elements, heading_style, agg_data, total_agg_value):
    """Add aggregated stock vs bonds section to PDF."""
    elements.append(Paragraph("Stock vs Bonds or CDs", heading_style))
    data = [['Category', 'Dollars', 'Percentage']]
    for _, item in agg_data.iterrows():
        data.append([item['Category'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    data.append(['TOTAL', f"${total_agg_value:,.2f}", "100.00%"])
    elements.append(_create_pdf_table(data))

def _add_us_vs_international_table(elements, heading_style, us_intl_data, total_val):
    """Add US vs International stocks section to PDF."""
    elements.append(Paragraph("US vs International Stocks (Minus Cash)", heading_style))
    data = [['Category', 'Dollars', 'Percentage']]
    for _, item in us_intl_data.iterrows():
        data.append([item['Category'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    data.append(['TOTAL', f"${total_val:,.2f}", "100.00%"])
    elements.append(_create_pdf_table(data))

def _add_invested_summary(elements, heading_style, invested_data):
    """Add invested vs not invested section to PDF."""
    elements.append(Paragraph("Invested vs Not Invested", heading_style))
    data = [['Status', 'Dollars', 'Percentage']]
    for _, item in invested_data.iterrows():
        data.append([item['Status'], f"${item['Dollars']:,.2f}", f"{item['Percentage']:.2f}%"])
    data.append(['TOTAL', f"${invested_data['Dollars'].sum():,.2f}", "100.00%"])
    elements.append(_create_pdf_table(data))

def _add_account_tables(elements, heading_style, accounts_data):
    """Add the account list and grouped accounts side by side to the PDF."""
    cell_style = ParagraphStyle('AccountCell', fontSize=8, leading=10)
    left_data = [['Account', 'Type', 'Holdings']]
    for _, item in accounts_data.iterrows():
        left_data.append([
            Paragraph(escape(str(item['Account'])), cell_style),
            Paragraph(escape(str(item['Account_Type'])), cell_style),
            str(int(item['Holdings']))
        ])
    right_data = [['Type', 'Account', 'Count']]
    group_rows = []
    for group_name, group in accounts_data.groupby('Account_Type', dropna=False):
        group_rows.append(len(right_data) + 1)
        right_data.append([Paragraph(escape(str(group_name)), cell_style), '', str(len(group))])
        for grouped_name in group['Account']:
            right_data.append(['', Paragraph(escape(str(grouped_name)), cell_style), ''])
    right_data.append(['TOTAL', '', str(len(accounts_data))])
    pdf_table = RLTable(
        [[Paragraph("Available Accounts", heading_style), '', '', '',
          Paragraph("Accounts by Type", heading_style), '', '']]
        + [left + [''] + right for left, right in zip_longest(
            left_data, right_data, fillvalue=['', '', ''])],
        colWidths=[2.3*inch, inch, 0.65*inch, 0.15*inch, 0.95*inch, 2.5*inch, 0.55*inch],
        repeatRows=2,
    )
    style = [
        ('SPAN', (0, 0), (2, 0)),
        ('SPAN', (4, 0), (6, 0)),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BACKGROUND', (0, 1), (2, 1), colors.HexColor('#4a90e2')),
        ('BACKGROUND', (4, 1), (6, 1), colors.HexColor('#4a90e2')),
        ('TEXTCOLOR', (0, 1), (2, 1), colors.whitesmoke),
        ('TEXTCOLOR', (4, 1), (6, 1), colors.whitesmoke),
        ('FONTNAME', (0, 1), (-1, 1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 1), (-1, 1), 8),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 12),
        ('ALIGN', (2, 1), (2, -1), 'RIGHT'),
        ('ALIGN', (6, 1), (6, -1), 'RIGHT'),
        ('GRID', (0, 1), (2, len(left_data)), 1, colors.grey),
        ('GRID', (4, 1), (6, len(right_data)), 1, colors.grey),
        ('BACKGROUND', (4, len(right_data)), (6, len(right_data)), colors.HexColor('#e8f4f8')),
        ('FONTNAME', (4, len(right_data)), (6, len(right_data)), 'Helvetica-Bold'),
    ]
    for group_index in group_rows:
        style.append(('BACKGROUND', (4, group_index), (6, group_index), colors.HexColor('#f2f2f2')))
        style.append(('FONTNAME', (6, group_index), (6, group_index), 'Helvetica-Bold'))
    pdf_table.setStyle(TableStyle(style))
    elements.append(pdf_table)

def _add_asset_location_table(elements, heading_style, asset_location_data):
    """Add asset location table section to PDF."""
    elements.append(Paragraph("Asset Location (Tax Efficiency Planning)", heading_style))
    data = [['Account', 'Type', 'Stocks', 'Bonds', 'Total']]
    for _, item in asset_location_data.iterrows():
        data.append([
            item['Account'],
            item['Account_Type'],
            f"${item['Stocks']:,.2f}",
            f"${item['Bonds']:,.2f}",
            f"${item['Total']:,.2f}"
        ])
    data.append(['TOTAL', '',
                 f"${asset_location_data['Stocks'].sum():,.2f}",
                 f"${asset_location_data['Bonds'].sum():,.2f}",
                 f"${asset_location_data['Total'].sum():,.2f}"])
    elements.append(_create_pdf_table(data))

def _add_asset_location_by_type_table(elements, heading_style, by_type_data):
    """Add asset location grouped by account type table to PDF."""
    elements.append(Paragraph("Asset Location by Account Type", heading_style))
    data = [['Type', 'Stocks', 'Bonds', 'Total', 'Efficiency']]

    # Build data rows
    for _, item in by_type_data.iterrows():
        data.append([
            str(item['Account_Type']),
            f"${item['Stocks']:,.2f}",
            f"${item['Bonds']:,.2f}",
            f"${item['Total']:,.2f}",
            str(item['Efficiency'])
        ])
    data.append(['TOTAL',
                 f"${by_type_data['Stocks'].sum():,.2f}",
                 f"${by_type_data['Bonds'].sum():,.2f}",
                 f"${by_type_data['Total'].sum():,.2f}",
                 ''])

    # Create table with custom styling for efficiency column
    pdf_table = RLTable(data)
    style = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4a90e2')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('GRID', (0, 0), (-1, -1), 1, colors.grey),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e8f4f8')),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]

    # Add color styling for efficiency column (column index 4)
    for row_idx in range(1, len(data) - 1):  # Skip header and total row
        efficiency_val = data[row_idx][4]
        if efficiency_val == 'Efficient':
            style.append(('TEXTCOLOR', (4, row_idx), (4, row_idx), colors.green))
            style.append(('FONTNAME', (4, row_idx), (4, row_idx), 'Helvetica-Bold'))
        elif 'Inefficient' in efficiency_val:
            style.append(('TEXTCOLOR', (4, row_idx), (4, row_idx), colors.red))
            style.append(('FONTNAME', (4, row_idx), (4, row_idx), 'Helvetica-Bold'))
        # N/A stays default color

    pdf_table.setStyle(TableStyle(style))
    elements.append(pdf_table)

def generate_pdf(data_dict, account_display_name, accounts_filter=None):
    """Generate a PDF report of the asset allocation analysis.

    Args:
        data_dict: Dictionary containing all data needed for PDF generation with keys:
                  'summary_data', 'total_val', 'cash_data', 'cash_totals_data',
                  'summary_minus_cash_data', 'total_minus_cash', 'agg_data',
                  'total_agg_val', 'invested_data', 'accounts_data'
        account_display_name: Function that formats an account ID for display
        accounts_filter: Optional list of account names to filter by
    """
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if accounts_filter:
        filename = f"asset_allocation_report_{'-'.join(accounts_filter)}_{timestamp}.pdf"
    else:
        filename = f"asset_allocation_report_all_{timestamp}.pdf"

    os.makedirs('reports', exist_ok=True)
    filename = os.path.join('reports', filename)
    doc = SimpleDocTemplate(filename, pagesize=landscape(letter))
    elements = []
    styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'],
                                 fontSize=16, textColor=colors.HexColor('#1f77b4'))
    heading_style = ParagraphStyle('CustomHeading', parent=styles['Heading2'],
                                   fontSize=10, spaceAfter=8)

    # Title
    if accounts_filter:
        title_text = f"Asset Allocation Report - Accounts: {', '.join(accounts_filter)}"
    else:
        title_text = "Asset Allocation Report - All Accounts"
    title = Paragraph(title_text, title_style)
    elements.append(title)
    elements.append(Spacer(1, 0.2*inch))

    # Timestamp
    timestamp_text = f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    elements.append(Paragraph(timestamp_text, styles['Normal']))
    elements.append(Spacer(1, 0.3*inch))

    # 1 & 2. Allocation summaries side by side
    _add_allocation_summaries_side_by_side(elements, heading_style, data_dict)

    # 3. Stock vs Bonds or CDs (same page)
    _add_aggregated_table(elements, heading_style, data_dict['agg_data'],
                         data_dict['total_agg_val'])

    # 3b. US vs International Stocks (same page)
    _add_us_vs_international_table(elements, heading_style, data_dict['us_intl_data'],
                                   data_dict['total_us_intl'])

    # Page break before cash analysis
    elements.append(PageBreak())

    # 4 & 5. Cash tables on their own page
    _add_cash_tables_side_by_side(elements, heading_style, data_dict['cash_data'],
                                  data_dict['cash_totals_data'], account_display_name)

    # 6. Invested vs Not Invested (same page as cash analysis)
    _add_invested_summary(elements, heading_style, data_dict['invested_data'])

    # Page break before available accounts
    elements.append(PageBreak())

    # 7. Available Accounts
    _add_account_tables(elements, heading_style, data_dict['accounts_data'])

    # 8. Asset Location Tables (Tax Efficiency Planning)
    elements.append(PageBreak())
    _add_asset_location_table(elements, heading_style, data_dict['asset_location_data'])
    elements.append(Spacer(1, 0.2*inch))
    _add_asset_location_by_type_table(elements, heading_style, data_dict['asset_location_by_type_data'])

    # Build PDF
    doc.build(elements)
    return filename
