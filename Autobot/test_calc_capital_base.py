# -*- coding: utf-8 -*-
"""Testa as funcoes puras de calc_capital_base.py com um MT5 falso (sem terminal,
sem login, sem conta): resolver() acha o simbolo com sufixo do broker e
atr_medio() calcula o ATR sem quebrar com poucas barras.

    python -m unittest test_calc_capital_base -v
"""
from __future__ import annotations

import unittest

import calc_capital_base as ccb


class Info:
    def __init__(self, name):
        self.name = name


class FakeMT5:
    def __init__(self, simbolos=(), barras=None):
        self._simbolos = list(simbolos)
        self._barras = barras
        self.selecionados = []

    def symbol_info(self, nome):
        return Info(nome) if nome in self._simbolos else None

    def symbols_get(self):
        return [Info(n) for n in self._simbolos]

    def symbol_select(self, nome, on):
        self.selecionados.append((nome, on))
        return True

    def copy_rates_from(self, symbol, timeframe, quando, n):
        return self._barras


def barras(n, high=1.1, low=1.0, close=1.05):
    return [{"high": high, "low": low, "close": close} for _ in range(n)]


class ResolverTest(unittest.TestCase):
    def test_nome_exato(self):
        mt5 = FakeMT5(["EURUSD"])
        self.assertEqual(ccb.resolver(mt5, "EURUSD").name, "EURUSD")
        self.assertEqual(mt5.selecionados, [])

    def test_sufixo_do_broker_seleciona_o_simbolo(self):
        mt5 = FakeMT5(["EURUSD.r", "GBPUSD.r"])
        info = ccb.resolver(mt5, "EURUSD")
        self.assertEqual(info.name, "EURUSD.r")
        self.assertEqual(mt5.selecionados, [("EURUSD.r", True)])

    def test_inexistente_devolve_none(self):
        self.assertIsNone(ccb.resolver(FakeMT5(["GBPUSD"]), "EURUSD"))


class AtrMedioTest(unittest.TestCase):
    def test_sem_barras_ou_poucas_devolve_zero(self):
        self.assertEqual(ccb.atr_medio(FakeMT5(barras=None), "X", 1), 0.0)
        poucas = barras(ccb.ATR_PERIODO)  # precisa de PERIODO + 1
        self.assertEqual(ccb.atr_medio(FakeMT5(barras=poucas), "X", 1), 0.0)

    def test_faixa_constante(self):
        r = ccb.atr_medio(FakeMT5(barras=barras(100)), "X", 1)
        self.assertAlmostEqual(r, 0.1, places=9)

    def test_gap_entra_na_faixa_verdadeira(self):
        # ultima barra abre em gap: high-low = 0.1, mas |high - close anterior| = 1.0
        bs = barras(100)
        bs[-1] = {"high": 2.1, "low": 2.0, "close": 2.05}
        r = ccb.atr_medio(FakeMT5(barras=bs), "X", 1)
        janela = ccb.ATR_PERIODO * 4
        esperado = (0.1 * (janela - 1) + 1.05) / janela  # |2.1 - 1.05| = 1.05
        self.assertAlmostEqual(r, esperado, places=9)


if __name__ == "__main__":
    unittest.main()
