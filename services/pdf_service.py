import os
import matplotlib
matplotlib.use('Agg')  # Headless backend
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from datetime import datetime

from db import get_transactions_for_month, CATEGORIES, get_user, get_currency_label
from services.ai_service import generate_motivational_quote

# Configure matplotlib for Cyrillic support
plt.rcParams['font.sans-serif'] = ['Arial', 'DejaVu Sans', 'Liberation Sans', 'sans-serif']
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['axes.unicode_minus'] = False

# Setup ReportLab font
FONT_NAME = 'Helvetica'  # Default fallback
FONT_BOLD_NAME = 'Helvetica-Bold'

# Try to load Arial for Cyrillic/Uzbek characters support in ReportLab on Windows
arial_path = "C:\\Windows\\Fonts\\arial.ttf"
arial_bold_path = "C:\\Windows\\Fonts\\arialbd.ttf"
if os.path.exists(arial_path) and os.path.exists(arial_bold_path):
    try:
        pdfmetrics.registerFont(TTFont('Arial', arial_path))
        pdfmetrics.registerFont(TTFont('Arial-Bold', arial_bold_path))
        FONT_NAME = 'Arial'
        FONT_BOLD_NAME = 'Arial-Bold'
    except Exception:
        pass

# Localization
L10N = {
    "ru": {
        "title": "Финансовый отчёт за {month} {year} г.",
        "summary": "Общая сводка",
        "income": "Доходы",
        "expenses": "Расходы",
        "net": "Баланс (Итог)",
        "category": "Категория",
        "amount": "Сумма",
        "date": "Дата",
        "desc": "Описание",
        "total": "Итого",
        "chart_title": "Расходы по категориям",
        "no_data": "Нет данных за указанный период",
        "quote": "Мотивационная цитата дня",
    },
    "uz": {
        "title": "{month} {year} y. uchun moliyaviy hisobot",
        "summary": "Umumiy xulosa",
        "income": "Daromadlar",
        "expenses": "Chiqimlar",
        "net": "Balans (Yakun)",
        "category": "Kategoriya",
        "amount": "Summa",
        "date": "Sana",
        "desc": "Tavsif",
        "total": "Jami",
        "chart_title": "Kategoriyalar bo'yicha chiqimlar",
        "no_data": "Ko'rsatilgan davr uchun ma'lumot yo'q",
        "quote": "Kun motivatsiyasi",
    },
    "en": {
        "title": "Financial Report for {month} {year}",
        "summary": "Summary Table",
        "income": "Income",
        "expenses": "Expenses",
        "net": "Net Balance",
        "category": "Category",
        "amount": "Amount",
        "date": "Date",
        "desc": "Description",
        "total": "Total",
        "chart_title": "Expenses by Category",
        "no_data": "No data for the selected period",
        "quote": "Motivational Quote of the Day",
    }
}

MONTH_NAMES = {
    "ru": ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"],
    "uz": ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
}

def format_amount(amount: float) -> str:
    """Formats 27000.0 into 27.000"""
    return f"{amount:,.0f}".replace(",", ".")

def get_localized_category_name(category_key: str, transaction_type: str, lang: str) -> str:
    group = "income" if transaction_type == "income" else "expenses"
    if category_key in CATEGORIES[group]:
        return CATEGORIES[group][category_key].get(lang, category_key)
    return category_key

def generate_report_data(user_id: int, year: int, month: int, lang: str):
    """
    Retrieves and summarizes transaction data for the report.
    """
    transactions = get_transactions_for_month(user_id, year, month)

    total_income = 0.0
    total_expense = 0.0
    category_summary = {}  # Normalized category -> amount

    for tx in transactions:
        amount = tx["amount"]
        if tx["transaction_type"] == "income":
            total_income += amount
        else:
            total_expense += amount
            cat = tx["category"]
            category_summary[cat] = category_summary.get(cat, 0.0) + amount

    return {
        "transactions": transactions,
        "total_income": total_income,
        "total_expense": total_expense,
        "net_balance": total_income - total_expense,
        "category_summary": category_summary
    }

