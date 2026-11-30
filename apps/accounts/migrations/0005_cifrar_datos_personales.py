"""Cifra los DNI y teléfonos que se guardaron en texto plano antes de TS29."""
from django.db import migrations


def cifrar(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for usuario in User.objects.exclude(dni="", phone="").only("id", "dni", "phone"):
        # El campo descifra al leer (deja igual el texto plano) y cifra al escribir.
        User.objects.filter(pk=usuario.pk).update(dni=usuario.dni, phone=usuario.phone)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_company_evidence_retention_days_user_token_version_and_more")]

    operations = [migrations.RunPython(cifrar, migrations.RunPython.noop)]
