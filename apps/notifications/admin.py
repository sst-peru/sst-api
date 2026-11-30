from django.contrib import admin

from .models import EmailLog, Notification, PushLog, TaskRun


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "to", "subject", "status")
    list_filter = ("kind", "status")
    search_fields = ("to", "subject")
    readonly_fields = [f.name for f in EmailLog._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "user", "title", "read_at", "sent_email", "sent_push")
    list_filter = ("kind",)
    search_fields = ("title", "user__username")


@admin.register(PushLog)
class PushLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "device", "title", "status")
    list_filter = ("status",)


@admin.register(TaskRun)
class TaskRunAdmin(admin.ModelAdmin):
    list_display = ("started_at", "name", "status", "attempts", "detail")
    list_filter = ("name", "status")
