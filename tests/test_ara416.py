"""Testes do ARA 416 — Passaporte (núcleo, API e gráfico byte a byte)."""

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import ara416  # noqa: E402


def por_idioma(rel):
    return {i["idioma"]: i for i in rel["idiomas"]}


class TestNucleo(unittest.TestCase):
    def test_achatar_aninhado(self):
        plano = ara416.achatar({"a": {"b": "x", "c": {"d": "y"}}, "e": "z"})
        self.assertEqual(plano, {"a.b": "x", "a.c.d": "y", "e": "z"})

    def test_achatar_dict_vazio_nao_some(self):
        self.assertEqual(ara416.achatar({"a": {}}), {"a": {}})

    def test_placeholders_formatos(self):
        self.assertEqual(ara416.placeholders("Olá, {nome}!"), {"nome"})
        self.assertEqual(ara416.placeholders("Olá, {{nome}}!"), {"nome"})
        self.assertEqual(ara416.placeholders("%(nome)s tem %(n)d"),
                         {"nome", "n"})
        self.assertEqual(ara416.placeholders("%s e %d"), {"%1", "%2"})
        self.assertEqual(ara416.placeholders("100%% pronto"), set())
        self.assertEqual(ara416.placeholders(42), set())

    def test_demo_valores_ancora(self):
        rel = ara416.relatorio_demo()
        self.assertEqual(rel["base"], "pt")
        self.assertEqual(rel["chaves_base"], 12)
        idiomas = por_idioma(rel)
        self.assertEqual([i["idioma"] for i in rel["idiomas"]],
                         ["pt", "de", "en", "es", "fr"])
        fr = idiomas["fr"]
        self.assertEqual((fr["cobertura"], fr["carimbo"], fr["problemas"]),
                         (100.0, "APROVADO", 0))
        en = idiomas["en"]
        self.assertEqual(en["cobertura"], 83.3)
        self.assertEqual(en["carimbo"], "NEGADO")
        self.assertEqual(en["faltantes"], ["menu.ajuda"])
        self.assertEqual(en["orfas"], ["menu.legado"])
        self.assertEqual(en["vazias"], ["erro.generico"])
        self.assertEqual(en["problemas"], 5)
        divergentes = {d["chave"]: d
                       for d in en["placeholders_divergentes"]}
        self.assertEqual(set(divergentes), {"app.saudacao", "erro.rede"})
        self.assertEqual(divergentes["app.saudacao"]["faltando"], ["nome"])
        self.assertEqual(divergentes["app.saudacao"]["sobrando"], ["name"])
        self.assertEqual(divergentes["erro.rede"]["faltando"], ["segundos"])
        es = idiomas["es"]
        self.assertEqual(es["cobertura"], 66.7)
        self.assertEqual(es["plural_ausente"], ["app.itens_one"])
        self.assertEqual(len(es["faltantes"]), 4)
        de = idiomas["de"]
        self.assertEqual(de["cobertura"], 25.0)
        self.assertEqual(de["plural_ausente"],
                         ["app.itens_one", "app.itens_other"])
        self.assertEqual(de["problemas"], 10)
        self.assertEqual(rel["resumo"], {
            "idiomas": 5, "alvos": 4, "aprovados": 1, "negados": 3,
            "problemas": 19, "cobertura_media": 68.8})

    def test_plural_com_ponto(self):
        rel = ara416.auditar({
            "pt": {"itens": {"one": "um", "other": "muitos"}},
            "en": {"itens": {"other": "many"}},
        })
        en = por_idioma(rel)["en"]
        self.assertEqual(en["plural_ausente"], ["itens.one"])
        self.assertEqual(en["cobertura"], 50.0)

    def test_invalida_e_suspeita(self):
        rel = ara416.auditar({
            "pt": {"a": "Uma frase bem longa para traduzir", "b": "Oi"},
            "en": {"a": "Uma frase bem longa para traduzir", "b": 7},
        })
        en = por_idioma(rel)["en"]
        self.assertEqual(en["invalidas"], ["b"])
        self.assertEqual(en["suspeitas_nao_traduzidas"], ["a"])
        self.assertEqual(en["cobertura"], 50.0)

    def test_base_ausente_e_vazia(self):
        with self.assertRaises(ValueError):
            ara416.auditar({"en": {"a": "x"}}, base="pt")
        with self.assertRaises(ValueError):
            ara416.auditar({"pt": {}}, base="pt")
        with self.assertRaises(ValueError):
            ara416.auditar({}, base="pt")
        with self.assertRaises(ValueError):
            ara416.auditar({"pt": {"a": "x"}, "en": ["não é objeto"]})

    def test_limiar_aprovacao(self):
        base = {f"k{i}": f"v{i}" for i in range(10)}
        nove = {f"k{i}": f"x{i}" for i in range(9)}
        rel = ara416.auditar({"pt": base, "en": nove})
        en = por_idioma(rel)["en"]
        self.assertEqual((en["cobertura"], en["carimbo"]),
                         (90.0, "APROVADO"))


