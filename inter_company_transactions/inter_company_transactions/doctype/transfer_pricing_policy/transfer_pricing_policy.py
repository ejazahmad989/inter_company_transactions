# Copyright (c) 2024-2026, Inter Company Transactions and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class TransferPricingPolicy(Document):
	def before_insert(self):
		from inter_company_transactions.plan import require_feature

		require_feature("transfer_pricing", _("Transfer Pricing Policies"))

	def validate(self):
		from inter_company_transactions.plan import require_feature

		require_feature("transfer_pricing", _("Transfer Pricing Policies"))
		if self.from_company == self.to_company:
			frappe.throw(_("Originating Company and Receiving Company cannot be identical."))

		if self.effective_to and self.effective_from and getdate(self.effective_to) < getdate(self.effective_from):
			frappe.throw(_("Effective To date cannot be earlier than Effective From date."))
