# Copyright (c) 2024-2026, Ejaz Tech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from .ict_currency import (
	extract_document_exchange_rate,
	get_intercompany_exchange_rate,
	validate_stock_entry_same_currency,
)
from .ict_pricing import resolve_intercompany_target_item
from .ict_utils import (
	_facade_fn,
	_safe_flt,
	get_currency_precision,
	get_default_cost_center,
	get_intercompany_warehouse,
	get_or_create_intercompany_clearing_account,
	get_or_create_intercompany_warehouse,
)


def create_stock_entry(source_stock_entry, mapping, linked_company, direction, settings=None):
	"""Creates a paired Stock Entry in target company for inter-company stock transfer."""
	se = frappe.new_doc("Stock Entry")

	if direction == "other_to_main":
		se.company = mapping.main_company
		target_warehouse_company = mapping.main_company
		target_warehouse = getattr(linked_company, "main_company_warehouse", None)
	else:
		se.company = linked_company.company
		target_warehouse_company = linked_company.company
		target_warehouse = getattr(linked_company, "other_company_warehouse", None)

	se.stock_entry_type = "Material Receipt"
	se.purpose = "Material Receipt"

	se.posting_date = getattr(source_stock_entry, "posting_date", None) or nowdate()
	se.posting_time = getattr(source_stock_entry, "posting_time", None)
	se.set_posting_time = getattr(source_stock_entry, "set_posting_time", 0)
	se.remarks = getattr(source_stock_entry, "remarks", None) or (
		f"Intercompany Material Receipt from {source_stock_entry.doctype} {source_stock_entry.name} ({source_stock_entry.company})"
	)

	source_company_currency = frappe.db.get_value("Company", source_stock_entry.company, "default_currency")
	target_company_currency = frappe.db.get_value("Company", se.company, "default_currency")
	if source_company_currency and target_company_currency and source_company_currency != target_company_currency:
		validate_stock_entry_same_currency(source_stock_entry.company, se.company)
	fx_rate = 1.0

	get_wh_fn = _facade_fn("get_intercompany_warehouse", get_intercompany_warehouse)
	get_or_create_wh_fn = _facade_fn("get_or_create_intercompany_warehouse", get_or_create_intercompany_warehouse)
	if not target_warehouse:
		target_warehouse = get_wh_fn(target_warehouse_company)
	if not target_warehouse:
		target_warehouse = get_or_create_wh_fn(target_warehouse_company)
	if not target_warehouse:
		target_warehouse = frappe.db.get_value("Warehouse", {"company": target_warehouse_company, "is_group": 0}, "name")

	se.from_warehouse = None
	se.to_warehouse = target_warehouse

	for item in (source_stock_entry.get("items") or []):
		item_code = getattr(item, "item_code", None) or (item.get("item_code") if isinstance(item, dict) else None)
		base_rate = flt(
			getattr(item, "basic_rate", 0)
			or getattr(item, "valuation_rate", 0)
			or getattr(item, "rate", 0)
		)
		if base_rate <= 0 and item_code:
			base_rate = flt(frappe.db.get_value("Item", item_code, "valuation_rate") or 0)

		item_for_mapping = {
			"item_code": item_code,
			"item_name": getattr(item, "item_name", None) or item_code,
			"description": getattr(item, "description", None) or item_code,
			"qty": flt(getattr(item, "qty", 1)),
			"rate": base_rate,
			"uom": getattr(item, "uom", None) or "Nos",
		}
		target_item = resolve_intercompany_target_item(
			item_for_mapping,
			se.company,
			mapping=mapping,
			rate_factor=fx_rate,
			settings=settings,
			source_company=source_stock_entry.company,
			transaction_date=se.posting_date,
		)
		final_rate = flt(target_item["rate"])
		se_row = {
			"item_code": target_item["item_code"],
			"qty": target_item["qty"],
			"uom": target_item["uom"],
			"s_warehouse": None,
			"t_warehouse": target_warehouse,
			"basic_rate": final_rate,
			"basic_amount": flt(final_rate * target_item["qty"]),
			"conversion_factor": target_item["conversion_factor"],
		}
		if final_rate <= 0:
			se_row["allow_zero_valuation_rate"] = 1
		se.append("items", se_row)

	se.intercompany_linked_doc_doctype = source_stock_entry.doctype
	se.intercompany_linked_doc_name = source_stock_entry.name
	se.intercompany_linked_company = source_stock_entry.company
	se.intercompany_target_company = source_stock_entry.company

	se.flags.ignore_permissions = True
	se.flags.ignore_mandatory = True
	se.flags.ict_system_sync = True

	try:
		se.set_missing_values(for_validate=True)
	except Exception:
		pass

	se.from_warehouse = None
	for d in (se.get("items") or []):
		d.s_warehouse = None
		if not d.t_warehouse:
			d.t_warehouse = target_warehouse

	se.docstatus = 0
	return se


