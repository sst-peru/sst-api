from django.contrib import admin

from .models import Contractor, ContractorDocument, WorkPermit

admin.site.register(Contractor)
admin.site.register(ContractorDocument)
admin.site.register(WorkPermit)
