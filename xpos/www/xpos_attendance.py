# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The attendance phone: staff clock in and out with their PIN and a photo."""

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.no_breadcrumbs = True
	return context