def _build_je_row(
	account,
	side,
	target_base_amount,
	target_company_currency,
	fx_hint_map=None,
	tx_date=None,
	party_type=None,
	party=None,
	cost_center=None,
):
	"""Constructs a balanced Journal Entry Account row respecting the target account's account_currency."""
	acc_currency = (
		frappe.db.get_value("Account", account, "account_currency")
		if account and hasattr(frappe, "db") and frappe.db
		else None
	) or target_company_currency

	base_prec = get_currency_precision(target_company_currency)
	acc_prec = get_currency_precision(acc_currency)
	base_amt = _safe_flt(target_base_amount, base_prec)
	raw_fx = 1.0
	if acc_currency and target_company_currency and acc_currency != target_company_currency:
		hint = (fx_hint_map or {}).get((acc_currency, target_company_currency))
		raw_fx = (
			flt(hint)
			if hint
			else flt(get_intercompany_exchange_rate(acc_currency, target_company_currency, tx_date, raise_if_missing=True))
		)
		if raw_fx <= 0:
			frappe.throw(
				_("Currency Exchange rate between <b>{0}</b> and <b>{1}</b> for date <b>{2}</b> is missing.").format(
					acc_currency, target_company_currency, tx_date or nowdate()
				),
				title=_("Exchange Rate Required"),
			)
		amt_in_acc_ccy = _safe_flt(base_amt / raw_fx, acc_prec)
		if amt_in_acc_ccy > 0 and abs(_safe_flt(amt_in_acc_ccy * raw_fx, base_prec) - base_amt) > (10.0 ** (-base_prec - 1)):
			raw_fx = base_amt / amt_in_acc_ccy
	else:
		amt_in_acc_ccy = base_amt

	row_fx = _safe_flt(raw_fx, 9)
	row = {
		"account": account,
		"account_currency": acc_currency,
		"exchange_rate": row_fx,
		"cost_center": cost_center,
		"debit_in_account_currency": amt_in_acc_ccy if side == "debit" else 0,
		"credit_in_account_currency": amt_in_acc_ccy if side == "credit" else 0,
		"debit": base_amt if side == "debit" else 0,
		"credit": base_amt if side == "credit" else 0,
	}
	if party_type and party:
		row["party_type"] = party_type
		row["party"] = party
	return row


