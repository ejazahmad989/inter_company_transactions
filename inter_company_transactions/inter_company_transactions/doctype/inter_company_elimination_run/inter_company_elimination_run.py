# Copyright (c) 2024-2026, Inter Company Transactions and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

from inter_company_transactions.inter_company_transactions.doctype.intercompany_transaction_link.ict_utils import (
	get_currency_precision,
)


def _get_intercompany_invoice_names():
	"""Return sets of intercompany Sales Invoice and Purchase Invoice names from document references."""
	si_names = set()
	pi_names = set()
	if not (hasattr(frappe, "db") and frappe.db and frappe.db.table_exists("Inter Company Document Reference")):
		return si_names, pi_names

	refs = frappe.get_all(
		"Inter Company Document Reference",
		filters={
			"source_doctype": ["in", ["Sales Invoice", "Purchase Invoice"]],
		},
		fields=["source_doctype", "source_name", "target_doctype", "target_name"],
	)
	for ref in refs:
		if ref.source_doctype == "Sales Invoice" and ref.source_name:
			si_names.add(ref.source_name)
		elif ref.source_doctype == "Purchase Invoice" and ref.source_name:
			pi_names.add(ref.source_name)
		if ref.target_doctype == "Sales Invoice" and ref.target_name:
			si_names.add(ref.target_name)
		elif ref.target_doctype == "Purchase Invoice" and ref.target_name:
			pi_names.add(ref.target_name)
	return si_names, pi_names


def _convert_to_consolidation_currency(amount, from_currency, target_currency, tx_date):
	amt = flt(amount)
	if not amt or not from_currency or not target_currency or from_currency == target_currency:
		return amt

	from inter_company_transactions.inter_company_transactions.doctype.intercompany_transaction_link.ict_currency import (
		get_intercompany_exchange_rate,
	)

	rate = get_intercompany_exchange_rate(from_currency, target_currency, tx_date, raise_if_missing=True)
	return flt(amt) * flt(rate)


