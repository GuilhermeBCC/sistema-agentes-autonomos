from decimal import Decimal

from relatorio import agregar, valor


def test_valor_com_virgula_e_milhar():
    assert valor("1.234,50") == Decimal("1234.50")


def test_agrega_grafias_e_formatos():
    linhas = [
        {"data": "2026-10-02", "descricao": "a", "categoria": "alimentacao", "valor": "10,00"},
        {"data": "05/10/2026", "descricao": "b", "categoria": "Alimentação", "valor": "5,50"},
        {"data": "", "descricao": "", "categoria": "", "valor": ""},
    ]
    assert agregar(linhas) == {("2026-10", "Alimentação"): Decimal("15.50")}