def create_journal_entry_from_lcv(source_lcv, mapping, linked_company, direction):
	"""Creates a balanced Intercompany Recharge Journal Entry from a Landed Cost Voucher."""
	je = frappe.new_doc("Journal Entry")

	if direction == "other_to_main":
		je.company = mapping.main_company
		supplier = getattr(linked_company, "main_company_supplier", None)
		clearing_account = getattr(linked_company, "main_company_account", None)
	else:
		je.company = linked_company.company
		supplier = getattr(linked_company, "other_company_supplier", None)
		clearing_account = getattr(linked_company, "other_company_account", None)

	if not clearing_account:
		clear_fn = _facade_fn("get_or_create_intercompany_clearing_account", get_or_create_intercompany_clearing_account)
		clearing_account = clear_fn(je.company, source_lcv.company)

	total_amt = flt(getattr(source_lcv, "total_taxes_and_charges", 0))
	if total_amt <= 0:
		for tax in (source_lcv.get("taxes") or []):
			total_amt += flt(tax.get("base_amount") if isinstance(tax, dict) else getattr(tax, "base_amount", 0)) or flt(
				tax.get("amount") if isinstance(tax, dict) else getattr(tax, "amount", 0)
			)

	if total_amt <= 0:
		frappe.throw(
			_("Landed Cost Voucher {0} has zero total taxes and charges to recharge.").format(source_lcv.name)
		)

	je.posting_date = getattr(source_lcv, "posting_date", None) or nowdate()
	je.voucher_type = "Journal Entry"

	tax_descs = []
	for tax in (source_lcv.get("taxes") or []):
		desc = tax.get("description") if isinstance(tax, dict) else getattr(tax, "description", None)
		if desc:
			tax_descs.append(str(desc))
	tax_summary = f" ({', '.join(tax_descs[:3])})" if tax_descs else ""
	je.user_remark = f"Landed Cost Recharge from {source_lcv.doctype} {source_lcv.name} ({source_lcv.company}){tax_summary}"

	source_ccy = frappe.db.get_value("Company", source_lcv.company, "default_currency")
	target_ccy = frappe.db.get_value("Company", je.company, "default_currency")
	tgt_prec = get_currency_precision(target_ccy)
	fx_rate = get_intercompany_exchange_rate(source_ccy, target_ccy, je.posting_date, raise_if_missing=True)
	if source_ccy and target_ccy and source_ccy != target_ccy:
		je.multi_currency = 1

	converted_amt = _safe_flt(total_amt * flt(fx_rate), tgt_prec)
	if converted_amt <= 0:
		converted_amt = _safe_flt(total_amt, tgt_prec)

	default_cost_center = get_default_cost_center(je.company)

	debit_account = frappe.db.get_value("Company", je.company, "default_expense_account")
	if not debit_account:
		debit_account = (
			frappe.db.get_value(
				"Account",
				{"company": je.company, "root_type": "Expense", "is_group": 0, "account_name": ["like", "%Freight%"]},
				"name",
			)
			or frappe.db.get_value(
				"Account",
				{"company": je.company, "root_type": "Expense", "is_group": 0, "account_name": ["like", "%Landed%"]},
				"name",
			)
			or frappe.db.get_value(
				"Account",
				{"company": je.company, "root_type": "Expense", "is_group": 0},
				"name",
			)
			or clearing_account
		)

	payable_account = frappe.db.get_value("Company", je.company, "default_payable_account")
	debit_row = _build_je_row(
		debit_account,
		"debit",
		converted_amt,
		target_ccy,
		tx_date=je.posting_date,
		cost_center=default_cost_center,
	)
	if supplier and payable_account:
		credit_row = _build_je_row(
			payable_account,
			"credit",
			converted_amt,
			target_ccy,
			tx_date=je.posting_date,
			party_type="Supplier",
			party=supplier,
			cost_center=default_cost_center,
		)
	else:
		credit_row = _build_je_row(
			clearing_account or debit_account,
			"credit",
			converted_amt,
			target_ccy,
			tx_date=je.posting_date,
			cost_center=default_cost_center,
		)

	je.append("accounts", debit_row)
	je.append("accounts", credit_row)

	je.intercompany_linked_doc_doctype = source_lcv.doctype
	je.intercompany_linked_doc_name = source_lcv.name
	je.intercompany_linked_company = source_lcv.company
	je.intercompany_target_company = source_lcv.company

	je.flags.ignore_permissions = True
	je.flags.ignore_mandatory = True
	je.flags.ignore_account_permission = True
	je.flags.ict_system_sync = True
	je.docstatus = 0
	return je