def generate_chart(category_summary: dict, lang: str, output_path: str) -> bool:
    """
    Generates a matplotlib donut chart of expenses by category with a side legend.
    Returns True if successful, False if no data to display.
    """
    if not category_summary:
        return False

    labels = []
    values = []
    for cat_key, val in category_summary.items():
        localized_name = get_localized_category_name(cat_key, "expense", lang)
        labels.append(localized_name)
        values.append(val)

    fig, ax = plt.subplots(figsize=(7, 4.5))

    colors_list = ['#FF6B6B', '#4D96FF', '#6BCB77', '#FFD93D', '#B180F0', '#FFA45B', '#8E98A5']

    wedges, texts, autotexts = ax.pie(
        values,
        autopct='%1.1f%%',
        pctdistance=0.8,
        startangle=90,
        colors=colors_list[:len(values)],
        wedgeprops=dict(width=0.4, edgecolor='w')
    )

    for at in autotexts:
        at.set_fontsize(9)
        at.set_weight('bold')
        at.set_color('white')

    ax.set_title(L10N[lang]["chart_title"], fontsize=13, pad=15, weight='bold')

    ax.legend(
        wedges,
        labels,
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        frameon=False,
        fontsize=9
    )

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    return True

def generate_report_text_summary(data: dict, month_name: str, year: int, lang: str, quote: str, currency: str, prev_month_data: dict = None) -> str:
    """
    Generates a beautiful formatted text summary for Telegram.
    """
    l10n = L10N[lang]
    curr = get_currency_label(currency, lang)

    title = l10n["title"].format(month=month_name, year=year)

    summary_text = f"📊 *{title}*\n\n"
    summary_text += f"💰 *{l10n['income']}:* `{format_amount(data['total_income'])}` {curr}\n"
    summary_text += f"💸 *{l10n['expenses']}:* `{format_amount(data['total_expense'])}` {curr}\n"

    balance = data['net_balance']
    balance_emoji = "🟢" if balance >= 0 else "🔴"
    summary_text += f"{balance_emoji} *{l10n['net']}:* `{format_amount(balance)}` {curr}\n"

    # Compare with previous month if available
    if prev_month_data:
        summary_text += "\n🔄 *Сравнение с прошлым месяцем:*\n"

        diff_inc = data['total_income'] - prev_month_data['total_income']
        diff_exp = data['total_expense'] - prev_month_data['total_expense']

        inc_sign = "+" if diff_inc >= 0 else ""
        exp_sign = "+" if diff_exp >= 0 else ""

        if lang == "ru":
            summary_text += f"• Доходы: {inc_sign}`{format_amount(diff_inc)}` {curr}\n"
            summary_text += f"• Расходы: {exp_sign}`{format_amount(diff_exp)}` {curr}\n"
        elif lang == "uz":
            summary_text += f"• Daromadlar: {inc_sign}`{format_amount(diff_inc)}` {curr}\n"
            summary_text += f"• Chiqimlar: {exp_sign}`{format_amount(diff_exp)}` {curr}\n"
        else:
            summary_text += f"• Income: {inc_sign}`{format_amount(diff_inc)}` {curr}\n"
            summary_text += f"• Expenses: {exp_sign}`{format_amount(diff_exp)}` {curr}\n"

    # Category breakdown
    if data['category_summary']:
        summary_text += f"\n📂 *{l10n['chart_title']}:*\n"
        for cat_key, amount in sorted(data['category_summary'].items(), key=lambda x: x[1], reverse=True):
            cat_name = get_localized_category_name(cat_key, "expense", lang)
            pct = (amount / data['total_expense']) * 100 if data['total_expense'] > 0 else 0
            summary_text += f"• {cat_name}: `{format_amount(amount)}` {curr} ({pct:.1f}%)\n"

    summary_text += f"\n💡 *{l10n['quote']}:*\n_{quote}_\n"
    return summary_text

