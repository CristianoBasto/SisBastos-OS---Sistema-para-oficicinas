# Scripts de teste

## Zerar dados do SQLite para teste

Simular a limpeza, sem apagar nada:

```powershell
python scripts\zerar_dados_teste.py
```

Zerar dados de serviços, compras/entradas, clientes/fornecedores, materiais, ordens e pagamentos, mantendo usuários:

```powershell
python scripts\zerar_dados_teste.py --confirmar-zerar
```

Também apagar dados do sistema antigo de vendas/produtos, se precisar limpar tudo que não é usuário:

```powershell
python scripts\zerar_dados_teste.py --confirmar-zerar --incluir-sistema-antigo
```

O script não apaga usuários, grupos, permissões, migrations, arquivos de mídia nem a estrutura do banco.