def create_journal_entry(source_je, mapping, linked_company, direction):
	"""Create corresponding Journal Entry with 100% multi-currency ledger parity."""
	if getattr(source_je, "doctype", "") == "Landed Cost Voucher":
		return create_journal_entry_from_lcv(source_je, mapping, linked_company, direction)

	je = frappe.new_doc("Journal Entry")

	if direction == "other_to_main":
		je.company = mapping.main_company
		supplier = linked_company.main_company_supplier
		customer = linked_company.main_company_customer
		tmp_account = getattr(linked_company, "main_company_account", None)
	else:
		je.company = linked_company.company
		supplier = linked_company.other_company_supplier
		customer = linked_company.other_company_customer
		tmp_account = getattr(linked_company, "other_company_account", None)

	if not tmp_account:
		clear_fn = _facade_fn("get_or_create_intercompany_clearing_account", get_or_create_intercompany_clearing_account)
		tmp_account = clear_fn(je.company, source_je.company)

	je.posting_date = getattr(source_je, "posting_date", None) or nowdate()
	je.voucher_type = "Journal Entry"
	je.user_remark = f"Auto-generated from {source_je.doctype} {source_je.name} " + (getattr(source_je, "user_remark", None) or "")

	source_company_currency = (
		frappe.db.get_value("Company", source_je.company, "default_currency")
		if hasattr(frappe, "db") and frappe.db else None
	) or getattr(source_je, "currency", None)
	target_company_currency = (
		frappe.db.get_value("Company", je.company, "default_currency")
		if hasattr(frappe, "db") and frappe.db else None
	) or source_company_currency

	source_party_type = None
	source_is_credit = False
	source_party_row = None
	for acc in (getattr(source_je, "accounts", None) or []):
		if getattr(acc, "party_type", None) and getattr(acc, "party", None):
			source_party_type = acc.party_type
			source_is_credit = flt(getattr(acc, "credit_in_account_currency", 0)) > 0 or flt(getattr(acc, "credit", 0)) > 0
			source_party_row = acc
			break

	src_base_total = flt(getattr(source_je, "total_credit", 0)) or flt(getattr(source_je, "total_debit", 0))
	if src_base_total <= 0:
		src_base_total = sum(
			flt(getattr(r, "credit", 0))
			or (flt(getattr(r, "credit_in_account_currency", 0)) * (flt(getattr(r, "exchange_rate", 1)) or 1.0))
			for r in (getattr(source_je, "accounts", None) or [])
		)

	fx_hint_map = {}
	for acc_row in (getattr(source_je, "accounts", None) or []):
		r_ccy = getattr(acc_row, "account_currency", None)
		r_fx = flt(getattr(acc_row, "exchange_rate", 0))
		if r_ccy and source_company_currency and r_ccy != source_company_currency and r_fx > 0:
			fx_hint_map[(r_ccy, source_company_currency)] = r_fx
			fx_hint_map[(source_company_currency, r_ccy)] = 1.0 / r_fx

	tgt_prec = get_currency_precision(target_company_currency)
	if source_company_currency == target_company_currency:
		target_base_amount = _safe_flt(src_base_total, tgt_prec)
	elif (
		source_party_row
		and getattr(source_party_row, "account_currency", None) == target_company_currency
		and (
			flt(getattr(source_party_row, "credit_in_account_currency", 0)) > 0
			or flt(getattr(source_party_row, "debit_in_account_currency", 0)) > 0
		)
	):
		target_base_amount = _safe_flt(
			flt(getattr(source_party_row, "credit_in_account_currency", 0))
			or flt(getattr(source_party_row, "debit_in_account_currency", 0)),
			tgt_prec,
		)
	else:
		fx_src_to_tgt = (
			fx_hint_map.get((source_company_currency, target_company_currency))
			or extract_document_exchange_rate(source_je, source_company_currency, target_company_currency)
			or get_intercompany_exchange_rate(source_company_currency, target_company_currency, je.posting_date, raise_if_missing=True)
		)
		target_base_amount = _safe_flt(src_base_total * flt(fx_src_to_tgt), tgt_prec)

	if source_company_currency != target_company_currency:
		je.multi_currency = 1
	else:
		je.multi_currency = getattr(source_je, "multi_currency", 0)

	default_cost_center = get_default_cost_center(je.company)

	if source_party_type == "Supplier":
		party_acct = (
			frappe.db.get_value("Party Account", {"parenttype": "Customer", "parent": customer, "company": je.company}, "account")
			if customer else None
		) or frappe.db.get_value("Company", je.company, "default_receivable_account")
		p_side = "debit" if source_is_credit else "credit"
		t_side = "credit" if source_is_credit else "debit"
		r1 = _build_je_row(party_acct, p_side, target_base_amount, target_company_currency, fx_hint_map, je.posting_date, "Customer", customer, default_cost_center)
		r2 = _build_je_row(tmp_account, t_side, target_base_amount, target_company_currency, fx_hint_map, je.posting_date, None, None, default_cost_center)
	else:
		party_acct = (
			frappe.db.get_value("Party Account", {"parenttype": "Supplier", "parent": supplier, "company": je.company}, "account")
			if supplier else None
		) or frappe.db.get_value("Company", je.company, "default_payable_account")
		p_side = "debit" if source_is_credit else "credit"
		t_side = "credit" if source_is_credit else "debit"
		r1 = _build_je_row(party_acct, p_side, target_base_amount, target_company_currency, fx_hint_map, je.posting_date, "Supplier", supplier, default_cost_center)
		r2 = _build_je_row(tmp_account, t_side, target_base_amount, target_company_currency, fx_hint_map, je.posting_date, None, None, default_cost_center)

	if r1.get("account_currency") != target_company_currency or r2.get("account_currency") != target_company_currency:
		je.multi_currency = 1

	je.append("accounts", r1)
	je.append("accounts", r2)

	je.flags.ignore_permissions = True
	je.flags.ignore_mandatory = True
	je.flags.ignore_account_permission = True
	je.flags.ict_system_sync = True

	je.intercompany_linked_doc_doctype = source_je.doctype
	je.intercompany_linked_doc_name = source_je.name
	je.intercompany_linked_company = source_je.company
	je.intercompany_target_company = source_je.company
	je.docstatus = 0
	return je


