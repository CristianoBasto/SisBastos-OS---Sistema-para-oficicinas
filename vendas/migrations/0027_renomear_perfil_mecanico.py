from django.db import migrations


def renomear_perfil_mecanico(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    mecanico, _ = Group.objects.get_or_create(name='Mecânico')

    for nome_antigo in ['Produção', 'ProduÃ§Ã£o']:
        try:
            grupo_antigo = Group.objects.get(name=nome_antigo)
        except Group.DoesNotExist:
            continue

        mecanico.user_set.add(*grupo_antigo.user_set.all())
        grupo_antigo.delete()


def desfazer_renomear_perfil_mecanico(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    producao, _ = Group.objects.get_or_create(name='Produção')

    try:
        mecanico = Group.objects.get(name='Mecânico')
    except Group.DoesNotExist:
        return

    producao.user_set.add(*mecanico.user_set.all())
    mecanico.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('vendas', '0026_ordemservico_checklist_arrefecimento_and_more'),
    ]

    operations = [
        migrations.RunPython(renomear_perfil_mecanico, desfazer_renomear_perfil_mecanico),
    ]