def build_pdf_report(user_id: int, year: int, month: int, lang: str, currency: str, output_pdf_path: str, chart_image_path: str = None) -> bool:
    """
    Generates a PDF report using ReportLab.
    """
    l10n = L10N[lang]
    curr = get_currency_label(currency, lang)
    user = get_user(user_id)
    if not user:
        return False

    data = generate_report_data(user_id, year, month, lang)
    month_name = MONTH_NAMES[lang][month - 1]

    doc = SimpleDocTemplate(
        output_pdf_path,
        pagesize=letter,
        rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36
    )

    # Custom styles with Russian font support if registered
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontName=FONT_BOLD_NAME,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#1D267D'),
        spaceAfter=15,
        alignment=1  # Center
    )

    h2_style = ParagraphStyle(
        'SectionH2',
        parent=styles['Heading2'],
        fontName=FONT_BOLD_NAME,
        fontSize=14,
        leading=18,
        textColor=colors.HexColor('#1D267D'),
        spaceBefore=12,
        spaceAfter=6
    )

    body_style = ParagraphStyle(
        'DocBody',
        parent=styles['Normal'],
        fontName=FONT_NAME,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#333333')
    )

    body_bold_style = ParagraphStyle(
        'DocBodyBold',
        parent=body_style,
        fontName=FONT_BOLD_NAME
    )

    quote_style = ParagraphStyle(
        'DocQuote',
        parent=styles['Italic'],
        fontName=FONT_NAME,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#666666'),
        spaceBefore=10,
        spaceAfter=10,
        leftIndent=20,
        rightIndent=20
    )

    elements = []

    # Header Title
    title_text = l10n["title"].format(month=month_name, year=year)
    elements.append(Paragraph(title_text, title_style))
    elements.append(Spacer(1, 10))

    # Summary Table
    elements.append(Paragraph(l10n["summary"], h2_style))

    summary_table_data = [
        [Paragraph(l10n["income"], body_bold_style), f"+{format_amount(data['total_income'])} {curr}"],
        [Paragraph(l10n["expenses"], body_bold_style), f"-{format_amount(data['total_expense'])} {curr}"],
        [Paragraph(l10n["net"], body_bold_style), f"{format_amount(data['net_balance'])} {curr}"]
    ]

    t_summary = Table(summary_table_data, colWidths=[200, 300])
    t_summary.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#F8F9FA')),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.HexColor('#333333')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,0), (-1,-2), 0.5, colors.HexColor('#E9ECEF')),
        ('LINEBELOW', (0,-1), (-1,-1), 1.5, colors.HexColor('#1D267D')),
    ]))
    elements.append(t_summary)
    elements.append(Spacer(1, 15))

    # Chart Image
    if chart_image_path and os.path.exists(chart_image_path):
        elements.append(Image(chart_image_path, width=360, height=240))
        elements.append(Spacer(1, 15))

    # Transaction Details Table
    elements.append(Paragraph(l10n["total"] + f" ({len(data['transactions'])})", h2_style))

    details_table_data = [
        [
            Paragraph(f"<b>{l10n['date']}</b>", body_bold_style),
            Paragraph(f"<b>{l10n['category']}</b>", body_bold_style),
            Paragraph(f"<b>{l10n['amount']}</b>", body_bold_style),
            Paragraph(f"<b>{l10n['desc']}</b>", body_bold_style)
        ]
    ]

    for tx in data["transactions"]:
        dt = datetime.fromisoformat(tx["created_at"]).strftime("%d.%m.%Y %H:%M")

        # Localize category
        cat_localized = get_localized_category_name(tx["category"], tx["transaction_type"], lang)

        # Display amount with sign
        prefix = "+" if tx["transaction_type"] == "income" else "-"
        amt_str = f"{prefix}{format_amount(tx['amount'])}"

        desc = tx["description"] or ""

        details_table_data.append([
            Paragraph(dt, body_style),
            Paragraph(cat_localized, body_style),
            Paragraph(amt_str, body_style),
            Paragraph(desc, body_style)
        ])

    t_details = Table(details_table_data, colWidths=[100, 110, 100, 230])

    # Table styling: alternating row colors
    table_styles = [
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1D267D')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('BOTTOMPADDING', (0,0), (-1,0), 6),
        ('TOPPADDING', (0,0), (-1,0), 6),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#DEE2E6')),
    ]
    # White background for text headers in ReportLab Paragraph
    for col_idx in range(4):
        table_styles.append(('TEXTCOLOR', (col_idx,0), (col_idx,0), colors.white))

    for i in range(1, len(details_table_data)):
        bg_color = colors.HexColor('#FFFFFF') if i % 2 != 0 else colors.HexColor('#F8F9FA')
        table_styles.append(('BACKGROUND', (0, i), (-1, i), bg_color))

        # Color codes: Green for income, Red for expense
        tx_row = data["transactions"][i-1]
        amt_color = colors.HexColor('#2B8A3E') if tx_row["transaction_type"] == "income" else colors.HexColor('#C92A2A')
        table_styles.append(('TEXTCOLOR', (2, i), (2, i), amt_color))

    t_details.setStyle(TableStyle(table_styles))
    elements.append(t_details)
    elements.append(Spacer(1, 20))

    # Quote Section
    quote = generate_motivational_quote(lang)
    elements.append(Paragraph(f"<b>💡 {l10n['quote']}:</b>", body_bold_style))
    elements.append(Paragraph(f"<i>{quote}</i>", quote_style))

    # Build Document
    doc.build(elements)
    return True