def _find_counterpart_payment_ref(ref_doctype, ref_name, target_company):
	"""Find submitted counterpart Sales/Purchase Invoice or Journal Entry in target_company for a Payment Entry reference."""
	if not ref_doctype or not ref_name or not target_company or not (hasattr(frappe, "db") and frappe.db):
		return None, None

	if frappe.db.exists("DocType", "Inter Company Document Reference") and frappe.db.table_exists("Inter Company Document Reference"):
		ref = frappe.db.get_value(
			"Inter Company Document Reference",
			{
				"source_doctype": ref_doctype,
				"source_name": ref_name,
				"target_company": target_company,
			},
			["target_doctype", "target_name"],
			as_dict=True,
		)
		if ref and ref.get("target_doctype") and ref.get("target_name"):
			return ref.get("target_doctype"), ref.get("target_name")

		rev = frappe.db.get_value(
			"Inter Company Document Reference",
			{
				"target_doctype": ref_doctype,
				"target_name": ref_name,
				"source_company": target_company,
			},
			["source_doctype", "source_name"],
			as_dict=True,
		)
		if rev and rev.get("source_doctype") and rev.get("source_name"):
			return rev.get("source_doctype"), rev.get("source_name")

	candidate_doctypes = {
		"Sales Invoice": ("Purchase Invoice", "Journal Entry"),
		"Purchase Invoice": ("Sales Invoice", "Journal Entry"),
		"Sales Order": ("Purchase Order",),
		"Purchase Order": ("Sales Order",),
		"Journal Entry": ("Journal Entry",),
	}.get(ref_doctype, ())

	for tgt_dt in candidate_doctypes:
		if frappe.db.exists("DocType", tgt_dt) and frappe.db.has_column(tgt_dt, "intercompany_linked_doc_name"):
			tgt_name = frappe.db.get_value(
				tgt_dt,
				{
					"company": target_company,
					"intercompany_linked_doc_doctype": ref_doctype,
					"intercompany_linked_doc_name": ref_name,
					"docstatus": 1,
				},
				"name",
			)
			if tgt_name:
				return tgt_dt, tgt_name

	return None, None


def _populate_mirrored_payment_references(pe, source_pe, target_company_currency):
	"""Map source_pe.references to matching submitted invoices/vouchers in pe.company so bills get allocated."""
	source_refs = getattr(source_pe, "references", None) or (source_pe.get("references") if isinstance(source_pe, dict) else None) or []
	if not source_refs or not (hasattr(frappe, "db") and frappe.db):
		return

	allowed_by_party_type = {
		"Supplier": {"Purchase Invoice", "Journal Entry", "Purchase Order", "Employee Advance"},
		"Customer": {"Sales Invoice", "Journal Entry", "Sales Order"},
	}.get(pe.party_type, set())

	pe_party_ccy = pe.paid_to_account_currency if pe.payment_type == "Pay" else pe.paid_from_account_currency
	remaining_budget = flt(pe.received_amount if pe.payment_type == "Pay" else pe.paid_amount)

	for src_ref in source_refs:
		src_dt = src_ref.get("reference_doctype") if isinstance(src_ref, dict) else getattr(src_ref, "reference_doctype", None)
		src_name = src_ref.get("reference_name") if isinstance(src_ref, dict) else getattr(src_ref, "reference_name", None)
		src_alloc = flt(src_ref.get("allocated_amount") if isinstance(src_ref, dict) else getattr(src_ref, "allocated_amount", 0))
		if not src_dt or not src_name or src_alloc <= 0:
			continue

		tgt_dt, tgt_name = _find_counterpart_payment_ref(src_dt, src_name, pe.company)
		if not tgt_dt or not tgt_name or (allowed_by_party_type and tgt_dt not in allowed_by_party_type):
			continue
		if not frappe.db.exists(tgt_dt, tgt_name):
			continue

		info = frappe.db.get_value(tgt_dt, tgt_name, ["docstatus", "outstanding_amount", "grand_total", "currency"], as_dict=True) if tgt_dt in ("Sales Invoice", "Purchase Invoice") else frappe.db.get_value(tgt_dt, tgt_name, ["docstatus"], as_dict=True)
		if not info or info.get("docstatus") != 1:
			continue

		src_ref_ccy = None
		if src_dt in ("Sales Invoice", "Purchase Invoice"):
			src_ref_ccy = frappe.db.get_value(src_dt, src_name, "currency")
		src_ref_ccy = src_ref_ccy or getattr(source_pe, "paid_to_account_currency", None) or getattr(source_pe, "paid_from_account_currency", None)
		tgt_ref_ccy = info.get("currency") or pe_party_ccy or target_company_currency

		ref_prec = get_currency_precision(tgt_ref_ccy)
		if src_ref_ccy and tgt_ref_ccy and src_ref_ccy != tgt_ref_ccy:
			fx = (
				extract_document_exchange_rate(source_pe, src_ref_ccy, tgt_ref_ccy)
				or get_intercompany_exchange_rate(src_ref_ccy, tgt_ref_ccy, pe.posting_date, raise_if_missing=True)
			)
			alloc = _safe_flt(src_alloc * flt(fx), ref_prec)
		else:
			alloc = _safe_flt(src_alloc, ref_prec)

		outstanding = flt(info.get("outstanding_amount")) if info.get("outstanding_amount") is not None else alloc
		if tgt_dt in ("Sales Invoice", "Purchase Invoice"):
			if outstanding <= 0:
				continue
			alloc = min(alloc, outstanding)

		if remaining_budget > 0:
			alloc = min(alloc, remaining_budget)
			remaining_budget = _safe_flt(remaining_budget - alloc, ref_prec)

		if alloc <= 0:
			continue

		ref_row = {
			"reference_doctype": tgt_dt,
			"reference_name": tgt_name,
			"allocated_amount": alloc,
		}
		if info.get("grand_total") is not None:
			ref_row["total_amount"] = flt(info.get("grand_total"))
		if info.get("outstanding_amount") is not None:
			ref_row["outstanding_amount"] = outstanding
		pe.append("references", ref_row)


