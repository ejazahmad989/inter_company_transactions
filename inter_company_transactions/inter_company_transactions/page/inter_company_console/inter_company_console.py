# Copyright (c) 2024-2026, Inter Company Transactions and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def get_context(context):
	from inter_company_transactions.plan import require_feature

	require_feature("console", _("Inter-Company Console"))
	context.no_cache = 1
