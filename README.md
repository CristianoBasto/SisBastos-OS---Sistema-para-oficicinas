# SisBastos OS

Sistema web desenvolvido em **Python + Django** para gerenciamento de ordens de serviço, clientes, serviços, materiais, estoque, faturamento, pagamentos e relatórios.

---

## 📋 Funcionalidades

| Módulo | Recursos |
|--------|----------|
| **Clientes** | Cadastro, edição, validação de CPF/CNPJ e histórico |
| **Ordens de Serviço** | Criação, orçamento, status, prioridades e prazos |
| **Serviços/Peças** | Catálogo de serviços e itens cobrados |
| **Materiais** | Estoque, movimentações, valores e alertas de mínimo |
| **Faturamento** | Ordem de faturamento e controle de NF |
| **Pagamentos** | PIX, cartão, dinheiro, boleto e parcelas |
| **Relatórios** | Financeiro, estoque, produtividade e indicadores |
| **Dashboard** | KPIs, contas a receber, atrasos e produtividade |

---

## 🚀 Instalação

### Pré-requisitos
- Python 3.10 ou superior
- pip

### Passo a passo

```bash
# 1. Entre na pasta do projeto
cd sisbastos_os

# 2. (Recomendado) Crie e ative um ambiente virtual
python -m venv venv

# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# 3. Execute o setup automático
python setup.py
```

O script irá:
- Instalar todas as dependências (`Django`, `ReportLab`, `Pillow`)
- Criar o banco de dados SQLite
- Carregar categorias, formas de pagamento e produtos de exemplo
- Solicitar a criação do usuário administrador
- Coletar arquivos estáticos

### 4. Iniciar o servidor

```bash
python manage.py runserver
```

Acesse: **http://127.0.0.1:8000**

---

## 🗂️ Estrutura do Projeto

```
distribuidora_bebidas/
├── core/                   # Configurações do Django
│   ├── settings.py
│   └── urls.py
├── vendas/                 # App principal
│   ├── models.py           # Modelos: Comprador, Produto, Venda, etc.
│   ├── views.py            # Lógica de negócio e rotas
│   ├── urls.py             # URLs do sistema
│   ├── admin.py            # Interface administrativa
│   ├── cupom.py            # Geração de cupom PDF (ReportLab)
│   ├── fixtures/
│   │   └── dados_iniciais.json  # Dados de exemplo
│   ├── migrations/
│   └── templates/vendas/   # Templates HTML
├── manage.py
├── setup.py                # Script de instalação
└── requirements.txt
```

---

## 🗄️ Modelos de Dados

```
Categoria ──< Produto ──< ItemVenda >── Venda >── Comprador
                  ↑                        ↑
            EntradaEstoque          FormaPagamento
```

- **Comprador**: nome, CPF, telefone, endereço, histórico
- **Produto**: código, nome, categoria, unidade, preço custo/venda, estoque
- **EntradaEstoque**: registra entradas e atualiza estoque automaticamente
- **Venda**: número único por dia, status, desconto, totais
- **ItemVenda**: produto, quantidade, preço, subtotal
- **FormaPagamento**: formas aceitas (configurável no admin)

---

## 📌 URLs do Sistema

| URL | Descrição |
|-----|-----------|
| `/` | Dashboard |
| `/compradores/` | Lista de compradores |
| `/compradores/novo/` | Novo comprador |
| `/produtos/` | Catálogo de produtos |
| `/estoque/` | Posição de estoque |
| `/estoque/entrada/` | Registrar entrada |
| `/vendas/nova/` | PDV - Nova venda |
| `/vendas/` | Histórico de vendas |
| `/vendas/<id>/cupom/` | Cupom na tela |
| `/vendas/<id>/cupom/pdf/` | Cupom em PDF |
| `/relatorios/` | Relatórios e rankings |
| `/admin/` | Painel administrativo Django |

---

## 🔧 Configurações Importantes

### Banco de Dados
Por padrão usa **SQLite** (arquivo `db.sqlite3`). Para produção, configure PostgreSQL em `core/settings.py`:

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'distribuidora',
        'USER': 'seu_usuario',
        'PASSWORD': 'sua_senha',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

### Dados da Empresa no Cupom
Edite o arquivo `vendas/cupom.py` e `vendas/templates/vendas/venda_cupom.html` com os dados reais da distribuidora.

### Secret Key em Produção
Altere `SECRET_KEY` em `core/settings.py` e defina `DEBUG = False`.

---

## 📦 Dependências

```
Django==5.0.4       # Framework web
reportlab==4.1.0    # Geração de PDF para cupom
pillow==10.3.0      # Suporte a imagens
```

---

## 💡 Dicas de Uso

1. **Primeiro acesso**: Cadastre ao menos uma categoria e uma forma de pagamento antes de adicionar produtos.
2. **Estoque mínimo**: Configure o estoque mínimo de cada produto para receber alertas no dashboard.
3. **Cupom PDF**: O cupom é gerado no formato 80mm, compatível com impressoras térmicas (zebra, bematech, etc.).
4. **Cancelamento**: Ao cancelar uma venda, o estoque é automaticamente revertido.
5. **Admin Django**: Acesse `/admin/` para operações avançadas, como editar formas de pagamento e categorias.