def _compute_eliminations(doc):
	"""Compute consolidation elimination totals on an InterCompanyEliminationRun document using posting_date."""
	consol_ccy = (
		frappe.get_cached_value("Company", doc.consolidation_company, "default_currency")
		if doc.consolidation_company and hasattr(frappe, "db") and frappe.db
		else None
	)
	fx_date = doc.posting_date or doc.to_date or nowdate()

	ref_si_names, ref_pi_names = _get_intercompany_invoice_names()

	si_filters = {
		"posting_date": ["between", [doc.from_date, doc.to_date]],
		"docstatus": 1,
	}
	si_or_filters = []
	if ref_si_names:
		si_or_filters.append(["name", "in", list(ref_si_names)])
	if frappe.db.has_column("Sales Invoice", "intercompany_linked_company"):
		si_or_filters.append(["intercompany_linked_company", "is", "set"])
	if frappe.db.has_column("Sales Invoice", "is_intercompany"):
		si_or_filters.append(["is_intercompany", "=", 1])

	sales_invoices = (
		frappe.get_all(
			"Sales Invoice",
			filters=si_filters,
			or_filters=si_or_filters if si_or_filters else None,
			fields=["name", "company", "currency", "grand_total", "outstanding_amount"],
		)
		if si_or_filters
		else []
	)

	total_sales = 0.0
	total_ar = 0.0
	seen_si = set()
	for inv in sales_invoices:
		if inv.name in seen_si:
			continue
		seen_si.add(inv.name)
		inv_ccy = inv.currency or (
			frappe.get_cached_value("Company", inv.company, "default_currency") if inv.company else consol_ccy
		)
		total_sales += _convert_to_consolidation_currency(inv.grand_total, inv_ccy, consol_ccy, fx_date)
		total_ar += _convert_to_consolidation_currency(inv.outstanding_amount, inv_ccy, consol_ccy, fx_date)

	pi_filters = {
		"posting_date": ["between", [doc.from_date, doc.to_date]],
		"docstatus": 1,
	}
	pi_or_filters = []
	if ref_pi_names:
		pi_or_filters.append(["name", "in", list(ref_pi_names)])
	if frappe.db.has_column("Purchase Invoice", "intercompany_linked_company"):
		pi_or_filters.append(["intercompany_linked_company", "is", "set"])
	if frappe.db.has_column("Purchase Invoice", "is_intercompany"):
		pi_or_filters.append(["is_intercompany", "=", 1])

	purchase_invoices = (
		frappe.get_all(
			"Purchase Invoice",
			filters=pi_filters,
			or_filters=pi_or_filters if pi_or_filters else None,
			fields=["name", "company", "currency", "outstanding_amount"],
		)
		if pi_or_filters
		else []
	)

	total_ap = 0.0
	seen_pi = set()
	for pinv in purchase_invoices:
		if pinv.name in seen_pi:
			continue
		seen_pi.add(pinv.name)
		pinv_ccy = pinv.currency or (
			frappe.get_cached_value("Company", pinv.company, "default_currency") if pinv.company else consol_ccy
		)
		total_ap += _convert_to_consolidation_currency(pinv.outstanding_amount, pinv_ccy, consol_ccy, fx_date)

	consol_prec = get_currency_precision(consol_ccy)
	matched_ar_ap = round(min(total_ar, total_ap) if (total_ar > 0 and total_ap > 0) else 0.0, consol_prec)

	scope = (doc.elimination_type or "All (Full Consolidation)").strip()
	if scope == "Intercompany AR / AP Elimination":
		doc.total_revenue_eliminated = 0.0
		doc.total_cogs_eliminated = 0.0
		doc.total_receivables_eliminated = matched_ar_ap
		doc.total_payables_eliminated = matched_ar_ap
		doc.unrealized_inventory_profit = 0.0
	elif scope == "Intercompany Revenue / COGS Elimination":
		doc.total_revenue_eliminated = round(total_sales, consol_prec)
		doc.total_cogs_eliminated = round(total_sales, consol_prec)
		doc.total_receivables_eliminated = 0.0
		doc.total_payables_eliminated = 0.0
		doc.unrealized_inventory_profit = 0.0
	elif scope == "Unrealized Inventory Profit Elimination":
		doc.total_revenue_eliminated = 0.0
		doc.total_cogs_eliminated = 0.0
		doc.total_receivables_eliminated = 0.0
		doc.total_payables_eliminated = 0.0
		# Preserve any user-calculated or zero unrealized profit instead of fabricating a percentage
		doc.unrealized_inventory_profit = round(flt(getattr(doc, "unrealized_inventory_profit", 0.0)), consol_prec)
	else:
		doc.total_revenue_eliminated = round(total_sales, consol_prec)
		doc.total_cogs_eliminated = round(total_sales, consol_prec)
		doc.total_receivables_eliminated = matched_ar_ap
		doc.total_payables_eliminated = matched_ar_ap
		doc.unrealized_inventory_profit = round(flt(getattr(doc, "unrealized_inventory_profit", 0.0)), consol_prec)

	doc.status = "Calculated"


def _resolve_non_cash_elimination_accounts(company):
	"""
	Resolve dedicated non-party, non-Bank/non-Cash Asset and Liability Elimination accounts for AR/AP consolidation elimination.
	Never falls back to arbitrary balance-sheet, Fixed Asset, Bank, or Cash accounts.
	"""
	asset_acct = frappe.db.get_value(
		"Account",
		{
			"company": company,
			"root_type": "Asset",
			"is_group": 0,
			"account_type": ["not in", ["Bank", "Cash", "Receivable", "Payable"]],
			"account_name": ["like", "%Elimination%"],
		},
		"name",
	)

	liability_acct = frappe.db.get_value(
		"Account",
		{
			"company": company,
			"root_type": "Liability",
			"is_group": 0,
			"account_type": ["not in", ["Bank", "Cash", "Receivable", "Payable"]],
			"account_name": ["like", "%Elimination%"],
		},
		"name",
	)

	return asset_acct, liability_acct


