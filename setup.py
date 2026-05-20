#!/usr/bin/env python
"""
Script de configuração inicial do sistema Distribuidora de Bebidas.
"""
import os
import sys
import subprocess

def run(cmd, desc="", required=True):
    print(f"\n{'='*50}")
    if desc:
        print(f"  {desc}")
    print(f"  $ {cmd}")
    print('='*50)
    result = subprocess.run(cmd, shell=True)
    if result.returncode != 0:
        if required:
            print(f"\n❌ ERRO ao executar: {cmd}")
            sys.exit(1)
        else:
            print(f"\n⚠️  Aviso: comando falhou (não obrigatório): {cmd}")
    return result

def main():
    print("\n" + "="*60)
    print("  🍺  DISTRIBUIDORA DE BEBIDAS - Setup Inicial")
    print("="*60)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)
    py = f'"{sys.executable}"'

    # 0. Atualiza pip para evitar erros de build
    run(f'{py} -m pip install --upgrade pip', "Atualizando pip...")

    # 1. Instala Django e ReportLab (obrigatórios)
    run(f'{py} -m pip install Django==5.0.4 reportlab==4.2.5',
        "Instalando Django e ReportLab...")

    # 2. Tenta instalar Pillow (opcional - usado para imagens de produtos)
    print("\n  Tentando instalar Pillow (opcional)...")
    r = subprocess.run(f'{py} -m pip install Pillow', shell=True)
    if r.returncode != 0:
        print("  ⚠️  Pillow não instalado - o sistema funciona normalmente sem ele.")
        print("       (Apenas upload de imagens de produtos ficará desabilitado)")

    # 3. Migrações
    run(f'{py} manage.py migrate', "Aplicando migrações do banco de dados...")

    # 4. Dados iniciais
    run(f'{py} manage.py loaddata vendas/fixtures/dados_iniciais.json',
        "Carregando categorias, produtos e formas de pagamento...")

    # 5. Superusuário
    print("\n" + "="*60)
    print("  CRIAÇÃO DO USUÁRIO ADMINISTRADOR")
    print("  (você usará este login para acessar o sistema)")
    print("="*60 + "\n")
    run(f'{py} manage.py createsuperuser', "Criando superusuário...")

    # 6. Estáticos
    run(f'{py} manage.py collectstatic --noinput',
        "Coletando arquivos estáticos...", required=False)

    print("\n" + "="*60)
    print("  ✅  SETUP CONCLUÍDO!")
    print("="*60)
    print(f"\n  Inicie o servidor com:")
    print(f"    python manage.py runserver")
    print(f"\n  Acesse: http://127.0.0.1:8000/")
    print(f"  Admin:  http://127.0.0.1:8000/admin/")
    print("\n" + "="*60 + "\n")

if __name__ == "__main__":
    main()
