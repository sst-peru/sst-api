from rest_framework import serializers

from .models import (
    Agreement,
    Committee,
    CommitteeElection,
    CommitteeMember,
    ElectionCandidate,
    Meeting,
)


class CommitteeMemberSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)

    class Meta:
        model = CommitteeMember
        fields = ("id", "committee", "user", "user_name", "role", "represents", "is_active")


class AgreementSerializer(serializers.ModelSerializer):
    responsible_name = serializers.CharField(
        source="responsible.get_full_name", read_only=True, default=None
    )

    class Meta:
        model = Agreement
        fields = (
            "id", "meeting", "description", "responsible", "responsible_name",
            "due_date", "status", "related_report", "related_iperc_entry",
        )


class MeetingSerializer(serializers.ModelSerializer):
    agreements = AgreementSerializer(many=True, read_only=True)
    attendee_count = serializers.IntegerField(read_only=True)
    quorum_reached = serializers.BooleanField(read_only=True)

    class Meta:
        model = Meeting
        fields = (
            "id", "committee", "number", "date", "place", "is_extraordinary",
            "agenda", "minutes", "attendees", "attendee_count", "quorum_reached",
            "agreements", "created_at",
        )
        # number y committee los pone el servidor: el consecutivo del acta no se negocia
        # con el cliente, y el comité sale de la empresa del usuario autenticado.
        read_only_fields = ("created_at", "number", "committee")


class CommitteeSerializer(serializers.ModelSerializer):
    members = CommitteeMemberSerializer(many=True, read_only=True)
    member_count = serializers.IntegerField(read_only=True)
    quorum_required = serializers.IntegerField(read_only=True)
    is_paritario = serializers.BooleanField(read_only=True)

    class Meta:
        model = Committee
        fields = (
            "id", "period_start", "period_end", "is_supervisor_mode",
            "members", "member_count", "quorum_required", "is_paritario",
        )


class ElectionCandidateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ElectionCandidate
        fields = ("id", "election", "user", "full_name", "votes", "is_elected", "is_alternate")

    def validate(self, attrs):
        eleccion = attrs.get("election") or getattr(self.instance, "election", None)
        empresa = self.context["request"].user.company_id
        if eleccion and eleccion.committee.company_id != empresa:
            raise serializers.ValidationError({"election": "La elección no es de tu empresa."})
        usuario = attrs.get("user")
        if usuario and usuario.company_id != empresa:
            raise serializers.ValidationError({"user": "El candidato no pertenece a tu empresa."})
        return attrs


class CommitteeElectionSerializer(serializers.ModelSerializer):
    candidates = ElectionCandidateSerializer(many=True, read_only=True)
    elected = serializers.SerializerMethodField()
    total_votes = serializers.SerializerMethodField()

    class Meta:
        model = CommitteeElection
        fields = (
            "id", "convened_on", "held_on", "period_start", "period_end", "minutes",
            "minutes_file", "candidates", "elected", "total_votes",
        )

    def get_elected(self, obj) -> list[str]:
        return [c.full_name for c in obj.candidates.all() if c.is_elected and not c.is_alternate]

    def get_total_votes(self, obj) -> int:
        return sum(c.votes for c in obj.candidates.all())

    def validate(self, attrs):
        convocatoria = attrs.get("convened_on") or getattr(self.instance, "convened_on", None)
        eleccion = attrs.get("held_on") or getattr(self.instance, "held_on", None)
        inicio = attrs.get("period_start") or getattr(self.instance, "period_start", None)
        fin = attrs.get("period_end") or getattr(self.instance, "period_end", None)
        if convocatoria and eleccion and eleccion < convocatoria:
            raise serializers.ValidationError(
                {"held_on": "La elección no puede ser anterior a la convocatoria."}
            )
        if inicio and fin and fin <= inicio:
            raise serializers.ValidationError(
                {"period_end": "El mandato debe terminar después de empezar."}
            )
        return attrs