def _validate_no_duplicate_elimination_run(doc):
	"""Block submitting/saving duplicate or overlapping elimination runs for the same company and period."""
	if not (doc.consolidation_company and doc.from_date and doc.to_date):
		return
	if not (hasattr(frappe, "db") and frappe.db and frappe.db.table_exists("Inter Company Elimination Run")):
		return

	scope = (doc.elimination_type or "All (Full Consolidation)").strip()
	filters = {
		"consolidation_company": doc.consolidation_company,
		"docstatus": 1,
		"from_date": ["<=", doc.to_date],
		"to_date": [">=", doc.from_date],
	}
	if getattr(doc, "name", None):
		filters["name"] = ["!=", doc.name]

	existing_runs = frappe.get_all(
		"Inter Company Elimination Run",
		filters=filters,
		fields=["name", "from_date", "to_date", "elimination_type"],
	)
	for run in (existing_runs or []):
		other_scope = (run.get("elimination_type") or "All (Full Consolidation)").strip()
		if (
			scope == "All (Full Consolidation)"
			or other_scope == "All (Full Consolidation)"
			or other_scope == scope
		):
			frappe.throw(
				_(
					"Duplicate or overlapping Elimination Run detected: <b>{0}</b> ({1} to {2}, {3}) already covers this period for company <b>{4}</b>. "
					"Cancel the existing run first or choose a non-overlapping date range."
				).format(run.get("name"), run.get("from_date"), run.get("to_date"), other_scope, doc.consolidation_company),
				title=_("Duplicate Elimination Run"),
			)