class TestVarredura(unittest.TestCase):
    def test_pasta_com_erros_e_duplicadas(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "pt.json").write_text(
                '{"a": "Oi, {nome}", "a": "Oi de novo"}', encoding="utf-8")
            (pasta / "en.json").write_text(
                '{"a": "Hi, {nome}"}', encoding="utf-8")
            (pasta / "xx.json").write_text("{quebrado", encoding="utf-8")
            rel = ara416.varrer_pasta(pasta, base="pt")
            self.assertEqual(por_idioma(rel)["en"]["cobertura"], 100.0)
            self.assertEqual(len(rel["erros"]), 1)
            self.assertEqual(rel["erros"][0]["arquivo"], "xx.json")
            self.assertEqual(rel["avisos"]["pt"]["chaves_duplicadas"], ["a"])

    def test_pasta_inexistente(self):
        with self.assertRaises(ValueError):
            ara416.varrer_pasta("/nao/existe/mesmo")

    def test_exemplos_batem_com_a_demo(self):
        rel = ara416.varrer_pasta(RAIZ / "examples" / "locales", base="pt")
        self.assertEqual(rel["resumo"], ara416.relatorio_demo()["resumo"])
        self.assertEqual(rel["erros"], [])


class TestGraficoEUI(unittest.TestCase):
    def test_grafico_byte_a_byte(self):
        esperado = (RAIZ / "assets" / "grafico.svg").read_bytes()
        self.assertEqual(ara416.grafico_svg().encode("utf-8"), esperado)

    def test_grafico_deterministico_e_com_ancoras(self):
        svg = ara416.grafico_svg()
        self.assertEqual(svg, ara416.grafico_svg())
        for trecho in ("83.3%", "66.7%", "25.0%", "100.0%", "limiar 90%",
                       "19 problema(s)"):
            self.assertIn(trecho, svg)

    def test_ui_passaporte_sem_cdn(self):
        pagina = ara416.PAGINA
        for trecho in ("PASSAPORTE", "brasao", "carimbo", "lombada",
                       "VISTO DE ENTRADA", ara416.SLOGAN):
            self.assertIn(trecho, pagina)
        self.assertNotIn("http://", pagina.replace(
            "http://127.0.0.1", ""))
        self.assertNotIn("https://", pagina)
        self.assertNotIn("<table", pagina)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = ara416.criar_servidor(porta=0)
        cls.porta = cls.servidor.server_address[1]
        cls.fio = threading.Thread(target=cls.servidor.serve_forever,
                                   daemon=True)
        cls.fio.start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def pedir(self, rota, metodo="GET", corpo=None):
        dados = (json.dumps(corpo).encode("utf-8")
                 if corpo is not None else None)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}{rota}", data=dados,
            method=metodo,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_saude_e_demo(self):
        codigo, corpo = self.pedir("/api/saude")
        self.assertEqual(codigo, 200)
        self.assertTrue(json.loads(corpo)["ok"])
        codigo, corpo = self.pedir("/api/demo")
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(corpo)["resumo"]["problemas"], 19)

    def test_pagina_inicial(self):
        codigo, corpo = self.pedir("/")
        self.assertEqual(codigo, 200)
        self.assertIn("PASSAPORTE", corpo)

    def test_auditar_ok(self):
        codigo, corpo = self.pedir("/api/auditar", "POST", {
            "base": "pt",
            "arquivos": {"pt": {"a": "Oi, {nome}"},
                         "en": {"a": "Hi, {name}"}}})
        self.assertEqual(codigo, 200)
        en = por_idioma(json.loads(corpo))["en"]
        self.assertEqual(len(en["placeholders_divergentes"]), 1)

    def test_auditar_400(self):
        for corpo in ({"arquivos": {"en": {"a": "x"}}},  # sem a base pt
                      {"base": "pt"},                    # sem arquivos
                      {"base": 3, "arquivos": {"pt": {"a": "x"}}}):
            codigo, _ = self.pedir("/api/auditar", "POST", corpo)
            self.assertEqual(codigo, 400, corpo)

    def test_404_e_405(self):
        self.assertEqual(self.pedir("/nada")[0], 404)
        self.assertEqual(self.pedir("/api/demo", "PUT")[0], 405)
        self.assertEqual(self.pedir("/api/demo", "DELETE")[0], 405)


class TestCLI(unittest.TestCase):
    def test_demo_e_help_e_versao(self):
        self.assertEqual(ara416.main(["demo"]), 0)
        self.assertEqual(ara416.main(["help"]), 0)
        self.assertEqual(ara416.main(["--version"]), 0)
        self.assertEqual(ara416.main(["grafico"]), 0)

    def test_scan_exemplos_sai_1_por_negados(self):
        codigo = ara416.main(
            ["scan", str(RAIZ / "examples" / "locales"), "--json"])
        self.assertEqual(codigo, 1)

    def test_scan_sem_pasta_e_comando_ruim(self):
        self.assertEqual(ara416.main(["scan"]), 2)
        self.assertEqual(ara416.main(["scan", "/nao/existe"]), 2)
        self.assertEqual(ara416.main(["voar"]), 2)


if __name__ == "__main__":
    unittest.main()
