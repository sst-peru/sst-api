from django.contrib import admin

from .models import Measurement, MonitoringProgram

admin.site.register(MonitoringProgram)
admin.site.register(Measurement)