class InterCompanyEliminationRun(Document):
	def before_insert(self):
		from inter_company_transactions.plan import require_feature

		require_feature("elimination", _("Consolidation Elimination Runs"))

	def validate(self):
		from inter_company_transactions.plan import require_feature

		require_feature("elimination", _("Consolidation Elimination Runs"))
		if self.from_date and self.to_date and self.from_date > self.to_date:
			frappe.throw(_("From Date cannot be later than To Date."))
		_validate_no_duplicate_elimination_run(self)

	@frappe.whitelist()
	def calculate_eliminations(self):
		"""
		Calculates Intercompany Eliminations for consolidation:
		1. Eliminates mutual intercompany sales revenue & purchases/COGS.
		2. Eliminates mutual intercompany AR & AP.
		3. Leaves unrealized inventory margin at 0.0 unless explicitly quantified.
		"""
		self.check_permission("write")
		from inter_company_transactions.plan import require_feature

		require_feature("elimination", _("Consolidation Elimination Runs"))
		_compute_eliminations(self)
		frappe.msgprint(_("Calculated elimination entries for consolidation period."), indicator="green")

	def on_submit(self):
		"""
		Generates the consolidation Elimination Journal Entry in the parent consolidation company
		using explicit company defaults and dedicated non-Bank/non-Cash elimination accounts,
		attaching cost_center on P&L rows and rolling back atomically on failure.
		"""
		from inter_company_transactions.plan import require_feature

		require_feature("elimination", _("Consolidation Elimination Runs"))
		_validate_no_duplicate_elimination_run(self)
		_compute_eliminations(self)
		company = self.consolidation_company
		date = self.posting_date or nowdate()

		self.db_set({
			"total_revenue_eliminated": flt(self.total_revenue_eliminated),
			"total_cogs_eliminated": flt(self.total_cogs_eliminated),
			"total_receivables_eliminated": flt(self.total_receivables_eliminated),
			"total_payables_eliminated": flt(self.total_payables_eliminated),
			"unrealized_inventory_profit": flt(self.unrealized_inventory_profit),
		}, update_modified=False)

		if not self.total_revenue_eliminated and not self.total_receivables_eliminated and not self.unrealized_inventory_profit:
			self.status = "Submitted"
			self.db_set("status", "Submitted", update_modified=False)
			return

		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = company
		je.posting_date = date
		je.user_remark = f"Consolidation Elimination Entry for {self.title} ({self.from_date} to {self.to_date})"

		rev_acct = frappe.db.get_value("Company", company, "default_income_account")
		cogs_acct = frappe.db.get_value("Company", company, "default_expense_account")
		inv_acct = frappe.db.get_value("Company", company, "default_inventory_account")
		cost_center = frappe.db.get_value("Company", company, "cost_center")

		elim_asset_acct, elim_liability_acct = _resolve_non_cash_elimination_accounts(company)

		# 1. Eliminate Revenue vs COGS
		if flt(self.total_revenue_eliminated) > 0:
			if not (rev_acct and cogs_acct):
				frappe.throw(
					_("Default Income and Expense/COGS accounts are required on company {0} to eliminate Revenue/COGS.").format(company)
				)
			rev_row = {
				"account": rev_acct,
				"debit_in_account_currency": flt(self.total_revenue_eliminated),
				"credit_in_account_currency": 0,
			}
			cogs_row = {
				"account": cogs_acct,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": flt(self.total_revenue_eliminated),
			}
			if cost_center:
				rev_row["cost_center"] = cost_center
				cogs_row["cost_center"] = cost_center
			je.append("accounts", rev_row)
			je.append("accounts", cogs_row)

		# 2. Eliminate AR vs AP (via dedicated non-Bank/non-Cash Asset and Liability Elimination accounts)
		if flt(self.total_receivables_eliminated) > 0:
			if not (elim_liability_acct and elim_asset_acct):
				frappe.throw(
					_(
						"Dedicated Asset and Liability Elimination accounts (named with 'Elimination') "
						"are required on company {0} to eliminate AR/AP balances."
					).format(company)
				)
			je.append("accounts", {
				"account": elim_liability_acct,
				"debit_in_account_currency": flt(self.total_receivables_eliminated),
				"credit_in_account_currency": 0,
			})
			je.append("accounts", {
				"account": elim_asset_acct,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": flt(self.total_receivables_eliminated),
			})

		# 3. Eliminate Unrealized Margin in Ending Inventory (only when explicitly quantified)
		if flt(self.unrealized_inventory_profit) > 0:
			if not (cogs_acct and inv_acct):
				frappe.throw(
					_("Default COGS/Expense and Stock Inventory accounts are required on company {0} to eliminate unrealized inventory margin.").format(company)
				)
			margin_cogs_row = {
				"account": cogs_acct,
				"debit_in_account_currency": flt(self.unrealized_inventory_profit),
				"credit_in_account_currency": 0,
			}
			if cost_center:
				margin_cogs_row["cost_center"] = cost_center
			je.append("accounts", margin_cogs_row)
			je.append("accounts", {
				"account": inv_acct,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": flt(self.unrealized_inventory_profit),
			})

		if je.get("accounts"):
			je.flags.ignore_permissions = True
			je.flags.ignore_mandatory = True
			je.insert(ignore_permissions=True)
			je.submit()
			self.elimination_journal_entry = je.name
			self.db_set("elimination_journal_entry", je.name, update_modified=False)

		self.status = "Submitted"
		self.db_set("status", "Submitted", update_modified=False)
		frappe.msgprint(_("Consolidation Elimination Run {0} submitted. Journal Entry {1} generated.").format(self.name, self.elimination_journal_entry or ""), indicator="green")

	def on_cancel(self):
		if self.elimination_journal_entry and frappe.db.exists("Journal Entry", self.elimination_journal_entry):
			je = frappe.get_doc("Journal Entry", self.elimination_journal_entry)
			if je.docstatus == 1:
				je.cancel()
		self.status = "Cancelled"
		self.db_set("status", "Cancelled", update_modified=False)