def create_payment_entry(source_pe, mapping, linked_company, direction):
	"""Create corresponding Payment Entry using Bank/Cash TMP clearing accounts and exact FX rates."""
	pe = frappe.new_doc("Payment Entry")

	if direction == "other_to_main":
		pe.company = mapping.main_company
		tmp_account = getattr(linked_company, "main_company_account", None)
		customer = linked_company.main_company_customer
		supplier = linked_company.main_company_supplier
	else:
		pe.company = linked_company.company
		tmp_account = getattr(linked_company, "other_company_account", None)
		customer = linked_company.other_company_customer
		supplier = linked_company.other_company_supplier

	tmp_type = (
		frappe.db.get_value("Account", tmp_account, "account_type")
		if tmp_account and hasattr(frappe, "db") and frappe.db
		else None
	)
	if not tmp_account or tmp_type not in ("Bank", "Cash"):
		clear_fn = _facade_fn("get_or_create_intercompany_clearing_account", get_or_create_intercompany_clearing_account)
		tmp_account = clear_fn(pe.company, source_pe.company)

	pe.posting_date = getattr(source_pe, "posting_date", None) or nowdate()
	pe.payment_type = "Pay" if source_pe.payment_type == "Receive" else "Receive"
	pe.mode_of_payment = getattr(source_pe, "mode_of_payment", None)

	if pe.payment_type == "Pay":
		pe.paid_from = tmp_account
		pe.paid_to = (
			(frappe.db.get_value("Party Account", {"parenttype": "Supplier", "parent": supplier, "company": pe.company}, "account") if supplier else None)
			or frappe.db.get_value("Company", pe.company, "default_payable_account")
		)
		pe.party_type = "Supplier"
		pe.party = supplier
		pe.party_name = frappe.db.get_value("Supplier", supplier, "supplier_name") if supplier else ""
	else:
		pe.paid_from = (
			(frappe.db.get_value("Party Account", {"parenttype": "Customer", "parent": customer, "company": pe.company}, "account") if customer else None)
			or frappe.db.get_value("Company", pe.company, "default_receivable_account")
		)
		pe.paid_to = tmp_account
		pe.party_type = "Customer"
		pe.party = customer
		pe.party_name = frappe.db.get_value("Customer", customer, "customer_name") if customer else ""

	source_company_currency = frappe.db.get_value("Company", source_pe.company, "default_currency")
	target_company_currency = frappe.db.get_value("Company", pe.company, "default_currency")

	pe.paid_from_account_currency = (
		frappe.db.get_value("Account", pe.paid_from, "account_currency") if pe.paid_from else None
	) or target_company_currency
	pe.paid_to_account_currency = (
		frappe.db.get_value("Account", pe.paid_to, "account_currency") if pe.paid_to else None
	) or target_company_currency

	if source_pe.payment_type == "Pay":
		ref_amt = flt(getattr(source_pe, "received_amount", 0)) or flt(getattr(source_pe, "paid_amount", 0))
		ref_ccy = getattr(source_pe, "paid_to_account_currency", None) or source_company_currency
	else:
		ref_amt = flt(getattr(source_pe, "paid_amount", 0)) or flt(getattr(source_pe, "received_amount", 0))
		ref_ccy = getattr(source_pe, "paid_from_account_currency", None) or source_company_currency

	def _pe_rate(c_from, c_to):
		if not c_from or not c_to or c_from == c_to:
			return 1.0
		r = extract_document_exchange_rate(source_pe, c_from, c_to)
		if not r:
			r = get_intercompany_exchange_rate(c_from, c_to, pe.posting_date, raise_if_missing=True)
		if not r or flt(r) <= 0:
			frappe.throw(
				_("Currency Exchange rate between <b>{0}</b> and <b>{1}</b> for date <b>{2}</b> is missing.").format(
					c_from, c_to, pe.posting_date or nowdate()
				),
				title=_("Exchange Rate Required"),
			)
		return _safe_flt(r, 9)

	pe_from_prec = get_currency_precision(pe.paid_from_account_currency)
	pe_to_prec = get_currency_precision(pe.paid_to_account_currency)
	pe_base_prec = get_currency_precision(target_company_currency)

	pe.source_exchange_rate = _pe_rate(pe.paid_from_account_currency, target_company_currency)
	pe.target_exchange_rate = _pe_rate(pe.paid_to_account_currency, target_company_currency)

	fx_ref_to_paid_from = _pe_rate(ref_ccy, pe.paid_from_account_currency)
	pe.paid_amount = _safe_flt(ref_amt * fx_ref_to_paid_from, pe_from_prec)

	base_paid_amt = _safe_flt(pe.paid_amount * flt(pe.source_exchange_rate), pe_base_prec)
	if pe.paid_to_account_currency == pe.paid_from_account_currency:
		pe.received_amount = pe.paid_amount
	elif pe.paid_to_account_currency == ref_ccy:
		pe.received_amount = _safe_flt(ref_amt, pe_to_prec)
	else:
		pe.received_amount = _safe_flt(base_paid_amt / flt(pe.target_exchange_rate), pe_to_prec)

	pe.base_paid_amount = base_paid_amt
	pe.base_received_amount = _safe_flt(pe.received_amount * flt(pe.target_exchange_rate), pe_base_prec)

	pe.reference_no = getattr(source_pe, "reference_no", None) or source_pe.name
	pe.reference_date = getattr(source_pe, "reference_date", None) or pe.posting_date

	pe.intercompany_linked_doc_doctype = source_pe.doctype
	pe.intercompany_linked_doc_name = source_pe.name
	pe.intercompany_linked_company = source_pe.company
	pe.intercompany_target_company = source_pe.company

	_populate_mirrored_payment_references(pe, source_pe, target_company_currency)

	pe.flags.ignore_permissions = True
	pe.flags.ignore_mandatory = True
	pe.flags.ignore_account_permission = True
	pe.flags.ict_system_sync = True
	pe.flags.ignore_party_validation = True
	pe.flags.ignore_exchange_rate = True
	pe.flags.ignore_pricing_rule = True

	pe.docstatus = 0
	return pe


