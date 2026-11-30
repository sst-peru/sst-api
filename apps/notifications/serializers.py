from rest_framework import serializers

from .models import DeviceToken, Notification, NotificationKind, TaskRun


class NotificationSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id", "kind", "kind_display", "title", "body", "link", "created_at", "read_at",
            "is_read", "sent_email", "sent_push",
        )
        read_only_fields = fields

    def get_is_read(self, obj) -> bool:
        return obj.read_at is not None


class PreferenceSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=NotificationKind.choices)
    label = serializers.CharField(read_only=True)
    in_app = serializers.BooleanField()
    email = serializers.BooleanField()
    push = serializers.BooleanField()


class DeviceTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceToken
        fields = ("token", "platform", "created_at")
        read_only_fields = ("created_at",)
        # El token es único: si el celular cambia de usuario, el registro se reasigna en la vista.
        extra_kwargs = {"token": {"validators": []}}


class TaskRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskRun
        fields = ("id", "name", "started_at", "finished_at", "status", "attempts", "detail")
