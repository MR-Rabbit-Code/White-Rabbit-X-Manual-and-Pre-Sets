# -*- coding: utf-8 -*-
"""Testa as funcoes puras de custo_nativo.py sem MT5, login ou conta: leitura das
linhas de DEAL do relatorio, comissao/swap por lote, volume negociado, ajuste de
lucro e cache. So teste: nao muda comportamento.

    python -m unittest test_custo_nativo -v
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

# custo_nativo importa optimize_sets -> wrx_paths, que exige uma pasta de dados do
# MT5. Uma pasta vazia basta: nenhuma funcao testada aqui toca o terminal.
_DADOS = tempfile.mkdtemp(prefix="wrx_dados_falso_")
# optimize_sets tambem le o origin.txt (UTF-16) que aponta para a instalacao.
Path(_DADOS, "origin.txt").write_text(_DADOS, encoding="utf-16")
Path(_DADOS, "terminal64.exe").write_bytes(b"")
os.environ.setdefault("WRX_MT5_DATA_DIR", _DADOS)

import custo_nativo as cn  # noqa: E402


def _linha(data, direcao, vol, com, swap):
    # >= 10 colunas: [0]=data, [4]=direcao, [5]=volume, [8]=comissao, [9]=swap
    cel = [data, "123", "EURUSD", "buy", direcao, vol, "1.1", "9", com, swap, "0.0"]
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cel) + "</tr>"


def _html(*linhas):
    cab = "<tr><td>Time</td><td>Deal</td></tr>"
    return "<table>" + cab + "".join(linhas) + "</table>"


def _grava(pasta: Path, html: str) -> Path:
    p = pasta / "rel.htm"
    p.write_text(html, encoding="utf-16")
    return p


class CelulasDeals(unittest.TestCase):
    def test_ignora_cabecalho_e_linhas_curtas(self):
        html = _html(_linha("2024.01.02 10:00:00", "in", "1.00", "-3.5", "0"),
                     "<tr><td>2024.01.02</td><td>x</td></tr>")
        deals = cn._celulas_deals(html)
        self.assertEqual(len(deals), 1)
        self.assertEqual(deals[0][4], "in")

    def test_remove_tags_internas(self):
        html = "<tr>" + "".join(
            f"<td><b>{c}</b></td>" for c in
            ["2024.01.02 10:00", "1", "X", "buy", "in", "1", "1", "1", "-1", "0"]) + "</tr>"
        self.assertEqual(cn._celulas_deals(html)[0][0], "2024.01.02 10:00")

    def test_linha_sem_data_no_inicio_nao_e_deal(self):
        html = "<tr>" + "".join(f"<td>{c}</td>" for c in
                                ["abc"] + ["1"] * 10) + "</tr>"
        self.assertEqual(cn._celulas_deals(html), [])


class MedirCusto(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_custo_por_lote_conta_volume_so_das_entradas(self):
        html = _html(
            _linha("2024.01.02 10:00:00", "in", "2.00", "-4.0", "0"),
            _linha("2024.01.02 12:00:00", "out", "2.00", "-4.0", "-1.0"),
        )
        r = cn.medir_custo_por_lote(_grava(self.tmp, html))
        self.assertAlmostEqual(r["comissao_por_lote"], -4.0)  # -8 / 2 lotes
        self.assertAlmostEqual(r["swap_por_lote"], -0.5)
        self.assertEqual((r["deals"], r["entradas"]), (2, 1))
        self.assertAlmostEqual(r["volume_lotes"], 2.0)

    def test_sem_deals_ou_sem_entrada_devolve_none(self):
        self.assertIsNone(cn.medir_custo_por_lote(_grava(self.tmp, "<html></html>")))
        so_saida = _html(_linha("2024.01.02 12:00:00", "out", "1.00", "-1", "0"))
        self.assertIsNone(cn.medir_custo_por_lote(_grava(self.tmp, so_saida)))

    def test_linha_com_numero_invalido_e_pulada(self):
        html = _html(_linha("2024.01.02 10:00:00", "in", "1.00", "-2.0", "0"),
                     _linha("2024.01.03 10:00:00", "in", "abc", "-9", "0"))
        r = cn.medir_custo_por_lote(_grava(self.tmp, html))
        self.assertEqual(r["entradas"], 1)
        self.assertAlmostEqual(r["comissao_por_lote"], -2.0)


class VolumeNegociado(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_arquivo_inexistente(self):
        self.assertIsNone(cn.volume_negociado(self.tmp / "nao_existe.htm"))

    def test_soma_so_entradas_e_ignora_caixa_da_direcao(self):
        html = _html(_linha("2024.01.02 10:00:00", "IN", "1.50", "0", "0"),
                     _linha("2024.01.02 11:00:00", "in", "0.50", "0", "0"),
                     _linha("2024.01.02 12:00:00", "out", "2.00", "0", "0"))
        self.assertAlmostEqual(cn.volume_negociado(_grava(self.tmp, html)), 2.0)

    def test_sem_entradas_devolve_none(self):
        html = _html(_linha("2024.01.02 12:00:00", "out", "2.00", "0", "0"))
        self.assertIsNone(cn.volume_negociado(_grava(self.tmp, html)))


class AjustarLucro(unittest.TestCase):
    def test_desconta_comissao_e_swap_escalados_pelo_volume(self):
        custo = {"comissao_por_lote": -7.0, "swap_por_lote": -0.5}
        self.assertAlmostEqual(cn.ajustar_lucro(100.0, 3.0, custo), 100 - 21 - 1.5)

    def test_volume_zero_nao_altera(self):
        custo = {"comissao_por_lote": -7.0, "swap_por_lote": -0.5}
        self.assertEqual(cn.ajustar_lucro(42.0, 0.0, custo), 42.0)


class Cache(unittest.TestCase):
    def setUp(self):
        self._orig = cn.CACHE
        self.tmp = Path(tempfile.mkdtemp())
        cn.CACHE = self.tmp / "_custo_nativo.json"

    def tearDown(self):
        cn.CACHE = self._orig

    def test_sem_arquivo_nunca_inventa_numero(self):
        self.assertEqual(cn.carregar_cache(), {})
        self.assertIsNone(cn.custo_cacheado("EURUSD"))

    def test_le_simbolo_cacheado_e_ignora_outro(self):
        cn.CACHE.write_text(json.dumps(
            {"EURUSD": {"comissao_por_lote": -7.0, "swap_por_lote": 0.0}}),
            encoding="utf-8")
        self.assertEqual(cn.custo_cacheado("EURUSD")["comissao_por_lote"], -7.0)
        self.assertIsNone(cn.custo_cacheado("GBPUSD"))


if __name__ == "__main__":
    unittest.main()