def _set_row_value(row, key, value):
	if isinstance(row, dict):
		row[key] = value
	else:
		setattr(row, key, value)


def _has_row_field(row, key):
	return (isinstance(row, dict) and key in row) or hasattr(row, key)


def _precalculate_mirrored_doc_totals(doc):
	"""Pre-calculates ERPNext derived line amounts and document totals on mirrored drafts before DB insert."""
	if not doc:
		return

	dt = getattr(doc, "doctype", None)
	doc_ccy = getattr(doc, "currency", None)
	company_ccy = None
	if getattr(doc, "company", None) and hasattr(frappe, "db") and frappe.db:
		try:
			company_ccy = frappe.db.get_value("Company", doc.company, "default_currency")
		except Exception:
			company_ccy = None
	base_prec = get_currency_precision(company_ccy)
	tx_prec = get_currency_precision(doc_ccy or company_ccy)

	if dt == "Journal Entry":
		for row in (doc.get("accounts") or []):
			acct = row.get("account")
			if not row.get("account_currency"):
				acc_ccy = None
				if acct and hasattr(frappe, "db") and frappe.db:
					try:
						acc_ccy = frappe.db.get_value("Account", acct, "account_currency")
					except Exception:
						acc_ccy = None
				if acc_ccy or company_ccy:
					_set_row_value(row, "account_currency", acc_ccy or company_ccy)
			if abs(flt(row.get("exchange_rate"))) <= 0.0001:
				_set_row_value(row, "exchange_rate", 1.0)
			fx = flt(row.get("exchange_rate") or 1.0)
			if abs(flt(row.get("debit"))) <= 0.0001 and abs(flt(row.get("debit_in_account_currency"))) > 0.0001:
				_set_row_value(row, "debit", _safe_flt(flt(row.get("debit_in_account_currency")) * fx, base_prec))
			if abs(flt(row.get("credit"))) <= 0.0001 and abs(flt(row.get("credit_in_account_currency"))) > 0.0001:
				_set_row_value(row, "credit", _safe_flt(flt(row.get("credit_in_account_currency")) * fx, base_prec))

		try:
			if hasattr(doc, "set_amounts_in_company_currency"):
				doc.set_amounts_in_company_currency()
		except Exception:
			pass
		try:
			if hasattr(doc, "set_total_debit_credit"):
				doc.set_total_debit_credit()
		except Exception:
			pass
		for fn_name in ("set_against_account", "set_print_format_fields", "set_title"):
			try:
				if hasattr(doc, fn_name):
					getattr(doc, fn_name)()
			except Exception:
				pass

		accounts = doc.get("accounts") or []
		if accounts and abs(flt(doc.get("total_debit"))) <= 0.0001 and abs(flt(doc.get("total_credit"))) <= 0.0001:
			doc.total_debit = _safe_flt(sum(flt(r.get("debit") or r.get("debit_in_account_currency")) for r in accounts), base_prec)
			doc.total_credit = _safe_flt(sum(flt(r.get("credit") or r.get("credit_in_account_currency")) for r in accounts), base_prec)
		if _has_row_field(doc, "difference") and doc.get("difference") is None:
			_set_row_value(doc, "difference", _safe_flt(flt(doc.get("total_debit")) - flt(doc.get("total_credit")), base_prec))
		return

	if dt == "Stock Entry":
		try:
			if hasattr(doc, "calculate_rate_and_amount"):
				doc.calculate_rate_and_amount()
		except Exception:
			pass
		items = doc.get("items") or []
		for row in items:
			qty = flt(row.get("qty"))
			brate = flt(row.get("basic_rate"))
			if abs(flt(row.get("basic_amount"))) <= 0.0001 and qty and brate:
				_set_row_value(row, "basic_amount", _safe_flt(qty * brate, base_prec))
			if abs(flt(row.get("amount"))) <= 0.0001 and (flt(row.get("basic_amount")) or flt(row.get("additional_cost"))):
				_set_row_value(row, "amount", _safe_flt(flt(row.get("basic_amount")) + flt(row.get("additional_cost")), base_prec))
		if items and abs(flt(doc.get("total_amount"))) <= 0.0001:
			total_val = _safe_flt(sum(flt(r.get("amount") or r.get("basic_amount")) for r in items), base_prec)
			if _has_row_field(doc, "total_amount"):
				_set_row_value(doc, "total_amount", total_val)
			if doc.get("purpose") == "Material Receipt" and _has_row_field(doc, "total_incoming_value"):
				_set_row_value(doc, "total_incoming_value", total_val)
		return

	if dt == "Payment Entry":
		try:
			if hasattr(doc, "set_amounts"):
				doc.set_amounts()
		except Exception:
			pass
		return

	try:
		if hasattr(doc, "calculate_taxes_and_totals"):
			doc.calculate_taxes_and_totals()
	except Exception:
		pass
	items = doc.get("items") or []
	conv_rate = flt(doc.get("conversion_rate") or 1.0)
	for row in items:
		qty = flt(row.get("qty"))
		rate = flt(row.get("rate"))
		if abs(flt(row.get("amount"))) <= 0.0001 and qty and rate:
			amt = _safe_flt(qty * rate, tx_prec)
			_set_row_value(row, "amount", amt)
			if _has_row_field(row, "base_rate"):
				_set_row_value(row, "base_rate", _safe_flt(rate * conv_rate, base_prec))
			if _has_row_field(row, "base_amount"):
				_set_row_value(row, "base_amount", _safe_flt(amt * conv_rate, base_prec))
	if items and abs(flt(doc.get("total"))) <= 0.0001:
		total_amt = _safe_flt(sum(flt(r.get("amount")) for r in items), tx_prec)
		if _has_row_field(doc, "total"):
			_set_row_value(doc, "total", total_amt)
		if _has_row_field(doc, "net_total"):
			_set_row_value(doc, "net_total", total_amt)
		if _has_row_field(doc, "grand_total"):
			_set_row_value(doc, "grand_total", total_amt)
