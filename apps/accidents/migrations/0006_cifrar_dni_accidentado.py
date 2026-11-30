"""Cifra el DNI del accidentado guardado en texto plano antes de TS29."""
from django.db import migrations


def cifrar(apps, schema_editor):
    Accident = apps.get_model("accidents", "Accident")
    for accidente in Accident.objects.exclude(injured_dni="").only("id", "injured_dni"):
        Accident.objects.filter(pk=accidente.pk).update(injured_dni=accidente.injured_dni)


class Migration(migrations.Migration):
    dependencies = [("accidents", "0005_alter_accident_injured_dni")]

    operations = [migrations.RunPython(cifrar, migrations.RunPython.noop)]
